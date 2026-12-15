"""Paper trading only: nothing here can reach a broker. Spot, long positions, no leverage."""
import asyncio, logging, time
from decimal import Decimal, ROUND_HALF_UP
from typing import Literal
import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from . import risk, sharing
from .notifications import notify
from .db import SessionLocal, get_db
from .models import FundMove, Instrument, Order, PaperAccount, Position, RiskEvent, RiskProfile, now
from .provider import provider
from .security import current_user

router = APIRouter(prefix="/api/v1")
START = Decimal("10000")
HALF_SPREAD, SLIPPAGE, FEE = Decimal("0.00025"), Decimal("0.0005"), Decimal("0.001")


def q(x: Decimal) -> Decimal:
    return x.quantize(Decimal("0.00000001"), ROUND_HALF_UP)


def quotes(symbols) -> dict[str, Decimal]:
    """Fresh last prices, or an error: never fill on old data."""
    try:
        rows = provider.tickers(sorted(symbols))
    except httpx.HTTPError:
        raise HTTPException(503, "No live price, so nothing was executed")
    return {r["symbol"]: Decimal(r["price"]) for r in rows if time.time() - r["time"] < 60}


def execution_price(o: Order, last: Decimal) -> Decimal | None:
    """The simulated fill price, or None if the order has not triggered."""
    buy = o.side == "buy"
    sign = 1 if buy else -1
    quote = last * (1 + sign * HALF_SPREAD)  # ask for buys, bid for sells
    if o.type == "limit":
        return q(quote) if (quote <= o.price if buy else quote >= o.price) else None
    if o.type == "stop" and not (last >= o.price if buy else last <= o.price):
        return None
    return q(quote * (1 + sign * SLIPPAGE))


def account(db, user_id) -> PaperAccount:
    """Locks the account row so that one user's orders are processed one at a time."""
    acc = db.get(PaperAccount, user_id, with_for_update=True, populate_existing=True)
    if not acc:
        try:  # two first requests can arrive together: the loser of the race reads the winner's row
            with db.begin_nested():
                acc = PaperAccount(user_id=user_id, cash=START, net_deposits=START)
                db.add(acc)
                db.flush()
        except IntegrityError:
            acc = db.get(PaperAccount, user_id, with_for_update=True, populate_existing=True)
    return acc


def held(db, user_id):
    return db.scalars(select(Position).where(Position.user_id == user_id)).all()


def reject(db, o: Order, reason: str):
    o.status, o.reason = "rejected", reason
    notify(db, o.user_id, f"{o.symbol} {o.side} rejected: {reason}", email=True)
    db.add(RiskEvent(user_id=o.user_id, message=f"{o.symbol} {o.side} rejected: {reason}"))


def cancel_pending(db, *where):
    for other in db.scalars(select(Order).where(Order.status == "pending", *where)):
        other.status = "cancelled"


