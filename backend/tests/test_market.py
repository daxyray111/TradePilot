import httpx
from fastapi.testclient import TestClient
from app import indicators as ta, market
from app.db import Base, SessionLocal, engine
from app.main import app
from app.models import Instrument
from app.provider import Binance
from app.security import current_user


def test_indicators():
    assert ta.sma([1, 2, 3, 4], 2) == [None, 1.5, 2.5, 3.5]
    assert ta.rsi(list(range(20)))[-1] == 100
    assert len(ta.macd(list(range(10)))[1]) == 10


def test_candles_and_stale_fallback(monkeypatch):
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        db.add(Instrument(symbol="BTCUSDT", name="Bitcoin", market="crypto"))
        db.commit()
    rows = [[i * 3600000, "1.5", "2", "1", "1.7", "10"] for i in range(60)]
    ok = Binance(httpx.MockTransport(lambda r: httpx.Response(200, json=rows)))
    down = Binance(httpx.MockTransport(lambda r: httpx.Response(503)))
    app.dependency_overrides[current_user] = lambda: None
    try:
        c = TestClient(app)
        url = "/api/v1/markets/candles?symbol=BTCUSDT"
        monkeypatch.setattr(market, "provider", ok)
        body = c.get(url).json()
        assert len(body["candles"]) == 60 and not body["stale"]
        market._fetched.clear()
        monkeypatch.setattr(market, "provider", down)
        assert c.get(url).json()["stale"]
    finally:
        app.dependency_overrides.clear()
