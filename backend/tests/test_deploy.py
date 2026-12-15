from types import SimpleNamespace
import httpx
from app import security
from app.config import Settings


def make(url, **kw):
    return Settings(database_url=url, secret_key="s" * 40, encryption_key="k", _env_file=None, **kw)


def test_hosted_postgres_urls_get_the_psycopg_driver():
    for given in ("postgres://u:p@h:5432/db", "postgresql://u:p@h:5432/db", "postgresql+psycopg://u:p@h:5432/db"):
        assert make(given).database_url == "postgresql+psycopg://u:p@h:5432/db"
    assert make("sqlite:///./x.db").database_url == "sqlite:///./x.db"


def test_email_goes_over_https_when_resend_is_configured(monkeypatch):
    sent = []

    def fake_post(url, headers, json, timeout):
        sent.append((url, headers, json))
        return SimpleNamespace(raise_for_status=lambda: None)

    monkeypatch.setattr(security, "settings", SimpleNamespace(resend_api_key="re_key", mail_from="no-reply@x.io", smtp_host=""))
    monkeypatch.setattr(security.httpx, "post", fake_post)
    security.send_mail("a@b.co", "Hello", "Body")
    url, headers, body = sent[0]
    assert url == "https://api.resend.com/emails" and headers["Authorization"] == "Bearer re_key"
    assert body == {"from": "no-reply@x.io", "to": ["a@b.co"], "subject": "Hello", "text": "Body"}


def test_failed_email_raises_so_it_is_retried(monkeypatch):
    import pytest
    def boom(*a, **k):
        r = httpx.Response(500, request=httpx.Request("POST", "https://api.resend.com/emails"))
        return SimpleNamespace(raise_for_status=r.raise_for_status)
    monkeypatch.setattr(security, "settings", SimpleNamespace(resend_api_key="k", mail_from="a@b.co", smtp_host=""))
    monkeypatch.setattr(security.httpx, "post", boom)
    with pytest.raises(httpx.HTTPStatusError):
        security.send_mail("a@b.co", "s", "b")
