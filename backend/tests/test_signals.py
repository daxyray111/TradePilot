import math
from app import signals


def series(f):
    return [{"open": f(i - 1), "high": f(i) + 1, "low": f(i) - 1, "close": f(i), "volume": 10} for i in range(120)]


def test_hold_when_unclear_or_stale():
    assert signals.analyse(series(lambda i: 100))["direction"] == "HOLD"
    assert signals.analyse(series(lambda i: 100 + i), stale=True)["direction"] == "HOLD"
    assert signals.analyse([])["direction"] == "HOLD"


def test_levels_are_consistent():
    seen = set()
    for drift in (0.4, -0.4):
        for phase in range(12):
            s = signals.analyse(series(lambda i: 100 + drift * i + 3 * math.sin((i + phase) / 2)))
            seen.add(s["direction"])
            if s["direction"] == "BUY":
                assert s["stop_loss"] < s["price"] < s["take_profit"]
            if s["direction"] == "SELL":
                assert s["take_profit"] < s["price"] < s["stop_loss"]
    assert {"BUY", "SELL"} <= seen


def test_scan_ranks_buy_first():
    from app.ai import rank
    rows = [{"direction": d, "confidence": c} for d, c in (("SELL", 100), ("HOLD", 80), ("BUY", 60), ("BUY", 100))]
    assert [(r["direction"], r["confidence"]) for r in sorted(rows, key=rank)] == [("BUY", 100), ("BUY", 60), ("HOLD", 80), ("SELL", 100)]
