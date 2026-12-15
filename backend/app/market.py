import time
from decimal import Decimal
from typing import Literal
import httpx
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.dialects import postgresql, sqlite
from . import indicators as ta
from .db import get_db
from .models import Candle, Instrument
from .provider import provider
from .security import current_user

router = APIRouter(prefix="/api/v1", dependencies=[Depends(current_user)])
Timeframe = Literal["1m", "5m", "15m", "30m", "1h", "4h", "1d", "1w", "1M"]
FIELDS = ("open", "high", "low", "close", "volume")
_fetched: dict[tuple, float] = {}  # (symbol, timeframe) -> last successful fetch


@router.get("/instruments")
def instruments(db=Depends(get_db)):
    return [{"symbol": i.symbol, "name": i.name, "market": i.market}
            for i in db.scalars(select(Instrument).order_by(Instrument.symbol))]


@router.get("/markets")
def markets(db=Depends(get_db)):
    return sorted(set(db.scalars(select(Instrument.market))))


@router.get("/markets/prices")
def prices(db=Depends(get_db)):
    symbols = list(db.scalars(select(Instrument.symbol).order_by(Instrument.symbol)))
    try:
        return {"source": provider.name, "prices": provider.tickers(symbols) if symbols else []}
    except httpx.HTTPError:
        raise HTTPException(502, "The price provider could not be reached")


def save(db, instrument_id, timeframe, rows):
    insert = (postgresql if db.bind.dialect.name == "postgresql" else sqlite).insert
    stmt = insert(Candle).values([
        {"instrument_id": instrument_id, "timeframe": timeframe, "time": r["time"],
         **{f: Decimal(r[f]) for f in FIELDS}} for r in rows])
    db.execute(stmt.on_conflict_do_update(
        index_elements=["instrument_id", "timeframe", "time"],
        set_={f: stmt.excluded[f] for f in FIELDS}))
    db.commit()


@router.get("/markets/candles")
def candles(symbol: str, timeframe: Timeframe = "1h", db=Depends(get_db)):
    inst = db.scalar(select(Instrument).where(Instrument.symbol == symbol.upper()))
    if not inst:
        raise HTTPException(404, "Unknown instrument")
    key, stale = (inst.symbol, timeframe), False
    if time.monotonic() - _fetched.get(key, -999) > 4:
        try:
            rows = provider.candles(inst.symbol, timeframe)
            if rows:
                save(db, inst.id, timeframe, rows)
            _fetched[key] = time.monotonic()
        except httpx.HTTPError:
            stale = True  # fall back to stored candles, clearly marked
    stored = db.scalars(select(Candle).where(Candle.instrument_id == inst.id, Candle.timeframe == timeframe)
                        .order_by(Candle.time.desc()).limit(300)).all()[::-1]
    if not stored:
        raise HTTPException(502, "No price data available from the provider")
    data = [{"time": c.time, **{f: float(getattr(c, f)) for f in FIELDS}} for c in stored]
    h, l, c = ([d[f] for d in data] for f in ("high", "low", "close"))
    macd, signal = ta.macd(c)
    upper, lower = ta.bollinger(c)
    return {"source": provider.name, "stale": stale, "candles": data, "indicators": {
        "ema20": ta.ema(c, 20), "sma50": ta.sma(c, 50), "rsi14": ta.rsi(c), "macd": macd,
        "macd_signal": signal, "atr14": ta.atr(h, l, c), "bb_upper": upper, "bb_lower": lower,
        "stoch14": ta.stochastic(h, l, c)}}
