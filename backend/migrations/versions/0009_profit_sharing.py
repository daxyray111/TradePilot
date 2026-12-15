"""profit sharing"""
from alembic import op
from app.models import FundMove, ProfitShare, ShareConsent, ShareTerms

revision, down_revision = "0009", "0008"
branch_labels = depends_on = None
TABLES = [m.__table__ for m in (ShareTerms, ShareConsent, ProfitShare, FundMove)]


def upgrade():
    for t in TABLES:
        t.create(op.get_bind())
    op.execute("INSERT INTO share_terms (trader_pct, created_at) VALUES (30, CURRENT_TIMESTAMP)")


def downgrade():
    for t in reversed(TABLES):
        t.drop(op.get_bind())
