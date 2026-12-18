from conftest import make_user
from types import SimpleNamespace
import httpx
from fastapi.testclient import TestClient
from app import brokers
from app.db import Base, SessionLocal, engine
from app.main import app
from app.models import BrokerAccount
from app.security import current_user, hasher


def test_testnet_orders(monkeypatch):
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        make_user(db)
    sent = []

    def handler(request):
        assert request.url.host == "testnet.binance.vision"
        if request.url.path.endswith("/account"):
            return httpx.Response(200, json={"balances": []})
        if request.url.path.endswith("/price"):
            return httpx.Response(200, json={"price": "100"})
        if request.method == "POST":
            sent.append(1)
            raise httpx.ReadTimeout("slow")
        return httpx.Response(200, json={"status": "FILLED", "executedQty": "1"})

    monkeypatch.setattr(brokers, "transport", httpx.MockTransport(handler))
    user = SimpleNamespace(id=1, password_hash=hasher.hash("pw"))
    app.dependency_overrides[current_user] = lambda: user
    try:
        c = TestClient(app)
        body = {"broker": "binance_testnet", "label": "Test", "api_key": "k" * 20, "api_secret": "s" * 20}
        assert c.post("/api/v1/brokers/connect", json={**body, "password": "no"}).status_code == 403
        assert "secret" not in c.post("/api/v1/brokers/connect", json={**body, "password": "pw"}).text
        with SessionLocal() as db:
            assert db.get(BrokerAccount, 1).api_secret != "s" * 20
        url = "/api/v1/brokers/accounts/1"
        ticket = {"key": "ticket-0001", "symbol": "BTCUSDT", "side": "buy", "type": "market", "quantity": "1"}
        assert c.post(f"{url}/orders", json=ticket).json()["status"] == "unknown"  # never assume filled
        c.post(f"{url}/orders", json=ticket)
        assert len(sent) == 1
        c.post(f"{url}/reconcile")
        assert c.get(f"{url}/orders").json()[0]["status"] == "FILLED"
        user.id = 2
        assert c.get(f"{url}/orders").status_code == 404
    finally:
        app.dependency_overrides.clear()


def test_live_account_needs_switch_consent_and_is_single(monkeypatch):
    from app import security
    security._hits.clear()  # the connect rate limit is per user id and shared across tests
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        make_user(db)

    def handler(request):
        assert request.url.host == "api.binance.com"
        if "apiRestrictions" in request.url.path:
            return httpx.Response(200, json={"enableWithdrawals": False})
        return httpx.Response(200, json={"balances": []})

    monkeypatch.setattr(brokers, "transport", httpx.MockTransport(handler))
    user = SimpleNamespace(id=1, password_hash=hasher.hash("pw"))
    app.dependency_overrides[current_user] = lambda: user
    body = {"broker": "binance_live", "label": "Mine", "api_key": "k" * 20, "api_secret": "s" * 20, "password": "pw"}
    try:
        c = TestClient(app)
        monkeypatch.setattr(brokers.settings, "live_trading", False)
        assert c.post("/api/v1/brokers/connect", json={**body, "accept_risk": True}).status_code == 403
        monkeypatch.setattr(brokers.settings, "live_trading", True)
        assert c.post("/api/v1/brokers/connect", json=body).status_code == 400  # no consent
        assert c.post("/api/v1/brokers/connect", json={**body, "accept_risk": True}).status_code == 201
        assert c.post("/api/v1/brokers/connect", json={**body, "accept_risk": True}).status_code == 409  # one only
        assert c.get("/api/v1/brokers/accounts").json()[0]["broker"] == "binance_live"
    finally:
        app.dependency_overrides.clear()
