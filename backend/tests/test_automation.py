from conftest import make_user
import time
from types import SimpleNamespace
from fastapi.testclient import TestClient
from app import automation, paper
from app.db import Base, SessionLocal, engine
from app.main import app
from app.models import Instrument
from app.security import current_user


def test_approval_flow(monkeypatch):
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        make_user(db)
    with SessionLocal() as db:
        db.add(Instrument(symbol="BTCUSDT", name="Bitcoin", market="crypto"))
        db.commit()
    bars = [{"time": i, "open": 100, "high": 102, "low": 98, "close": 100} for i in range(1, 70)]
    monkeypatch.setattr(automation, "market_data", lambda *a: {"candles": bars + [bars[-1]], "stale": False})
    monkeypatch.setattr(paper, "provider", SimpleNamespace(
        tickers=lambda s: [{"symbol": "BTCUSDT", "price": "110", "time": time.time()}]))
    app.dependency_overrides[current_user] = lambda: SimpleNamespace(id=1)
    try:
        c = TestClient(app)
        s = c.post("/api/v1/strategies", json={"name": "Breakout", "symbol": "BTCUSDT", "kind": "bollinger_breakout"}).json()
        assert not s["active"] and s["mode"] == "approval"
        url = f"/api/v1/strategies/{s['id']}"
        assert c.put(url, json={"active": True, "mode": "auto"}).status_code == 422
        c.put(url, json={"active": True, "mode": "approval"})
        automation.run_once()  # records the starting candle only
        bars.append({"time": 70, "open": 100, "high": 111, "low": 99, "close": 110})
        automation.run_once()
        automation.run_once()  # same candle: no second proposal
        [p] = c.get("/api/v1/proposals").json()
        assert c.get("/api/v1/orders").json() == []  # nothing before approval
        done = c.post(f"/api/v1/proposals/{p['id']}/approve").json()
        assert done["status"] == "executed", done
        assert c.post(f"/api/v1/proposals/{p['id']}/approve").status_code == 409
    finally:
        app.dependency_overrides.clear()