def fill(db, acc: PaperAccount, o: Order, price: Decimal, prices: dict):
    pos = db.get(Position, (o.user_id, o.symbol))
    if o.parent_id and pos:
        o.quantity = min(o.quantity, pos.quantity)  # protect whatever is still held
    value, fee = q(price * o.quantity), q(price * o.quantity * FEE)
    if o.side == "buy":
        reason = risk.check(db, acc, o, price, held(db, o.user_id), prices)
        if reason:
            reject(db, o, reason)
            return
        if acc.cash < value + fee:
            o.status, o.reason = "rejected", "Not enough cash"
            return
        if not pos:
            pos = Position(user_id=o.user_id, symbol=o.symbol, quantity=Decimal(0), avg_cost=Decimal(0))
            db.add(pos)
        total = pos.quantity + o.quantity
        pos.avg_cost = q((pos.quantity * pos.avg_cost + value + fee) / total)
        pos.quantity = total
        acc.cash -= value + fee
    else:
        if not pos or pos.quantity < o.quantity:
            o.status, o.reason = "rejected", "Not enough to sell"
            return
        o.realized_pnl = q((price - pos.avg_cost) * o.quantity - fee)
        pos.quantity -= o.quantity
        acc.cash += value - fee
        if pos.quantity == 0:
            db.delete(pos)
            db.flush()
            cancel_pending(db, Order.user_id == o.user_id, Order.symbol == o.symbol,
                           Order.side == "sell", Order.id != o.id)
        elif o.parent_id:  # one cancels the other
            cancel_pending(db, Order.parent_id == o.parent_id, Order.id != o.id)
    o.status, o.fill_price, o.fee, o.filled_at = "filled", price, fee, now()
    if o.side == "sell":
        db.flush()
        sharing.settle(db, acc, o, FEE)
    what = ("Stop-loss hit" if o.type == "stop" else "Take-profit hit") if o.parent_id else f"Paper {o.side} filled"
    notify(db, o.user_id, f"{what}: {o.quantity.normalize():f} {o.symbol} at {price.normalize():f}", email=bool(o.parent_id))
    if o.side == "buy":
        db.flush()
        for tag, kind, level in (("sl", "stop", o.stop_loss), ("tp", "limit", o.take_profit)):
            if level:
                db.add(Order(user_id=o.user_id, key=f"auto:{tag}:{o.id}", symbol=o.symbol, side="sell",
                             type=kind, quantity=o.quantity, price=level, parent_id=o.id))


def match_pending():
    with SessionLocal() as db:
        pending = db.execute(select(Order.id, Order.user_id, Order.symbol).where(Order.status == "pending")
                             .order_by(Order.id)).all()
        owned = db.execute(select(Position.user_id, Position.symbol)).all()
    if not pending and not owned:
        return
    prices = quotes({r.symbol for r in [*pending, *owned]})
    for user_id in {r.user_id for r in owned}:  # track peak and start-of-day equity
        with SessionLocal() as db:
            acc, rows = account(db, user_id), held(db, user_id)
            if all(x.symbol in prices for x in rows):
                risk.profile_for(db, user_id, risk.equity(acc, rows, prices))
            db.commit()
    for p in pending:
        with SessionLocal() as db:
            acc = account(db, p.user_id)
            o = db.get(Order, p.id, with_for_update=True, populate_existing=True)
            if o.status == "pending" and p.symbol in prices:
                price = execution_price(o, prices[p.symbol])
                if price:
                    fill(db, acc, o, price, prices)
            db.commit()


async def matcher():
    while True:
        try:
            await asyncio.to_thread(match_pending)
        except Exception:
            logging.exception("Order matching failed")
        await asyncio.sleep(5)


class NewOrder(BaseModel):
    key: str = Field(min_length=8, max_length=64, pattern="^[A-Za-z0-9_-]+$")  # idempotency key
    symbol: str = Field(max_length=20)
    side: Literal["buy", "sell"]
    type: Literal["market", "limit", "stop"]
    quantity: Decimal = Field(gt=0, le=1_000_000_000, decimal_places=8)
    price: Decimal | None = Field(None, gt=0, le=1_000_000_000, decimal_places=8)

    stop_loss: Decimal | None = Field(None, gt=0, le=1_000_000_000, decimal_places=8)
    take_profit: Decimal | None = Field(None, gt=0, le=1_000_000_000, decimal_places=8)

    @model_validator(mode="after")
    def price_matches_type(self):
        if (self.type == "market") != (self.price is None):
            raise ValueError("Limit and stop orders need a price; market orders take none")
        if self.side == "sell" and (self.stop_loss or self.take_profit):
            raise ValueError("Stop-loss and take-profit are set on buy orders")
        return self


class Funds(BaseModel):
    amount: Decimal = Field(ge=-1_000_000, le=1_000_000, decimal_places=2)  # negative withdraws


def public(o: Order):
    return {c: getattr(o, c) for c in ("id", "symbol", "side", "type", "quantity", "price", "status", "stop_loss", "take_profit",
                                       "fill_price", "fee", "realized_pnl", "reason", "created_at")}


