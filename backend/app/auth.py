from typing import Literal
import secrets
from datetime import timedelta
import pyotp
from fastapi import APIRouter, BackgroundTasks, Cookie, Depends, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select, update
from .config import settings
from .db import get_db
from .models import AuditLog, Role, Session, User, now
from .notifications import notify
from .security import (DUMMY_HASH, check_password, current_user, digest, fernet, hasher,
                       make_token, rate_limit, read_token, require_role, send_mail, use_totp)

router = APIRouter(prefix="/api/v1")


class Register(BaseModel):
    email: EmailStr
    password: str = Field(min_length=12, max_length=128)
    full_name: str = Field(min_length=1, max_length=120)


class Login(BaseModel):
    email: EmailStr
    password: str = Field(max_length=128)
    otp: str | None = None
    portal: Literal["user", "admin"] = "user"


class Token(BaseModel):
    token: str


class Email(BaseModel):
    email: EmailStr


class Reset(Token):
    password: str = Field(min_length=12, max_length=128)


class Code(BaseModel):
    code: str


class Profile(BaseModel):
    full_name: str = Field(min_length=1, max_length=120)


def audit(db, request, action, user_id=None):
    db.add(AuditLog(user_id=user_id, action=action, ip=request.client.host))


def find(db, email):
    return db.scalar(select(User).where(User.email == email.lower()))


def public(u: User):
    return {"id": u.id, "email": u.email, "full_name": u.full_name, "trading_mode": u.trading_mode,
            "two_factor": u.totp_enabled, "roles": [r.name for r in u.roles]}


def issue(db, response: Response, user: User, session: Session | None = None):
    secret = secrets.token_urlsafe(32)
    if not session:
        session = Session(id=secrets.token_hex(16), user_id=user.id,
                          expires_at=now() + timedelta(days=settings.refresh_days))
        db.add(session)
    session.token_hash = digest(secret)
    db.commit()
    response.set_cookie("refresh", f"{session.id}.{secret}", httponly=True, samesite="strict",
                        secure=settings.cookie_secure, path="/api/v1/auth",
                        max_age=int((session.expires_at - now()).total_seconds()))
    access = make_token("access", settings.access_minutes, sub=str(user.id), sid=session.id)
    return {"access_token": access, "token_type": "bearer"}


@router.post("/auth/register", status_code=202)
def register(body: Register, request: Request, tasks: BackgroundTasks, db=Depends(get_db)):
    rate_limit(f"reg:{request.client.host}", 5)
    password_hash = hasher.hash(body.password)
    if not find(db, body.email):
        role = db.scalar(select(Role).where(Role.name == "trader")) or Role(name="trader")
        user = User(email=body.email.lower(), password_hash=password_hash,
                    full_name=body.full_name, roles=[role], verified=True)
        if settings.owner_email and user.email == settings.owner_email.strip().lower():
            sa = db.scalar(select(Role).where(Role.name == "super_admin")) or Role(name="super_admin")
            if not db.scalar(select(User.id).join(User.roles).where(Role.name == "super_admin")):
                user.roles.append(sa)  # first owner registration only
        db.add(user)
        db.flush()
        audit(db, request, "register", user.id)
        db.commit()
    return {"message": "Account created. You can log in now."}


@router.post("/auth/verify-email")
def verify_email(body: Token, db=Depends(get_db)):
    user = db.get(User, int(read_token(body.token, "verify")["sub"]))
    if not user:
        raise HTTPException(401, "Invalid or expired token")
    user.verified = True
    if settings.owner_email and user.email == settings.owner_email.strip().lower():
        role = db.scalar(select(Role).where(Role.name == "super_admin")) or Role(name="super_admin")
        if role not in user.roles:  # safe: only whoever can read this inbox can verify it
            user.roles.append(role)
    db.commit()
    return {"message": "Email verified"}


