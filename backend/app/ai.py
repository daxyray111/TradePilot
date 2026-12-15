from datetime import timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from . import llm, signals
from .db import get_db
from .market import Timeframe, candles
from .models import AiSignal, Instrument, now
from .security import current_user, rate_limit

router = APIRouter(prefix="/api/v1/ai")
SECONDS = {"1m": 60, "5m": 300, "15m": 900, "30m": 1800, "1h": 3600, "4h": 14400,
           "1d": 86400, "1w": 604800, "1M": 2592000}


class Analyse(BaseModel):
    symbol: str = Field(max_length=20)
    timeframe: Timeframe = "1h"


def public(row: AiSignal):
    return {**row.data, "id": row.id, "symbol": row.symbol, "timeframe": row.timeframe,
            "created_at": row.created_at.replace(tzinfo=timezone.utc).isoformat()}


@router.post("/analyze", status_code=201)
def analyze(body: Analyse, user=Depends(current_user), db=Depends(get_db)):
    rate_limit(f"ai:{user.id}", 10, 60)
    market = candles(body.symbol, body.timeframe, db)
    data = signals.analyse(market["candles"][:-1], market["stale"])  # drop the forming candle
    expires = now() + timedelta(seconds=SECONDS[body.timeframe])
    data.update(market="crypto", data_source=market["source"],
                expires_at=expires.replace(tzinfo=timezone.utc).isoformat())
    data["ai_commentary"] = llm.commentary({**data, "symbol": body.symbol, "timeframe": body.timeframe})
    row = AiSignal(user_id=user.id, symbol=body.symbol.upper(), timeframe=body.timeframe, data=data)
    db.add(row)
    db.commit()
    return public(row)


def rank(r):
    """Buy setups first (this account can only buy), then agreement, then volume."""
    return ({"BUY": 0, "HOLD": 1, "SELL": 2}[r["direction"]], -r["confidence"], -(r.get("volume_vs_average") or 0))


@router.get("/scan")
def scan(timeframe: Timeframe = "1h", user=Depends(current_user), db=Depends(get_db)):
    rate_limit(f"scan:{user.id}", 6, 60)
    results, failed, source = [], [], None
    for symbol in db.scalars(select(Instrument.symbol).order_by(Instrument.symbol)).all():
        try:
            market = candles(symbol, timeframe, db)
        except HTTPException:
            failed.append(symbol)
            continue
        source = market["source"]
        results.append({"symbol": symbol, **signals.analyse(market["candles"][:-1], market["stale"])})
    results.sort(key=rank)
    top = results[0] if results and results[0]["direction"] == "BUY" else None
    if top:
        top["ai_commentary"] = llm.commentary({**top, "timeframe": timeframe})
    return {"results": results, "failed": failed, "source": source, "timeframe": timeframe}


@router.get("/signals")
def history(user=Depends(current_user), db=Depends(get_db)):
    rows = db.scalars(select(AiSignal).where(AiSignal.user_id == user.id).order_by(AiSignal.id.desc()).limit(20))
    return [public(r) for r in rows]


@router.get("/analysis/{signal_id}")
def one(signal_id: int, user=Depends(current_user), db=Depends(get_db)):
    row = db.get(AiSignal, signal_id)
    if not row or row.user_id != user.id:
        raise HTTPException(404, "Analysis not found")
    return public(row)