@router.post("/orders", status_code=201)
def place(body: NewOrder, user=Depends(current_user), db=Depends(get_db)):
    acc = account(db, user.id)
    old = db.scalar(select(Order).where(Order.user_id == user.id, Order.key == body.key))
    if old:
        if any(getattr(old, k) != v for k, v in body.model_dump(exclude={"key"}).items()):
            raise HTTPException(409, "This order key was already used for a different order")
        return public(old)
    if not db.scalar(select(Instrument.id).where(Instrument.symbol == body.symbol)):
        raise HTTPException(404, "Unknown instrument")
    o = Order(user_id=user.id, **body.model_dump())
    db.add(o)
    prices = quotes({o.symbol, *(x.symbol for x in held(db, user.id))})
    if o.symbol not in prices:
        raise HTTPException(503, "The price is stale, so nothing was executed")
    price = execution_price(o, prices[o.symbol])
    prof = db.get(RiskProfile, user.id)
    if o.side == "buy" and prof and prof.kill_switch:
        reject(db, o, "Kill switch is on")
    elif price:
        fill(db, acc, o, price, prices)
    db.commit()
    return public(o)


@router.get("/orders")
def orders(user=Depends(current_user), db=Depends(get_db)):
    rows = db.scalars(select(Order).where(Order.user_id == user.id).order_by(Order.id.desc()).limit(100))
    return [public(o) for o in rows]


@router.delete("/orders/{order_id}")
def cancel(order_id: int, user=Depends(current_user), db=Depends(get_db)):
    account(db, user.id)
    o = db.get(Order, order_id, with_for_update=True, populate_existing=True)
    if not o or o.user_id != user.id:
        raise HTTPException(404, "Order not found")
    if o.status != "pending":
        raise HTTPException(409, f"Order is already {o.status}")
    o.status = "cancelled"
    db.commit()
    return public(o)


@router.post("/paper/funds")
def funds(body: Funds, user=Depends(current_user), db=Depends(get_db)):
    acc = account(db, user.id)
    if acc.cash + body.amount < 0:
        raise HTTPException(409, "Not enough cash to withdraw")
    acc.cash += body.amount
    acc.net_deposits += body.amount
    db.add(FundMove(user_id=user.id, amount=body.amount))
    prof = db.get(RiskProfile, user.id)
    if prof:  # moving money is not a trading gain or loss
        prof.peak_equity += body.amount
        prof.day_start_equity += body.amount
    db.commit()
    return {"cash": acc.cash}


@router.get("/portfolio")
def portfolio(user=Depends(current_user), db=Depends(get_db)):
    acc = account(db, user.id)
    held = db.scalars(select(Position).where(Position.user_id == user.id)).all()
    realized = db.scalar(select(func.sum(Order.realized_pnl)).where(Order.user_id == user.id)) or 0
    db.commit()
    prices = quotes([p.symbol for p in held]) if held else {}
    if any(p.symbol not in prices for p in held):
        raise HTTPException(503, "Cannot value the portfolio without live prices")
    rows = [{"symbol": p.symbol, "quantity": p.quantity, "avg_cost": p.avg_cost, "price": prices[p.symbol],
             "unrealized": q((prices[p.symbol] - p.avg_cost) * p.quantity)} for p in held]
    value = sum((r["price"] * r["quantity"] for r in rows), Decimal(0))
    return {"cash": acc.cash, "invested": value, "equity": q(acc.cash + value), "realized": realized,
            "unrealized": sum((r["unrealized"] for r in rows), Decimal(0)),
            "net_deposits": acc.net_deposits, "positions": rows}


class Limits(BaseModel):
    risk_per_trade_pct: Decimal = Field(ge=Decimal("0.1"), le=5)
    max_daily_loss_pct: Decimal = Field(ge=Decimal("0.5"), le=20)
    max_drawdown_pct: Decimal = Field(ge=1, le=50)
    min_reward_risk: Decimal = Field(ge=0, le=10)
    max_position_pct: Decimal = Field(ge=1, le=100)
    max_exposure_pct: Decimal = Field(ge=1, le=100)
    max_positions: int = Field(ge=1, le=20)


