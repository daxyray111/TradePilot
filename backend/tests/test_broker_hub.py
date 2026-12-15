import time
from decimal import Decimal
from types import SimpleNamespace
from fastapi.testclient import TestClient
from app import broker_hub as hub
from app.db import Base, SessionLocal, engine
from app.main import app
from app.models import OptionContract, User
from app.security import current_user

ROWS = [{"symbol": s, "lastPrice": p, "priceChangePercent": c, "quoteVolume": v} for s, p, c, v in [
    ("BTCUSDT", "100", "1.5", "900000"), ("LTCETH", "0.03", "-0.5", "5"), ("ETHUSDT", "3000", "-2", "500000"),
    ("DOGEUSDT", "0.1", "4", "400000"), ("XYZUSDT", "1", "0", "1")]]


def test_broker_hub(monkeypatch):
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    monkeypatch.setattr(hub, "provider", SimpleNamespace(all_24h=lambda: ROWS, sparkline=lambda s: [1.0, 2.0]))
    hub._cache.update(at=0.0, rows={})
    app.dependency_overrides[current_user] = lambda: SimpleNamespace(id=1)
    with SessionLocal() as db:
        db.add(User(id=1, email="a@b.co", password_hash="x", full_name="A"))
        db.commit()
    try:
        c = TestClient(app)
        ov = c.get("/api/v1/broker/overview").json()
        ids = {a["kind"]: a["id"] for a in ov["accounts"]}
        assert ov["demo_total"] == 20000 and ov["real_total"] == 0

        # real accounts are off: no deposits, no trades
        assert c.post("/api/v1/broker/deposit", json={"account_id": ids["real"], "amount": "10"}).status_code == 403
        assert c.post("/api/v1/broker/options/buy", json={"account_id": ids["real"], "key": "opt-real-1", "symbol": "1HZ100V",
                                                         "side": "rise", "stake": "5", "duration": 15}).status_code == 403
        assert c.post("/api/v1/broker/transfer", json={"from_id": ids["demo_options"], "to_id": ids["real"], "amount": "5"}).status_code == 403

        # options: deterministic prices, settlement, idempotency
        assert hub.index_price("1HZ100V", 1_797_300_000) == Decimal("2237.09")
        assert hub.index_price("1HZ100V", 1_800_000_000) == hub.index_price("1HZ100V", 1_800_000_000)
        mk = c.get("/api/v1/broker/options/markets").json()
        assert len(mk["markets"]) == 5 and len(mk["markets"][0]["series"]) == 31
        buy = {"account_id": ids["demo_options"], "key": "opt-demo-1", "symbol": "1HZ100V", "side": "rise", "stake": "100", "duration": 15}
        first = c.post("/api/v1/broker/options/buy", json=buy).json()
        assert first["status"] == "open" and first["payout"] == 195
        assert c.post("/api/v1/broker/options/buy", json=buy).json()["id"] == first["id"]
        assert c.get("/api/v1/broker/options/contracts").json()["balance"] == 9900
        assert c.post("/api/v1/broker/options/buy", json={**buy, "key": "opt-demo-2", "duration": 7}).status_code == 422
        assert c.post("/api/v1/broker/options/buy", json={**buy, "key": "opt-demo-3", "stake": "5000"}).status_code == 422
        with SessionLocal() as db:  # let the contract expire
            row = db.get(OptionContract, first["id"])
            row.expires_at = int(time.time()) - 1
            row.opened_at -= 20
            db.commit()
        done = c.get("/api/v1/broker/options/contracts").json()
        status = done["contracts"][0]["status"]
        assert status in ("won", "lost", "draw")
        assert done["balance"] == {"won": 10095, "lost": 9900, "draw": 10000}[status]

        # exchange: real prices, simulated fills
        m = c.get("/api/v1/broker/exchange/markets").json()
        assert [r["pair"] for r in m["markets"]][:2] == ["BTC/USDT", "ETH/USDT"] and m["total"] == 4  # XYZ is not listed
        assert [r["pair"] for r in c.get("/api/v1/broker/exchange/markets?sort=gainers").json()["markets"]][0] == "DOGE/USDT"
        assert c.get("/api/v1/broker/exchange/markets?q=ltc").json()["markets"][0]["quote"] == "ETH"
        t = {"key": "ex-trade-1", "symbol": "BTCUSDT", "side": "buy", "amount": "1000", "unit": "quote"}
        bought = c.post("/api/v1/broker/exchange/trade", json=t).json()
        assert abs(Decimal(str(bought["quote_amount"])) - 1000) < Decimal("0.01")
        assert c.post("/api/v1/broker/exchange/trade", json=t).json()["id"] == bought["id"]
        bal = {b["asset"]: b["amount"] for b in c.get("/api/v1/broker/exchange/balances").json()}
        assert abs(bal["USDT"] - 9000) < 0.01 and 9.98 < bal["BTC"] < 9.99  # 0.1% fee taken from what is received
        assert c.post("/api/v1/broker/exchange/trade", json={**t, "key": "ex-trade-2", "amount": "99999"}).status_code == 409
        sold = c.post("/api/v1/broker/exchange/trade", json={**t, "key": "ex-trade-3", "side": "sell", "amount": bal["BTC"], "unit": "base"})
        assert sold.status_code == 201
        end = {b["asset"]: b["amount"] for b in c.get("/api/v1/broker/exchange/balances").json()}
        assert list(end) == ["USDT"] and 9990 < end["USDT"] < 10000  # fees and spread cost a little
        assert len(c.get("/api/v1/broker/exchange/trades").json()) == 2

        # wallet moves
        assert c.post("/api/v1/broker/transfer", json={"from_id": ids["demo_options"], "to_id": ids["demo_exchange"], "amount": "50"}).status_code == 200
        assert c.post("/api/v1/broker/transfer", json={"from_id": ids["demo_options"], "to_id": ids["demo_exchange"], "amount": "90000"}).status_code == 409
        assert c.post("/api/v1/broker/demo/reset", json={"account_id": ids["demo_exchange"]}).json()["balance"] == 10000
        assert c.post("/api/v1/broker/withdraw", json={"account_id": ids["demo_options"], "amount": "5"}).status_code == 409
    finally:
        app.dependency_overrides.clear()


