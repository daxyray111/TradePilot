"""market data"""
from alembic import op
import sqlalchemy as sa

revision, down_revision = "0002", "fd058434897c"
branch_labels = depends_on = None


def upgrade():
    instruments = op.create_table(
        "instruments", sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("symbol", sa.String(20), nullable=False, unique=True),
        sa.Column("name", sa.String(60), nullable=False), sa.Column("market", sa.String(16), nullable=False))
    op.create_table(
        "historical_candles",
        sa.Column("instrument_id", sa.Integer, sa.ForeignKey("instruments.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("timeframe", sa.String(3), primary_key=True),
        sa.Column("time", sa.BigInteger, primary_key=True, autoincrement=False),
        *[sa.Column(n, sa.Numeric(28, 10), nullable=False) for n in ("open", "high", "low", "close", "volume")])
    op.bulk_insert(instruments, [{"symbol": s + "USDT", "name": n, "market": "crypto"} for s, n in
                   [("BTC", "Bitcoin"), ("ETH", "Ethereum"), ("BNB", "BNB"), ("SOL", "Solana"), ("XRP", "XRP")]])


def downgrade():
    op.drop_table("historical_candles")
    op.drop_table("instruments")
