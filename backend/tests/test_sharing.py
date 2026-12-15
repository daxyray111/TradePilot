from conftest import make_user
from decimal import Decimal as D
from app import sharing
from app.db import Base, SessionLocal, engine
from app.models import Order, PaperAccount, ProfitShare, ShareConsent, ShareTerms


def _orders(db):
    """Real order rows for ids 1-4 (PostgreSQL checks the foreign key); the tests settle look-alike objects with these ids."""
    for i in range(1, 5):
        db.add(Order(id=i, user_id=1, key=f"order-000{i}", symbol="BTCUSDT", side="sell", type="market", quantity=D(1)))
    db.flush()


def test_split_needs_consent_and_recovers_losses():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        make_user(db)
        _orders(db)
        db.add(ShareTerms(id=1, trader_pct=D(30)))
        acc = PaperAccount(user_id=1, cash=D(1000), net_deposits=D(1000))
        sale = lambda i, pnl: Order(id=i, user_id=1, fill_price=D(100), quantity=D(1), fee=D("0.1"), realized_pnl=D(pnl))
        sharing.settle(db, acc, sale(1, 10), D("0.001"))
        assert acc.cash == 1000  # not authorized
        db.add(ShareConsent(user_id=1, terms_id=1))
        for i, pnl in ((2, -10), (3, 6), (4, 14)):
            sharing.settle(db, acc, sale(i, pnl), D("0.001"))
        rows = db.query(ProfitShare).order_by(ProfitShare.order_id).all()
        assert [r.eligible for r in rows] == [0, 0, 10]
        assert (rows[-1].trader_share, rows[-1].owner_share, acc.cash) == (3, 7, 993)


def _setup(db, pct=30):
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    make_user(db)
    _orders(db)
    db.add(ShareTerms(id=1, trader_pct=D(pct)))
    db.flush()
    db.add(ShareConsent(user_id=1, terms_id=1))
    return PaperAccount(user_id=1, cash=D(1000), net_deposits=D(1000))


def _sale(i, pnl):
    return Order(id=i, user_id=1, fill_price=D(100), quantity=D(1), fee=D("0.1"), realized_pnl=D(pnl))


def test_default_30_70_split_and_record_columns():
    with SessionLocal() as db:
        acc = _setup(db)
        sharing.settle(db, acc, _sale(1, 100), D("0.001"))
        r = db.query(ProfitShare).one()
        assert (r.net, r.eligible, r.trader_share, r.owner_share) == (100, 100, 30, 70)
        assert r.gross == r.net + r.expenses and r.expenses > 0
        assert acc.cash == 930  # only the owner's 70 leaves the trader's balance


def test_same_order_cannot_be_shared_twice():
    import pytest
    from sqlalchemy.exc import IntegrityError
    with SessionLocal() as db:
        acc = _setup(db)
        sharing.settle(db, acc, _sale(1, 50), D("0.001"))
        with pytest.raises(IntegrityError):
            sharing.settle(db, acc, _sale(1, 50), D("0.001"))


def test_losses_are_never_shared():
    with SessionLocal() as db:
        acc = _setup(db)
        sharing.settle(db, acc, _sale(1, -40), D("0.001"))
        r = db.query(ProfitShare).one()
        assert (r.eligible, r.owner_share, acc.cash) == (0, 0, 1000)


def test_records_are_append_only():
    import pytest
    with SessionLocal() as db:
        acc = _setup(db)
        sharing.settle(db, acc, _sale(1, 10), D("0.001"))
        db.commit()
        row = db.query(ProfitShare).one()
        row.owner_share = D(0)
        with pytest.raises(RuntimeError):
            db.commit()
        db.rollback()
        db.delete(db.query(ProfitShare).one())
        with pytest.raises(RuntimeError):
            db.commit()


def test_gross_expenses_net_always_reconcile_exactly():
    """Unrounded inputs (e.g. cost basis times a long fraction) must still satisfy gross - expenses == net in the table."""
    with SessionLocal() as db:
        acc = _setup(db)
        db.flush()
        sharing.record(db, 1, "exchange", 77, D("-0.31058820149999"), D("0.017182022549999"))
        db.commit()
        r = db.query(ProfitShare).filter_by(ref_id=77).one()
        assert r.gross - r.expenses == r.net
