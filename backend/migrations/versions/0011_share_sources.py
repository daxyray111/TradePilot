"""profit sharing for options and exchange, exchange cost basis

0009 and 0010 build their tables from the current models, so on a fresh database those tables already have the
columns added here. Every step therefore checks first and only changes what is missing (databases that ran the
old 0009/0010 get the real ALTERs).
"""
import sqlalchemy as sa
from alembic import op

revision, down_revision = "0011", "0010"
branch_labels = depends_on = None


def _cols(table):
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def _uniques(table):
    return {u["name"] for u in sa.inspect(op.get_bind()).get_unique_constraints(table)}


def upgrade():
    have = _cols("profit_shares")
    with op.batch_alter_table("profit_shares") as b:
        if "source" not in have:
            b.add_column(sa.Column("source", sa.String(10), nullable=False, server_default="paper"))
        if "ref_id" not in have:
            b.add_column(sa.Column("ref_id", sa.Integer))
        b.alter_column("order_id", existing_type=sa.Integer, nullable=True)
    op.execute("UPDATE profit_shares SET ref_id = order_id WHERE ref_id IS NULL")
    if "uq_share_source_ref" not in _uniques("profit_shares"):
        with op.batch_alter_table("profit_shares") as b:
            b.create_unique_constraint("uq_share_source_ref", ["source", "ref_id"])
    if "avg_cost" not in _cols("exchange_assets"):
        with op.batch_alter_table("exchange_assets") as b:
            b.add_column(sa.Column("avg_cost", sa.Numeric(28, 10), nullable=False, server_default="0"))


def downgrade():
    with op.batch_alter_table("exchange_assets") as b:
        b.drop_column("avg_cost")
    with op.batch_alter_table("profit_shares") as b:
        b.drop_constraint("uq_share_source_ref", type_="unique")
        b.drop_column("ref_id")
        b.drop_column("source")
