import pyotp
from fastapi.testclient import TestClient
from app.db import Base, engine
from app.main import app
from app.security import make_token

A = "/api/v1/auth"
CREDS = {"email": "jane@example.com", "password": "a-long-password-1"}


def test_auth_flow(tmp_path, monkeypatch):
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    monkeypatch.chdir(tmp_path)
    c = TestClient(app)
    assert c.post(f"{A}/register", json={**CREDS, "full_name": "Jane"}).status_code == 202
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


def test_admin_and_user_pages_are_separate(tmp_path, monkeypatch):
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("app.auth.settings.owner_email", "boss@example.com")
    c = TestClient(app)
    boss = {"email": "boss@example.com", "password": "a-long-password-1"}
    c.post(f"{A}/register", json={**boss, "full_name": "Boss"})
    c.post(f"{A}/register", json={**CREDS, "full_name": "Jane"})
    assert c.post(f"{A}/login", json=boss).status_code == 403  # admin on the user page
    assert c.post(f"{A}/login", json={**boss, "portal": "admin"}).status_code == 200
    assert c.post(f"{A}/login", json={**CREDS, "portal": "admin"}).status_code == 403
    assert c.post(f"{A}/login", json=CREDS).status_code == 200  # no two-factor needed