class Switch(BaseModel):
    active: bool


class Sizing(BaseModel):
    symbol: str
    stop_loss: Decimal = Field(gt=0)


def risk_state(db, user_id, symbols=()):
    """Locked account, risk profile, positions and fresh prices."""
    acc = account(db, user_id)
    rows = held(db, user_id)
    wanted = {*symbols, *(x.symbol for x in rows)}
    prices = quotes(wanted) if wanted else {}
    if wanted - prices.keys():
        raise HTTPException(503, "Live prices are needed for this")
    return acc, risk.profile_for(db, user_id, risk.equity(acc, rows, prices)), rows, prices


def profile_view(db, user_id):
    acc, prof, rows, prices = risk_state(db, user_id)
    value = risk.equity(acc, rows, prices)
    db.commit()
    return {**{k: getattr(prof, k) for k in Limits.model_fields}, "kill_switch": prof.kill_switch,
            "equity": value, "daily_loss_pct": risk.loss_pct(prof.day_start_equity, value),
            "drawdown_pct": risk.loss_pct(prof.peak_equity, value)}


@router.get("/risk/profile")
def get_profile(user=Depends(current_user), db=Depends(get_db)):
    return profile_view(db, user.id)


@router.put("/risk/profile")
def put_profile(body: Limits, user=Depends(current_user), db=Depends(get_db)):
    prof = risk_state(db, user.id)[1]
    for k, v in body.model_dump().items():
        setattr(prof, k, v)
    db.add(RiskEvent(user_id=user.id, message="Risk limits changed"))
    db.commit()
    return profile_view(db, user.id)


@router.post("/risk/kill-switch")
def kill_switch(body: Switch, user=Depends(current_user), db=Depends(get_db)):
    acc = account(db, user.id)  # works even when prices are unavailable
    prof = db.get(RiskProfile, user.id) or risk_state(db, user.id)[1]
    prof.kill_switch = body.active
    notify(db, user.id, f"Kill switch {'on' if body.active else 'off'}", email=True)
    if body.active:  # sell orders stay, so stop-losses keep protecting positions
        cancel_pending(db, Order.user_id == user.id, Order.side == "buy")
    db.add(RiskEvent(user_id=user.id, message=f"Kill switch {'on' if body.active else 'off'}"))
    db.commit()
    return {"kill_switch": body.active}


@router.post("/risk/reset-drawdown")
def reset_drawdown(user=Depends(current_user), db=Depends(get_db)):
    acc, prof, rows, _ = risk_state(db, user.id)
    if rows:
        raise HTTPException(409, "Close all positions first")
    prof.peak_equity = acc.cash
    db.add(RiskEvent(user_id=user.id, message="Drawdown peak reset by user"))
    db.commit()
    return {"peak_equity": acc.cash}


@router.post("/risk/position-size")
def position_size(body: Sizing, user=Depends(current_user), db=Depends(get_db)):
    acc, prof, rows, prices = risk_state(db, user.id, [body.symbol])
    entry = execution_price(Order(side="buy", type="market"), prices[body.symbol])
    if body.stop_loss >= entry:
        raise HTTPException(422, "Stop-loss must be below the current price")
    qty = risk.max_quantity(acc, prof, rows, prices, body.symbol, entry, body.stop_loss)
    db.commit()
    return {"quantity": qty, "entry": entry}


@router.get("/risk/events")
def events(user=Depends(current_user), db=Depends(get_db)):
    rows = db.scalars(select(RiskEvent).where(RiskEvent.user_id == user.id).order_by(RiskEvent.id.desc()).limit(50))
    return [{"message": e.message, "created_at": e.created_at.isoformat() + "Z"} for e in rows]
