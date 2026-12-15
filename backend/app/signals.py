"""Rule-based signals from closed candles. Deterministic, so every result can be audited."""
from statistics import fmean
from . import indicators as ta


def pattern(prev, last) -> str:
    body, span = abs(last["close"] - last["open"]), last["high"] - last["low"]
    if span and body / span < 0.1:
        return "doji (indecision)"
    up, was_up = last["close"] > last["open"], prev["close"] > prev["open"]
    if up != was_up and body > abs(prev["close"] - prev["open"]):
        return "bullish engulfing" if up else "bearish engulfing"
    return "none notable"


def analyse(candles: list[dict], stale: bool = False) -> dict:
    if len(candles) < 60:
        return {"direction": "HOLD", "confidence": 0, "explanation": "Not enough price history (60 closed candles needed)."}
    h, l, c, v = ([x[k] for x in candles] for k in ("high", "low", "close", "volume"))
    price, atr = c[-1], ta.atr(h, l, c)[-1]
    ema, sma, rsi = ta.ema(c, 20)[-1], ta.sma(c, 50)[-1], ta.rsi(c)[-1]
    macd, signal = (x[-1] for x in ta.macd(c))
    stoch = ta.stochastic(h, l, c)[-1]
    vote = lambda a, b: (a > b) - (a < b)
    checks = {"EMA 20 against SMA 50": vote(ema, sma), "Price against EMA 20": vote(price, ema),
              "MACD against its signal": vote(macd, signal), "RSI against 50": vote(rsi, 50),
              "Stochastic against 50": vote(stoch, 50)}
    score = sum(checks.values())
    direction = "BUY" if score >= 3 else "SELL" if score <= -3 else "HOLD"
    reasons = []
    if stale:
        reasons.append("the price data is out of date")
    if atr == 0:
        reasons.append("the market is not moving")
    elif h[-1] - l[-1] > 3 * atr:
        reasons.append("the last candle's range is abnormally large")
    if (direction == "BUY" and rsi > 70) or (direction == "SELL" and rsi < 30):
        reasons.append("the move is already stretched (RSI)")
    if direction == "HOLD":
        reasons.append("the indicators disagree")
    if reasons:
        direction = "HOLD"
    support, resistance = min(l[-50:]), max(h[-50:])
    average_volume = fmean(v[-21:-1])
    out = {
        "direction": direction, "confidence": round(abs(score) / len(checks) * 100),
        "trend": "up" if ema > sma else "down" if ema < sma else "flat", "price": price,
        "volatility_atr_pct": round(atr / price * 100, 2),
        "volume_vs_average": round(v[-1] / average_volume, 2) if average_volume else None,
        "support": support, "resistance": resistance,
        "fibonacci": {str(r): resistance - (resistance - support) * r for r in (0.382, 0.5, 0.618)},
        "candle_pattern": pattern(candles[-2], candles[-1]),
        "indicators": {k: ("bullish" if x > 0 else "bearish" if x < 0 else "neutral") for k, x in checks.items()},
    }
    if direction == "HOLD":
        out["explanation"] = "Do not trade: " + "; ".join(reasons) + "."
        return out
    s = 1 if direction == "BUY" else -1
    out.update(entry_zone=sorted([price - 0.25 * atr, price + 0.25 * atr]), stop_loss=price - s * 1.5 * atr,
               take_profit=price + s * 3.3 * atr, risk_reward=2.2,
               invalidation=f"A close {'below' if s > 0 else 'above'} the stop-loss level.")
    agree = [k for k, x in checks.items() if x == s]
    out["explanation"] = f"{len(agree)} of {len(checks)} checks point {'up' if s > 0 else 'down'}: {', '.join(agree)}."
    if (s > 0 and out["take_profit"] > resistance) or (s < 0 and out["take_profit"] < support):
        out["explanation"] += " The target lies beyond the recent range, so it may not be reached."
    if s < 0:
        out["explanation"] += " Use this only to exit a holding; short selling is not supported."
    return out
