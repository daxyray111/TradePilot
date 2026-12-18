import hashlib, smtplib, time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from pathlib import Path
import httpx, jwt, pyotp
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from cryptography.fernet import Fernet
from fastapi import Depends, HTTPException
from fastapi.security import HTTPBearer
from .config import settings
from .db import get_db
from .models import Session, User

hasher = PasswordHasher()  # Argon2id
DUMMY_HASH = hasher.hash("timing-equaliser")
fernet = Fernet(settings.encryption_key)
bearer = HTTPBearer()
_hits: dict[str, list[float]] = defaultdict(list)


def check_password(stored: str, given: str) -> bool:
    try:
        return hasher.verify(stored, given)
    except VerificationError:
        return False


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def make_token(purpose: str, minutes: int, **claims) -> str:
    exp = datetime.now(timezone.utc) + timedelta(minutes=minutes)
    return jwt.encode({**claims, "purpose": purpose, "exp": exp}, settings.secret_key, "HS256")


def read_token(token: str, purpose: str) -> dict:
    try:
        data = jwt.decode(token, settings.secret_key, algorithms=["HS256"])
    except jwt.PyJWTError:
        raise HTTPException(401, "Invalid or expired token")
    if data.get("purpose") != purpose:
        raise HTTPException(401, "Invalid or expired token")
    return data


def rate_limit(key: str, limit: int = 10, window: int = 60):
    t = time.monotonic()
    _hits[key] = [h for h in _hits[key] if t - h < window]
    if len(_hits[key]) >= limit:
        raise HTTPException(429, "Too many attempts, try again shortly")
    _hits[key].append(t)


def rate_check(key: str, limit: int, window: int = 60):
    """Block when `limit` failures were recorded in the window. Does not count this call."""
    t = time.monotonic()
    _hits[key] = [h for h in _hits[key] if t - h < window]
    if len(_hits[key]) >= limit:
        raise HTTPException(429, f"Too many failed attempts. Please wait {max(1, window // 60)} minute(s) and try again.")


def rate_fail(key: str):
    _hits[key].append(time.monotonic())


def rate_clear(key: str):
    _hits.pop(key, None)


def use_totp(user: User, code: str) -> bool:
    """Accept a current code once only."""
    totp = pyotp.TOTP(fernet.decrypt(user.totp_secret.encode()).decode())
    step = int(time.time()) // 30
    for s in (step - 1, step, step + 1):
        if s > user.totp_last_step and totp.at(s * 30) == code:
            user.totp_last_step = s
            return True
    return False


def send_mail(to: str, subject: str, body: str):
    if settings.resend_api_key:  # HTTPS API: works where outbound SMTP is blocked
        r = httpx.post("https://api.resend.com/emails", timeout=10,
                       headers={"Authorization": f"Bearer {settings.resend_api_key}"},
                       json={"from": settings.mail_from, "to": [to], "subject": subject, "text": body})
        r.raise_for_status()  # the caller logs it; notification emails stay queued and are retried
        return
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = settings.mail_from, to, subject
    msg.set_content(body)
    if not settings.smtp_host:
        Path("outbox").mkdir(exist_ok=True)
        Path(f"outbox/{time.time_ns()}.txt").write_text(f"To: {to}\n{subject}\n\n{body}\n")
        return
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as s:
        s.starttls()
        s.login(settings.smtp_user, settings.smtp_password)
        s.send_message(msg)


def current_user(cred=Depends(bearer), db=Depends(get_db)) -> User:
    data = read_token(cred.credentials, "access")
    session = db.get(Session, data["sid"])
    user = db.get(User, int(data["sub"]))
    if not session or session.revoked or not user or not user.is_active:
        raise HTTPException(401, "Session ended")
    return user


def require_role(*names: str):
    def guard(user: User = Depends(current_user)):
        if not {r.name for r in user.roles} & set(names):
            raise HTTPException(403, "Not permitted")
        return user
    return guard
