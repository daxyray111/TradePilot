from datetime import timedelta
from decimal import Decimal
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, SecretStr, model_validator
from sqlalchemy import select
from .adapters import REGISTRY, BrokerError, Unknown
from .config import settings
from .db import get_db
from .models import AuditLog, BrokerAccount, BrokerOrder, RiskProfile, now
from .security import check_password, current_user, fernet, rate_limit

router = APIRouter(prefix="/api/v1/brokers")
MAX_NOTIONAL = Decimal("1000")  # per test order, in the quote currency
OPEN = ("submitting", "unknown", "NEW", "PARTIALLY_FILLED", "PENDING_NEW")
transport = None  # replaced in tests


class Connect(BaseModel):
    broker: Literal["binance_testnet", "binance_live"]
    label: str = Field(min_length=1, max_length=40)
    api_key: SecretStr = Field(min_length=10, max_length=200)
    api_secret: SecretStr = Field(min_length=10, max_length=200)
    password: SecretStr
    accept_risk: bool = False  # must be true for a real-money account


class Disconnect(BaseModel):
    account_id: int


class Ticket(BaseModel):
    key: str = Field(min_length=8, max_length=36, pattern="^[A-Za-z0-9_-]+$")
    symbol: str = Field(pattern="^[A-Z0-9]{5,20}$")
    side: Literal["buy", "sell"]
    type: Literal["market", "limit"]
    quantity: Decimal = Field(gt=0, decimal_places=8)
    price: Decimal | None = Field(None, gt=0, decimal_places=8)

    @model_validator(mode="after")
    def price_matches_type(self):
        if (self.type == "limit") != (self.price is not None):
            raise ValueError("Only limit orders take a price")
        return self


def owned(db, user, account_id) -> BrokerAccount:
    row = db.get(BrokerAccount, account_id)
    if not row or row.user_id != user.id or not row.active:
        raise HTTPException(404, "Broker account not found")
    return row


def allowed(broker: str):
    if broker == "binance_live" and not settings.live_trading:
        raise HTTPException(403, "Real accounts are not enabled on this platform")


def adapter(row: BrokerAccount):
    allowed(row.broker)
    key, secret = (fernet.decrypt(v.encode()).decode() for v in (row.api_key, row.api_secret))
    return REGISTRY[row.broker](key, secret, transport)


def ask(fn, *args):
    try:
        return fn(*args)
    except BrokerError as e:
        raise HTTPException(400, f"Broker: {e}")
    except Unknown as e:
        raise HTTPException(502, str(e))


def view(o: BrokerOrder):
    return {k: getattr(o, k) for k in ("id", "client_id", "symbol", "side", "type", "quantity", "price",
                                       "status", "executed_qty", "reason")}


@router.get("")
def registry(user=Depends(current_user)):
    return {k: v.capabilities for k, v in REGISTRY.items() if k != "binance_live" or settings.live_trading}


@router.post("/connect", status_code=201)
def connect(body: Connect, user=Depends(current_user), db=Depends(get_db)):
    rate_limit(f"connect:{user.id}", 5, 300)
    if not check_password(user.password_hash, body.password.get_secret_value()):
        raise HTTPException(403, "Password is incorrect")
    allowed(body.broker)
    if body.broker == "binance_live":
        if not body.accept_risk:
            raise HTTPException(400, "Please confirm you understand that real money can be lost")
        if db.scalar(select(BrokerAccount.id).where(BrokerAccount.user_id == user.id, BrokerAccount.active,
                                                   BrokerAccount.broker == "binance_live")):
            raise HTTPException(409, "You already have a live account linked. Disconnect it first to link another")
    key, secret = body.api_key.get_secret_value(), body.api_secret.get_secret_value()
    ask(REGISTRY[body.broker](key, secret, transport).connect)  # verify before storing
    row = BrokerAccount(user_id=user.id, broker=body.broker, label=body.label,
                        api_key=fernet.encrypt(key.encode()).decode(),
                        api_secret=fernet.encrypt(secret.encode()).decode())
    db.add(row)
    db.add(AuditLog(user_id=user.id, action="broker_connected", ip="api"))
    db.commit()
    return {"id": row.id, "label": row.label, "broker": row.broker}


