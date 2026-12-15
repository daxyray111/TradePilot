"""Strategies that propose or place PAPER orders. Every order goes through the same risk checks."""
import asyncio, logging
from datetime import timedelta
from decimal import Decimal, ROUND_DOWN
from types import SimpleNamespace
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from . import indicators as ta, paper, risk, signals
from .ai import SECONDS
from .db import SessionLocal, get_db
from .notifications import notify
from .market import Timeframe, candles as market_data
from .models import Instrument, Order, Position, Proposal, Strategy, now
from .security import current_user

router = APIRouter(prefix="/api/v1")
Kind = Literal["ema_crossover", "rsi_reversal", "macd_momentum", "bollinger_breakout", "multi_indicator"]


def decide(kind: str, bars: list[dict]) -> str | None:
    """'buy', 'sell' or None for the latest closed candle."""
    c = [b["close"] for b in bars]
    if len(c) < 60:
        return None
    up = lambda a, b: a[-2] is not None and a[-2] <= b[-2] and a[-1] > b[-1]
    if kind == "multi_indicator":
        return {"BUY": "buy", "SELL": "sell"}.get(signals.analyse(bars)["direction"])
    if kind == "ema_crossover":
        a, b = ta.ema(c, 9), ta.ema(c, 21)
        buy, sell = up(a, b), up(b, a)
    elif kind == "macd_momentum":
        a, b = ta.macd(c)
        buy, sell = up(a, b), up(b, a)
    elif kind == "rsi_reversal":
        r = ta.rsi(c)
        buy, sell = up(r, [30] * len(c)), up([70] * len(c), r)
    else:
        upper, mid = ta.bollinger(c)[0], ta.sma(c, 20)
        buy, sell = up(c, upper), up(mid, c)
    return "buy" if buy else "sell" if sell else None


def open_entry(db, s: Strategy) -> Order | None:
    """This strategy's buy that still has a stop-loss or take-profit waiting."""
    ids = select(Proposal.order_id).where(Proposal.strategy_id == s.id, Proposal.side == "buy")
    parents = select(Order.parent_id).where(Order.status == "pending", Order.parent_id.in_(ids))
    return db.scalar(select(Order).where(Order.id.in_(parents)).limit(1))


def execute(db, s: Strategy, p: Proposal):
    user = SimpleNamespace(id=p.user_id)
    order = {"key": f"strategy-{p.id}", "symbol": s.symbol, "side": p.side, "type": "market"}
    entry_order = open_entry(db, s)
    if p.side == "buy":
        acc, prof, rows, prices = paper.risk_state(db, p.user_id, [s.symbol])
        entry = paper.execution_price(Order(side="buy", type="market"), prices[s.symbol])
        distance = p.atr * Decimal("1.5")
        stop = paper.q(entry - distance)
        size = (risk.max_quantity(acc, prof, rows, prices, s.symbol, entry, stop) * Decimal("0.99")
                ).quantize(Decimal("0.000001"), ROUND_DOWN)
        if entry_order or distance < entry * Decimal("0.004") or stop <= 0 or size <= 0:
            p.status, p.reason = "rejected", ("Already in a position" if entry_order else
                                              "Move is too small to cover costs, or no room within limits")
            db.commit()
            return
        reward = max(prof.min_reward_risk, Decimal(2)) + Decimal("0.2")
        order.update(quantity=size, stop_loss=stop, take_profit=paper.q(entry + distance * reward))
    else:
        pos = db.get(Position, (p.user_id, s.symbol))
        if not entry_order or not pos:
            p.status, p.reason = "rejected", "Nothing from this strategy to sell"
            db.commit()
            return
        order.update(quantity=min(entry_order.quantity, pos.quantity))
    result = paper.place(paper.NewOrder(**order), user, db)
    p.order_id, p.reason = result["id"], result["reason"]
    p.status = "executed" if result["status"] == "filled" else "rejected"
    if p.side == "sell" and p.status == "executed":
        paper.cancel_pending(db, Order.parent_id == entry_order.id)
    db.commit()


