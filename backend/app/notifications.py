"""In-app notifications. Important ones are also emailed, only after they are committed."""
import asyncio, logging
from datetime import datetime
from fastapi import APIRouter, Depends
from sqlalchemy import func, select, update
from .db import SessionLocal, get_db
from .models import Notification, User
from .security import current_user, send_mail

router = APIRouter(prefix="/api/v1/notifications")


def notify(db, user_id: int, message: str, email: bool = False):
    """Joins the caller's transaction, so a rolled-back event leaves no notification."""
    db.add(Notification(user_id=user_id, message=message[:200], email_due=email))


def send_emails():
    with SessionLocal() as db:
        ids = list(db.scalars(select(Notification.id).where(Notification.email_due)
                              .order_by(Notification.id).limit(20)))
    for note_id in ids:
        try:
            with SessionLocal() as db:
                note = db.get(Notification, note_id)
                user = db.get(User, note.user_id)
                if user:
                    send_mail(user.email, "TradePilot AI alert", note.message)
                note.email_due = False
                db.commit()
        except Exception:
            logging.exception("Notification %s not emailed, will retry", note_id)


async def mailer():
    while True:
        try:
            await asyncio.to_thread(send_emails)
        except Exception:
            logging.exception("Mailer failed")
        await asyncio.sleep(15)


@router.get("")
def listing(user=Depends(current_user), db=Depends(get_db)):
    mine = Notification.user_id == user.id
    rows = db.scalars(select(Notification).where(mine).order_by(Notification.id.desc()).limit(50))
    return {"unread": db.scalar(select(func.count()).select_from(Notification).where(mine, ~Notification.read)),
            "items": [{"id": n.id, "message": n.message, "read": n.read,
                       "created_at": n.created_at.isoformat() + "Z"} for n in rows]}


@router.post("/read", status_code=204)
def mark_read(user=Depends(current_user), db=Depends(get_db)):
    db.execute(update(Notification).where(Notification.user_id == user.id).values(read=True))
    db.commit()
