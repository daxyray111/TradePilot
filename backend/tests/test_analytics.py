from app import analytics


def bars(n):
    return [{"time": i * 3600, "open": 100.0, "high": 100.5, "low": 99.5, "close": 100.0, "volume": 1.0}
            for i in range(n)]


def test_fills_next_open_and_charges_costs(monkeypatch):
    monkeypatch.setattr(analytics, "decide", lambda kind, w: {80: "buy", 90: "sell"}.get(len(w)))
    r = analytics.simulate(bars(120), "ema_crossover", 3600)
    assert r["trades"] == 1 and r["net_pnl"] < 0  # flat market: only costs
    assert r["curve"][79 - 60]["equity"] == 10000  # nothing filled on the signal candle


def test_stop_limits_loss(monkeypatch):
    monkeypatch.setattr(analytics, "decide", lambda kind, w: "buy" if len(w) == 80 else None)
    data = bars(120)
    data[85]["low"] = 90.0
    r = analytics.simulate(data, "ema_crossover", 3600)
    assert r["trades"] == 1 and r["average_r"] < -1  # costs make it worse than the planned risk


def test_stats():
    s = analytics.trade_stats([10, -5])
    assert (s["win_rate_pct"], s["profit_factor"], s["net_pnl"]) == (50.0, 2.0, 5)
