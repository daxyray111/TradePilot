from conftest import make_user
import time
from decimal import Decimal
from types import SimpleNamespace
from fastapi.testclient import TestClient
from app import notifications, paper
from app.db import Base, SessionLocal, engine
from app.main import app
from app.models import Instrument, User
from app.security import current_user


def test_paper_trading(monkeypatch):
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        make_user(db)
    with SessionLocal() as db:
        db.add(Instrument(symbol="BTCUSDT", name="Bitcoin", market="crypto"))
        db.commit()
    last = {"price": "100"}
    monkeypatch.setattr(paper, "provider", SimpleNamespace(
        tickers=lambda s: [{"symbol": "BTCUSDT", "price": last["price"], "time": time.time()}]))
    app.dependency_overrides[current_user] = lambda: SimpleNamespace(id=1)
    try:
        c = TestClient(app)
        buy = {"key": "order-0001", "symbol": "BTCUSDT", "side": "buy", "type": "market", "quantity": "2",
               "stop_loss": "80", "take_profit": "150"}
        first = c.post("/api/v1/orders", json=buy).json()
        assert first["status"] == "filled"
        assert c.post("/api/v1/orders", json=buy).json()["id"] == first["id"]  # no duplicate
        assert len(c.get("/api/v1/orders").json()) == 3  # buy, stop-loss, take-profit
        stop = {**buy, "stop_loss": None, "take_profit": None, "key": "order-0002", "side": "sell", "type": "stop", "price": "90"}
        assert c.post("/api/v1/orders", json=stop).json()["status"] == "pending"
        last["price"] = "89"
        paper.match_pending()
        p = c.get("/api/v1/portfolio").json()
        assert p["positions"] == [] and Decimal(str(p["realized"])) < -22
        assert abs(Decimal(str(p["cash"])) - Decimal("10000") - Decimal(str(p["realized"]))) < Decimal("0.001")
        assert not [o for o in c.get("/api/v1/orders").json() if o["status"] == "pending"]
        size = c.post("/api/v1/risk/position-size", json={"symbol": "BTCUSDT", "stop_loss": "80"}).json()
        sized = {**buy, "key": "order-0004", "quantity": str(size["quantity"])}
        assert c.post("/api/v1/orders", json=sized).json()["status"] == "filled"
        c.post("/api/v1/risk/kill-switch", json={"active": True})
        blocked = c.post("/api/v1/orders", json={**buy, "key": "order-0005"}).json()
        assert blocked["reason"] == "Kill switch is on"
        last["price"] = "151"  # take-profit still works with the switch on
        paper.match_pending()
        assert c.get("/api/v1/portfolio").json()["positions"] == []
        c.post("/api/v1/risk/kill-switch", json={"active": False})
        big = {**buy, "key": "order-0003", "quantity": "1000"}
        assert c.post("/api/v1/orders", json=big).json()["status"] == "rejected"
        notes = c.get("/api/v1/notifications").json()
        assert any(n["message"].startswith("Take-profit hit") for n in notes["items"])
        sent = []
        monkeypatch.setattr(notifications, "send_mail", lambda *a: sent.append(a))
        notifications.send_emails()
        count = len(sent)
        notifications.send_emails()
        assert count and len(sent) == count  # each alert is emailed once
        assert c.post("/api/v1/notifications/read").status_code == 204
        assert c.get("/api/v1/notifications").json()["unread"] == 0
    finally:
        app.dependency_overrides.clear()
