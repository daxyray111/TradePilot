import pyotp
from fastapi.testclient import TestClient
from app.config import settings
from app.db import Base, engine
from app.main import app
from app.security import make_token

A = "/api/v1/auth"
CREDS = {"email": "jane@example.com", "password": "a-long-password-1"}


def test_auth_flow(tmp_path, monkeypatch):
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(settings, "require_email_verification", True)
    c = TestClient(app)
    assert c.post(f"{A}/register", json={**CREDS, "full_name": "Jane"}).status_code == 202
    c.post(f"{A}/verify-email", json={"token": make_token("verify", 5, sub="1")})
    r = c.post(f"{A}/login", json=CREDS)
    head = {"Authorization": "Bearer " + r.json()["access_token"]}
    assert c.get("/api/v1/users/me", headers=head).json()["trading_mode"] == "paper"
    assert c.get("/api/v1/admin/users", headers=head).status_code == 403

    old = c.cookies["refresh"]
    assert c.post(f"{A}/refresh").status_code == 200
    c.cookies.clear()
    assert c.post(f"{A}/refresh", headers={"Cookie": f"refresh={old}"}).status_code == 401
    assert c.get("/api/v1/users/me", headers=head).status_code == 401  # reuse killed session

    head = {"Authorization": "Bearer " + c.post(f"{A}/login", json=CREDS).json()["access_token"]}
    secret = c.post(f"{A}/2fa/setup", headers=head).json()["secret"]
    code = pyotp.TOTP(secret).now()
    assert c.post(f"{A}/2fa/verify", headers=head, json={"code": code}).status_code == 200
    assert c.post(f"{A}/login", json=CREDS).status_code == 401


def fresh(monkeypatch, tmp_path):
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    monkeypatch.chdir(tmp_path)
    return TestClient(app)


def test_simple_signup_and_login_without_email(tmp_path, monkeypatch):
    c = fresh(monkeypatch, tmp_path)
    r = c.post(f"{A}/register", json={**CREDS, "full_name": "Jane"})
    assert r.status_code == 202 and r.json()["verified"] is True
    assert c.post(f"{A}/register", json={**CREDS, "full_name": "Jane"}).status_code == 409
    assert c.post(f"{A}/login", json=CREDS).status_code == 200
    # successful logins never lock anyone out
    for _ in range(40):
        assert c.post(f"{A}/login", json=CREDS).status_code == 200


def test_lockout_only_after_failures_and_clears(tmp_path, monkeypatch):
    c = fresh(monkeypatch, tmp_path)
    c.post(f"{A}/register", json={**CREDS, "full_name": "Jane"})
    for _ in range(8):
        assert c.post(f"{A}/login", json={**CREDS, "password": "wrong-password"}).status_code == 401
    assert c.post(f"{A}/login", json=CREDS).status_code == 429


def test_admin_has_separate_pages(tmp_path, monkeypatch):
    c = fresh(monkeypatch, tmp_path)
    admin = {"email": "boss@example.com", "password": "admin-password-1", "full_name": "Boss"}
    monkeypatch.setattr(settings, "admin_secret_code", "")
    assert c.post(f"{A}/admin/register", json={**admin, "secret_code": "x"}).status_code == 403  # disabled
    monkeypatch.setattr(settings, "admin_secret_code", "open-sesame")
    assert c.post(f"{A}/admin/register", json={**admin, "secret_code": "nope"}).status_code == 403
    assert c.post(f"{A}/admin/register", json={**admin, "secret_code": "open-sesame"}).status_code == 202
    assert c.post(f"{A}/login", json=admin).status_code == 403  # admins use /admin
    r = c.post(f"{A}/admin/login", json=admin)
    assert r.status_code == 200
    head = {"Authorization": "Bearer " + r.json()["access_token"]}
    assert c.get("/api/v1/admin/users", headers=head).status_code == 200
    c.post(f"{A}/register", json={**CREDS, "full_name": "Jane"})
    assert c.post(f"{A}/admin/login", json=CREDS).status_code == 403  # traders cannot use it


def test_owner_is_seeded_and_status_reports(tmp_path, monkeypatch):
    from app.auth import seed_owner
    c = fresh(monkeypatch, tmp_path)
    monkeypatch.setattr(settings, "owner_email", "Owner@Example.com")
    monkeypatch.setattr(settings, "admin_password", "owner-password-1")
    seed_owner()
    r = c.post(f"{A}/admin/login", json={"email": "owner@example.com", "password": "owner-password-1"})
    assert r.status_code == 200
    s = c.get("/api/v1/status").json()
    assert s["backend"] == "ok" and s["database"] == "ok"
