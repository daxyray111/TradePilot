"""broker wallets, options and demo exchange"""
from alembic import op
from app.models import ExchangeAsset, ExchangeTrade, OptionContract, Wallet

revision, down_revision = "0010", "0009"
branch_labels = depends_on = None
TABLES = [m.__table__ for m in (Wallet, ExchangeAsset, ExchangeTrade, OptionContract)]


def upgrade():
    for t in TABLES:
        t.create(op.get_bind())


def downgrade():
    for t in reversed(TABLES):
        t.drop(op.get_bind())