@router.get("/accounts")
def accounts(user=Depends(current_user), db=Depends(get_db)):
    rows = db.scalars(select(BrokerAccount).where(BrokerAccount.user_id == user.id, BrokerAccount.active))
    return [{"id": r.id, "label": r.label, "broker": r.broker} for r in rows]


@router.post("/disconnect", status_code=204)
def disconnect(body: Disconnect, user=Depends(current_user), db=Depends(get_db)):
    row = owned(db, user, body.account_id)
    row.active, row.api_key, row.api_secret = False, "", ""  # credentials are erased
    db.add(AuditLog(user_id=user.id, action="broker_disconnected", ip="api"))
    db.commit()


@router.get("/accounts/{account_id}/balances")
def balances(account_id: int, user=Depends(current_user), db=Depends(get_db)):
    return ask(adapter(owned(db, user, account_id)).get_balances)


@router.get("/accounts/{account_id}/orders")
def orders(account_id: int, user=Depends(current_user), db=Depends(get_db)):
    owned(db, user, account_id)
    rows = db.scalars(select(BrokerOrder).where(BrokerOrder.account_id == account_id)
                      .order_by(BrokerOrder.id.desc()).limit(50))
    return [view(o) for o in rows]


def apply(o: BrokerOrder, result: dict):
    o.status, o.executed_qty, o.reason = result["status"], Decimal(result.get("executedQty", "0")), None


@router.post("/accounts/{account_id}/orders", status_code=201)
def submit(account_id: int, body: Ticket, user=Depends(current_user), db=Depends(get_db)):
    account = owned(db, user, account_id)
    broker = adapter(account)
    cap = Decimal(settings.live_max_order) if account.broker == "binance_live" else MAX_NOTIONAL
    old = db.scalar(select(BrokerOrder).where(BrokerOrder.account_id == account_id,
                                              BrokerOrder.client_id == body.key))
    if old:
        return view(old)
    prof = db.get(RiskProfile, user.id)
    if body.side == "buy" and prof and prof.kill_switch:
        raise HTTPException(409, "Kill switch is on")
    price = body.price or Decimal(ask(broker.get_market_data, body.symbol)["price"])
    if body.side == "buy" and price * body.quantity > cap:
        raise HTTPException(409, f"Orders are capped at {cap} per buy")
    o = BrokerOrder(user_id=user.id, account_id=account_id, client_id=body.key, status="submitting",
                    **body.model_dump(exclude={"key"}))
    db.add(o)
    db.commit()  # recorded before sending, so it can always be reconciled
    try:
        apply(o, broker.submit_order(o.symbol, o.side, o.type, body.quantity, body.price, o.client_id))
    except BrokerError as e:
        o.status, o.reason = "REJECTED", str(e)[:160]
    except Unknown as e:
        o.status, o.reason = "unknown", f"{e}. Use Refresh status before ordering again."
    db.commit()
    return view(o)


@router.delete("/accounts/{account_id}/orders/{order_id}")
def cancel(account_id: int, order_id: int, user=Depends(current_user), db=Depends(get_db)):
    broker = adapter(owned(db, user, account_id))
    o = db.get(BrokerOrder, order_id)
    if not o or o.account_id != account_id:
        raise HTTPException(404, "Order not found")
    apply(o, ask(broker.cancel_order, o.symbol, o.client_id))
    db.commit()
    return view(o)


@router.post("/accounts/{account_id}/reconcile")
def reconcile(account_id: int, user=Depends(current_user), db=Depends(get_db)):
    broker = adapter(owned(db, user, account_id))
    rows = db.scalars(select(BrokerOrder).where(BrokerOrder.account_id == account_id,
                                                BrokerOrder.status.in_(OPEN))).all()
    for o in rows:
        try:
            apply(o, broker.get_order(o.symbol, o.client_id))
        except BrokerError as e:
            if e.code == -2013 and o.created_at < now() - timedelta(minutes=1):
                o.status, o.reason = "not_found", "The broker has no record of this order"
        except Unknown:
            pass
    db.commit()
    return {"checked": len(rows)}
