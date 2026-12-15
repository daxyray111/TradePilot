"""Profit sharing on DEMO trades (paper terminal, Options and Exchange). Records are only ever added, never edited."""
from decimal import Decimal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import event, func, select
from sqlalchemy.orm import Session
from .db import get_db
from .models import FundMove, ProfitShare, RiskProfile, ShareConsent, ShareTerms, User, now
from .security import current_user, require_role

router = APIRouter(prefix="/api/v1/sharing")
owner_only = require_role("super_admin")
Q = Decimal("0.00000001")
SUMS = ("gross", "expenses", "net", "eligible", "trader_share", "owner_share")


@event.listens_for(Session, "before_flush")
def append_only(session, ctx, instances):
    """Financial records can be added but never changed or removed, whatever code runs."""
    for obj in (*session.dirty, *session.deleted):
        if isinstance(obj, (ProfitShare, ShareTerms)) and (obj in session.deleted or session.is_modified(obj)):
            raise RuntimeError(f"{type(obj).__name__} records are append-only")


def current_terms(db):
    return db.scalar(select(ShareTerms).order_by(ShareTerms.id.desc()).limit(1))


def consent(db, user_id, terms):
    return terms and db.scalar(select(ShareConsent).where(ShareConsent.user_id == user_id,
                               ShareConsent.terms_id == terms.id, ShareConsent.revoked_at.is_(None)))


def record(db, user_id, source, ref_id, net, expenses, order_id=None) -> Decimal:
    """Shares one realized result and returns the owner's share (0 without authorization).
    (source, ref_id) is unique, so one order, contract or trade is shared once at most."""
    terms = current_terms(db)
    if not consent(db, user_id, terms):
        return Decimal(0)  # no authorization, no deduction
    net, expenses = Decimal(net).quantize(Q), Decimal(expenses).quantize(Q)  # exact in the 10-digit columns, so gross - expenses == net
    past_net, past_eligible = db.execute(select(func.coalesce(func.sum(ProfitShare.net), 0),
        func.coalesce(func.sum(ProfitShare.eligible), 0)).where(ProfitShare.user_id == user_id)).one()
    # earlier losses, from any product, must be recovered before anything is shared again
    eligible = max(Decimal(0), Decimal(past_net) + net - Decimal(past_eligible)).quantize(Q)
    trader = (eligible * terms.trader_pct / 100).quantize(Q)
    owner = eligible - trader
    db.add(ProfitShare(user_id=user_id, order_id=order_id, source=source, ref_id=ref_id, terms_id=terms.id,
                       gross=net + expenses, expenses=expenses, net=net, eligible=eligible, trader_pct=terms.trader_pct,
                       trader_share=trader, owner_share=owner))
    db.flush()
    return owner


def settle(db, acc, order, fee_rate):
    """Paper sale. Runs in the same transaction as the sale."""
    cost = order.fill_price * order.quantity - order.fee - order.realized_pnl  # includes the buy fee
    expenses = (order.fee + cost * fee_rate / (1 + fee_rate)).quantize(Q)
    owner = record(db, order.user_id, "paper", order.id, order.realized_pnl, expenses, order_id=order.id)
    if not owner and not consent(db, order.user_id, current_terms(db)):
        return
    acc.cash -= owner
    prof = db.get(RiskProfile, order.user_id)
    if prof:  # the owner's share is not a trading loss
        prof.peak_equity -= owner
        prof.day_start_equity -= owner
    db.flush()


def row(r):
    return {k: getattr(r, k) for k in ("id", "user_id", "order_id", "source", "ref_id", "terms_id", "trader_pct", "created_at", *SUMS)}


def totals(rows):
    return {k: sum((getattr(r, k) for r in rows), Decimal(0)) for k in SUMS}


@router.get("")
def mine(user=Depends(current_user), db=Depends(get_db)):
    terms = current_terms(db)
    rows = db.scalars(select(ProfitShare).where(ProfitShare.user_id == user.id).order_by(ProfitShare.id.desc())).all()
    moves = db.scalars(select(FundMove).where(FundMove.user_id == user.id, FundMove.amount < 0).order_by(FundMove.id.desc())).all()
    return {"terms": {"id": terms.id, "trader_pct": terms.trader_pct}, "accepted": bool(consent(db, user.id, terms)),
            "totals": totals(rows), "rows": [row(r) for r in rows[:100]],
            "withdrawals": [{"amount": -m.amount, "created_at": m.created_at.isoformat() + "Z"} for m in moves[:100]]}


class Consent(BaseModel):
    terms_id: int
    accept: bool


@router.post("/consent")
def set_consent(body: Consent, user=Depends(current_user), db=Depends(get_db)):
    terms = current_terms(db)
    if body.terms_id != terms.id:
        raise HTTPException(409, "The terms changed. Reload and read them again.")
    active = consent(db, user.id, terms)
    if body.accept and not active:
        db.add(ShareConsent(user_id=user.id, terms_id=terms.id))
    elif not body.accept and active:
        active.revoked_at = now()
    db.commit()
    return {"accepted": body.accept}


@router.get("/admin")
def admin(_=Depends(owner_only), db=Depends(get_db)):
    rows = db.scalars(select(ProfitShare).order_by(ProfitShare.id.desc())).all()
    emails = dict(db.execute(select(User.id, User.email)).all())
    traders = [{"email": emails.get(u), **totals([r for r in rows if r.user_id == u])} for u in sorted({r.user_id for r in rows})]
    return {"trader_pct": current_terms(db).trader_pct, "totals": totals(rows), "traders": traders,
            "rows": [{**row(r), "email": emails.get(r.user_id)} for r in rows[:200]]}


class Terms(BaseModel):
    trader_pct: Decimal = Field(ge=0, le=100, decimal_places=2)


@router.put("/terms")
def set_terms(body: Terms, user=Depends(owner_only), db=Depends(get_db)):
    db.add(ShareTerms(trader_pct=body.trader_pct, created_by=user.id))  # traders must accept again
    db.commit()
    return {"trader_pct": body.trader_pct}


@router.get("/terms")
def terms_history(_=Depends(owner_only), db=Depends(get_db)):
    """Every version of the terms ever published, newest first."""
    rows = db.scalars(select(ShareTerms).order_by(ShareTerms.id.desc())).all()
    return [{"id": t.id, "trader_pct": t.trader_pct, "owner_pct": 100 - t.trader_pct,
             "created_by": t.created_by, "created_at": t.created_at.isoformat() + "Z"} for t in rows]


@router.get("/admin/verify")
def verify(_=Depends(owner_only), db=Depends(get_db)):
    """Recomputes every distribution from its own stored inputs and reports any row that does not add up."""
    bad = []
    for r in db.scalars(select(ProfitShare).order_by(ProfitShare.id)):
        problems = []
        if abs(r.gross - r.expenses - r.net) > Q:  # rows written before amounts were rounded to 8 places can differ by 1e-10
            problems.append("gross - expenses != net")
        if r.trader_share + r.owner_share != r.eligible:
            problems.append("trader + owner != shareable")
        if r.trader_share != (r.eligible * r.trader_pct / 100).quantize(Q):
            problems.append("trader share does not match the percentage")
        if r.eligible > max(r.net, Decimal(0)) + Q and r.net <= 0:
            problems.append("shared a non-profit")
        if problems:
            bad.append({"id": r.id, "order_id": r.order_id, "problems": problems})
    return {"ok": not bad, "rows_checked": db.scalar(select(func.count(ProfitShare.id))), "problems": bad}
