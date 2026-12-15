"""Backtests and paper performance. Backtest results are hypothetical and never touch an account."""
from typing import Literal
import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from . import indicators as ta
from .ai import SECONDS
from .automation import Kind, decide
from .db import get_db
from .models import Order
from .paper import FEE, HALF_SPREAD, SLIPPAGE
from .provider import provider
from .security import current_user

router = APIRouter(prefix="/api/v1")
COST, SPREAD, FEES = float(HALF_SPREAD + SLIPPAGE), float(HALF_SPREAD), float(FEE)


def trade_stats(pnls: list[float]) -> dict:
    wins, losses = sum(p for p in pnls if p > 0), -sum(p for p in pnls if p < 0)
    return {"trades": len(pnls), "net_pnl": round(sum(pnls), 2),
            "win_rate_pct": round(100 * sum(p > 0 for p in pnls) / len(pnls), 1) if pnls else None,
            "profit_factor": round(wins / losses, 2) if losses else None}


def simulate(bars, kind, seconds, start=10000.0, risk_pct=0.5, position_pct=20.0, reward=2.2):
    """A signal on a candle's close is filled at the next candle's open, so nothing sees the future."""
    cash, pos, order, pnls, ratios, curve = start, None, None, [], [], []

    def close(price):
        nonlocal cash, pos
        proceeds = pos["qty"] * price * (1 - FEES)
        cash += proceeds
        pnls.append(proceeds - pos["cost"])
        ratios.append(pnls[-1] / pos["risk"])
        pos = None

    for i in range(60, len(bars)):
        bar = bars[i]
        if order and order[0] == "sell" and pos:
            close(bar["open"] * (1 - COST))
        elif order and order[0] == "buy" and not pos:
            entry, distance = bar["open"] * (1 + COST), order[1] * 1.5
            if distance >= entry * 0.004 and distance < entry:
                qty = min(cash * risk_pct / 100 / distance,
                          cash * position_pct / 100 / (entry * (1 + FEES)))
                cost = qty * entry * (1 + FEES)
                cash -= cost
                pos = {"qty": qty, "cost": cost, "risk": qty * distance,
                       "stop": entry - distance, "target": entry + distance * reward}
        order = None
        if pos:  # if one candle reaches both levels, assume the stop came first
            if bar["low"] <= pos["stop"]:
                close(min(bar["open"], pos["stop"]) * (1 - COST))
            elif bar["high"] * (1 - SPREAD) >= pos["target"]:
                close(pos["target"])
        window = bars[max(0, i - 298):i + 1]  # same history length live strategies see
        side = decide(kind, window)
        if side == "buy" and not pos:
            atr = ta.atr(*([b[k] for b in window] for k in ("high", "low", "close")))[-1]
            order = ("buy", atr)
        elif side == "sell" and pos:
            order = ("sell", None)
        if pos and i == len(bars) - 1:
            close(bar["close"] * (1 - COST))
        curve.append({"time": bar["time"], "equity": cash + (pos["qty"] * bar["close"] if pos else 0)})

    values = [start] + [p["equity"] for p in curve]
    returns = [b / a - 1 for a, b in zip(values, values[1:])]
    n, year = len(returns), 365 * 86400 / seconds  # crypto trades all year
    mean = sum(returns) / n if n else 0
    dev = (sum((r - mean) ** 2 for r in returns) / n) ** 0.5 if n else 0
    down = (sum(min(r, 0) ** 2 for r in returns) / n) ** 0.5 if n else 0
    peak, drawdown = start, 0.0
    for v in values:
        peak = max(peak, v)
        drawdown = max(drawdown, 1 - v / peak)
    return {**trade_stats(pnls),
            "total_return_pct": round(100 * (values[-1] / start - 1), 2),
            "max_drawdown_pct": round(100 * drawdown, 2),
            "average_r": round(sum(ratios) / len(ratios), 2) if ratios else None,
            "sharpe": round(mean / dev * year ** 0.5, 2) if dev else None,
            "sortino": round(mean / down * year ** 0.5, 2) if down else None,
            "curve": curve}


class Backtest(BaseModel):
    symbol: str = Field(max_length=20, pattern="^[A-Z0-9]+$")
    timeframe: Literal["5m", "15m", "30m", "1h", "4h", "1d"] = "1h"
    kind: Kind


@router.post("/backtests", dependencies=[Depends(current_user)])
def backtest(body: Backtest):
    try:
        rows = provider.candles(body.symbol, body.timeframe, 1000)[:-1]  # drop the unfinished candle
    except httpx.HTTPError:
        raise HTTPException(502, "The price provider could not be reached")
    if len(rows) < 100:
        raise HTTPException(422, "Not enough history for a backtest")
    bars = [{k: float(v) if k != "time" else v for k, v in r.items()} for r in rows]
    hold = (bars[-1]["close"] * (1 - COST) * (1 - FEES)) / (bars[60]["open"] * (1 + COST) * (1 + FEES)) - 1
    return {**simulate(bars, body.kind, SECONDS[body.timeframe]), "source": provider.name,
            "from": bars[60]["time"], "to": bars[-1]["time"], "buy_and_hold_pct": round(100 * hold, 2)}


@router.get("/analytics/performance")
def performance(user=Depends(current_user), db=Depends(get_db)):
    sells = db.scalars(select(Order).where(Order.user_id == user.id, Order.status == "filled",
                                           Order.side == "sell").order_by(Order.filled_at, Order.id)).all()
    symbols = sorted({o.symbol for o in sells})
    return {**trade_stats([float(o.realized_pnl) for o in sells]),
            "by_symbol": [{"symbol": s, **trade_stats([float(o.realized_pnl) for o in sells if o.symbol == s])}
                          for s in symbols]}