def test_profit_sharing_on_options_and_exchange(monkeypatch):
    from app.models import ProfitShare, ShareConsent, ShareTerms
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    rows = [dict(r) for r in ROWS]
    monkeypatch.setattr(hub, "provider", SimpleNamespace(all_24h=lambda: rows))
    level = {"v": Decimal("100")}
    monkeypatch.setattr(hub, "index_price", lambda s, t: level["v"])
    app.dependency_overrides[current_user] = lambda: SimpleNamespace(id=1)
    with SessionLocal() as db:
        db.add(User(id=1, email="a@b.co", password_hash="x", full_name="A"))
        db.add(ShareTerms(id=1, trader_pct=Decimal(30)))
        db.commit()
    try:
        c = TestClient(app)
        ids = {a["kind"]: a["id"] for a in c.get("/api/v1/broker/overview").json()["accounts"]}

        def play(key, side, exit_price):
            level["v"] = Decimal("100")
            buy = {"account_id": ids["demo_options"], "key": key, "symbol": "1HZ100V", "side": side, "stake": "100", "duration": 15}
            cid = c.post("/api/v1/broker/options/buy", json=buy).json()["id"]
            level["v"] = Decimal(exit_price)
            with SessionLocal() as db:
                row = db.get(OptionContract, cid)
                row.expires_at = int(time.time()) - 1
                db.commit()
            return c.get("/api/v1/broker/options/contracts").json()

        play("share-opt-1", "rise", "110")  # a win, but nobody has accepted the terms
        assert c.get("/api/v1/broker/options/contracts").json()["balance"] == 10095
        with SessionLocal() as db:
            assert db.query(ProfitShare).count() == 0
            db.add(ShareConsent(user_id=1, terms_id=1))
            db.commit()

        done = play("share-opt-2", "fall", "90")  # a win of 95 with consent: owner gets 70% = 66.5
        assert done["balance"] == 10095 + 95 - Decimal("66.5") and done["contracts"][0]["owner_share"] == 66.5
        lost = play("share-opt-3", "rise", "90")  # a loss of 100 is recorded and must be recovered first
        assert lost["balance"] == 10095 + 95 - Decimal("66.5") - 100
        play("share-opt-4", "rise", "110")  # +95 only recovers the loss: nothing is shared
        with SessionLocal() as db:
            shares = db.query(ProfitShare).order_by(ProfitShare.id).all()
            assert [(r.source, r.net, r.eligible, r.owner_share) for r in shares] == [
                ("options", 95, 95, Decimal("66.5")), ("options", -100, 0, 0), ("options", 95, 0, 0)]

        # exchange: buying and crypto-to-crypto swaps realize nothing; cashing out to USDT does
        buy = {"key": "share-ex-01", "symbol": "BTCUSDT", "side": "buy", "amount": "1000", "unit": "quote"}
        assert c.post("/api/v1/broker/exchange/trade", json=buy).json()["owner_share"] == 0
        for r in rows:
            if r["symbol"] == "BTCUSDT":
                r["lastPrice"] = "150"
        hub._cache["at"] = 0.0
        btc = {b["asset"]: b["amount"] for b in c.get("/api/v1/broker/exchange/balances").json()}["BTC"]
        sell = c.post("/api/v1/broker/exchange/trade", json={**buy, "key": "share-ex-02", "side": "sell", "amount": str(btc), "unit": "base"}).json()
        assert sell["owner_share"] > 0
        with SessionLocal() as db:
            r = db.query(ProfitShare).filter_by(source="exchange").one()
            assert r.ref_id == sell["id"] and r.net > 400 and r.gross - r.expenses == r.net
            assert r.trader_share + r.owner_share == r.eligible and abs(r.eligible - (r.net - 5)) < Decimal('0.000001')  # past net 90, already shared 95
        usdt = {b["asset"]: b["amount"] for b in c.get("/api/v1/broker/exchange/balances").json()}["USDT"]
        assert abs(Decimal(str(usdt)) - (10000 - 1000 + Decimal(btc) * Decimal("149.96250") * Decimal("0.999") - Decimal(str(sell["owner_share"])))) < Decimal("0.01")
    finally:
        app.dependency_overrides.clear()


def test_first_visit_race_does_not_500():
    """Two first requests can both see 'no wallets'; the loser must read the winner's rows instead of failing."""
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        db.add(User(id=1, email="a@b.co", password_hash="x", full_name="A"))
        db.commit()
    with SessionLocal() as winner, SessionLocal() as loser:
        hub.wallets(winner, 1)
        winner.commit()
        real_scalars = loser.scalars
        loser.scalars = lambda *a, **k: iter([])  # the loser's first look finds nothing, as in a real race
        try:
            rows = hub.wallets(loser, 1)
        finally:
            loser.scalars = real_scalars
        assert set(rows) == {"demo_options", "demo_exchange", "real"} and all(w.id for w in rows.values())
        loser.commit()
        assert loser.query(hub.Wallet).count() == 3