def run_once():
    with SessionLocal() as db:
        ids = list(db.scalars(select(Strategy.id).where(Strategy.active)))
    for strategy_id in ids:
        try:
            with SessionLocal() as db:
                s = db.get(Strategy, strategy_id)
                data = market_data(s.symbol, s.timeframe, db)
                bars = data["candles"][:-1]
                if data["stale"] or not bars or bars[-1]["time"] <= s.last_candle:
                    continue
                first, s.last_candle = s.last_candle == 0, bars[-1]["time"]
                side = None if first else decide(s.kind, bars)  # act only on candles after activation
                if side and (side == "buy") == (open_entry(db, s) is None):
                    atr = ta.atr(*([b[k] for b in bars] for k in ("high", "low", "close")))[-1]
                    p = Proposal(strategy_id=s.id, user_id=s.user_id, candle_time=s.last_candle, side=side,
                                 atr=Decimal(str(round(atr, 8))),
                                 expires_at=now() + timedelta(seconds=SECONDS[s.timeframe]))
                    db.add(p)
                    if s.mode == "approval":
                        notify(db, s.user_id, f"{s.name} proposes to {side} {s.symbol}. Approve it on Strategies.", email=True)
                    db.commit()
                    if s.mode == "auto":
                        execute(db, s, p)
                db.commit()
        except Exception:
            logging.exception("Strategy %s failed", strategy_id)


async def runner():
    while True:
        try:
            await asyncio.to_thread(run_once)
        except Exception:  # keep running after a database or network outage
            logging.exception("Strategy run failed")
        await asyncio.sleep(15)


class NewStrategy(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    symbol: str = Field(max_length=20)
    timeframe: Timeframe = "1h"
    kind: Kind


class Change(BaseModel):
    active: bool
    mode: Literal["approval", "auto"]
    confirm: bool = False


def view(s: Strategy):
    return {k: getattr(s, k) for k in ("id", "name", "symbol", "timeframe", "kind", "mode", "active")}


@router.get("/strategies")
def strategies(user=Depends(current_user), db=Depends(get_db)):
    return [view(s) for s in db.scalars(select(Strategy).where(Strategy.user_id == user.id).order_by(Strategy.id))]


@router.post("/strategies", status_code=201)
def create(body: NewStrategy, user=Depends(current_user), db=Depends(get_db)):
    if not db.scalar(select(Instrument.id).where(Instrument.symbol == body.symbol)):
        raise HTTPException(404, "Unknown instrument")
    if len(strategies(user, db)) >= 10:
        raise HTTPException(409, "You can have up to 10 strategies")
    s = Strategy(user_id=user.id, mode="approval", **body.model_dump())  # always starts off and supervised
    db.add(s)
    db.commit()
    return view(s)


@router.put("/strategies/{strategy_id}")
def change(strategy_id: int, body: Change, user=Depends(current_user), db=Depends(get_db)):
    s = db.get(Strategy, strategy_id)
    if not s or s.user_id != user.id:
        raise HTTPException(404, "Strategy not found")
    if body.active and body.mode == "auto" and not body.confirm:
        raise HTTPException(422, "Confirm that this strategy may place paper orders on its own")
    if body.active and not s.active:
        s.last_candle = 0
    s.active, s.mode = body.active, body.mode
    db.commit()
    return view(s)


@router.get("/proposals")
def proposals(user=Depends(current_user), db=Depends(get_db)):
    rows = db.execute(select(Proposal, Strategy).join(Strategy, Strategy.id == Proposal.strategy_id)
                      .where(Proposal.user_id == user.id).order_by(Proposal.id.desc()).limit(30))
    return [{"id": p.id, "strategy": s.name, "symbol": s.symbol, "side": p.side, "reason": p.reason,
             "status": "expired" if p.status == "pending" and p.expires_at < now() else p.status}
            for p, s in rows]


@router.post("/proposals/{proposal_id}/{action}")
def respond(proposal_id: int, action: Literal["approve", "decline"],
            user=Depends(current_user), db=Depends(get_db)):
    p = db.get(Proposal, proposal_id, with_for_update=True)
    if not p or p.user_id != user.id:
        raise HTTPException(404, "Proposal not found")
    if p.status != "pending" or p.expires_at < now():
        raise HTTPException(409, "This proposal is no longer open")
    if action == "decline":
        p.status = "declined"
        db.commit()
    else:
        execute(db, db.get(Strategy, p.strategy_id), p)
    return {"status": p.status, "reason": p.reason}