@router.post("/auth/login")
def login(body: Login, request: Request, response: Response, db=Depends(get_db)):
    rate_limit(f"login-ip:{request.client.host}", 20)
    rate_limit(f"login:{body.email.lower()}", 5, 300)
    user = find(db, body.email)
    ok = check_password(user.password_hash if user else DUMMY_HASH, body.password)
    if ok and user and user.is_active and user.verified:
        is_admin = bool({r.name for r in user.roles} & {"admin", "super_admin"})
        if body.portal == "admin" and not is_admin:
            raise HTTPException(403, "This is not an administrator account")
        if body.portal == "user" and is_admin:
            raise HTTPException(403, "Administrators log in on the /admin page")
        if not user.totp_enabled or (body.otp and use_totp(user, body.otp)):
            audit(db, request, "login", user.id)
            return issue(db, response, user)
        raise HTTPException(401, "Two-factor code required or invalid")
    audit(db, request, "login_failed", user.id if user else None)
    db.commit()
    raise HTTPException(401, "Invalid credentials or email not verified")


@router.post("/auth/refresh")
def refresh(response: Response, refresh: str | None = Cookie(None), db=Depends(get_db)):
    sid, _, secret = (refresh or "").partition(".")
    session = db.get(Session, sid, with_for_update=True)
    if not session or session.revoked or session.expires_at < now():
        raise HTTPException(401, "Please log in again")
    user = db.get(User, session.user_id)
    if not secrets.compare_digest(session.token_hash, digest(secret)) or not user.is_active:
        session.revoked = True  # token reuse: end the session
        db.commit()
        raise HTTPException(401, "Please log in again")
    return issue(db, response, user, session)


@router.post("/auth/logout", status_code=204)
def logout(response: Response, refresh: str | None = Cookie(None), db=Depends(get_db)):
    sid, _, secret = (refresh or "").partition(".")
    session = db.get(Session, sid)
    if session and secrets.compare_digest(session.token_hash, digest(secret)):
        session.revoked = True
        db.commit()
    response.delete_cookie("refresh", path="/api/v1/auth")


@router.post("/auth/forgot-password", status_code=202)
def forgot(body: Email, request: Request, tasks: BackgroundTasks, db=Depends(get_db)):
    rate_limit(f"forgot:{request.client.host}", 3, 300)
    user = find(db, body.email)
    if user:
        token = make_token("reset", 30, sub=str(user.id), v=digest(user.password_hash))
        tasks.add_task(send_mail, user.email, "Password reset", "Reset token:\n" + token)
    return {"message": "If the account exists, an email has been sent."}


@router.post("/auth/reset-password")
def reset(body: Reset, request: Request, db=Depends(get_db)):
    data = read_token(body.token, "reset")
    user = db.get(User, int(data["sub"]))
    if not user or data["v"] != digest(user.password_hash):
        raise HTTPException(401, "Invalid or expired token")
    user.password_hash = hasher.hash(body.password)
    db.execute(update(Session).where(Session.user_id == user.id).values(revoked=True))
    audit(db, request, "password_reset", user.id)
    notify(db, user.id, "Your password was changed", email=True)
    db.commit()
    return {"message": "Password changed"}


@router.post("/auth/2fa/setup")
def setup_2fa(user: User = Depends(current_user), db=Depends(get_db)):
    if user.totp_enabled:
        raise HTTPException(409, "Two-factor is already enabled")
    secret = pyotp.random_base32()
    user.totp_secret = fernet.encrypt(secret.encode()).decode()
    db.commit()
    return {"secret": secret, "uri": pyotp.TOTP(secret).provisioning_uri(user.email, issuer_name="TradePilot AI")}


@router.post("/auth/2fa/verify")
def verify_2fa(body: Code, request: Request, user: User = Depends(current_user), db=Depends(get_db)):
    rate_limit(f"2fa:{user.id}", 5, 300)
    if not user.totp_secret or not use_totp(user, body.code):
        raise HTTPException(400, "Invalid code")
    user.totp_enabled = True
    audit(db, request, "2fa_enabled", user.id)
    notify(db, user.id, "Two-factor login was enabled", email=True)
    db.commit()
    return {"message": "Two-factor enabled"}


@router.get("/users/me")
def me(user: User = Depends(current_user)):
    return public(user)


@router.put("/users/me")
def update_me(body: Profile, user: User = Depends(current_user), db=Depends(get_db)):
    user.full_name = body.full_name
    db.commit()
    return public(user)


@router.get("/admin/users")
def users(offset: int = 0, db=Depends(get_db),
          _=Depends(require_role("admin", "super_admin"))):
    return [public(u) for u in db.scalars(select(User).order_by(User.id).offset(offset).limit(50))]
