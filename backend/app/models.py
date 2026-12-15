from datetime import datetime, timezone
from decimal import Decimal
from sqlalchemy import BigInteger, Column, DateTime, ForeignKey, Integer, JSON, Numeric, String, Table, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship
from .db import Base


def now():
    return datetime.now(timezone.utc).replace(tzinfo=None)  # stored as UTC


user_roles = Table(
    "user_roles", Base.metadata,
    Column("user_id", ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    Column("role_id", ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True))


class Role(Base):
    __tablename__ = "roles"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(32), unique=True)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    full_name: Mapped[str] = mapped_column(String(120))
    trading_mode: Mapped[str] = mapped_column(String(8), default="paper")
    is_active: Mapped[bool] = mapped_column(default=True)
    verified: Mapped[bool] = mapped_column(default=False)
    totp_secret: Mapped[str | None] = mapped_column(String(255))  # encrypted
    totp_enabled: Mapped[bool] = mapped_column(default=False)
    totp_last_step: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    roles: Mapped[list[Role]] = relationship(secondary=user_roles, lazy="selectin")


class Session(Base):
    __tablename__ = "sessions"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    revoked: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    action: Mapped[str] = mapped_column(String(64))
    ip: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Instrument(Base):
    __tablename__ = "instruments"
    id: Mapped[int] = mapped_column(primary_key=True)
    symbol: Mapped[str] = mapped_column(String(20), unique=True)
    name: Mapped[str] = mapped_column(String(60))
    market: Mapped[str] = mapped_column(String(16))


class Candle(Base):
    __tablename__ = "historical_candles"
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instruments.id", ondelete="CASCADE"), primary_key=True)
    timeframe: Mapped[str] = mapped_column(String(3), primary_key=True)
    time: Mapped[int] = mapped_column(BigInteger, primary_key=True)  # candle open, UTC epoch seconds
    open: Mapped[Decimal] = mapped_column(Numeric(28, 10))
    high: Mapped[Decimal] = mapped_column(Numeric(28, 10))
    low: Mapped[Decimal] = mapped_column(Numeric(28, 10))
    close: Mapped[Decimal] = mapped_column(Numeric(28, 10))
    volume: Mapped[Decimal] = mapped_column(Numeric(28, 10))


Money = Numeric(28, 10)


class PaperAccount(Base):
    __tablename__ = "trading_accounts"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    cash: Mapped[Decimal] = mapped_column(Money)
    net_deposits: Mapped[Decimal] = mapped_column(Money)


class Position(Base):
    __tablename__ = "positions"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    symbol: Mapped[str] = mapped_column(String(20), primary_key=True)
    quantity: Mapped[Decimal] = mapped_column(Money)
    avg_cost: Mapped[Decimal] = mapped_column(Money)  # includes buy fees


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (UniqueConstraint("user_id", "key"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(64))
    symbol: Mapped[str] = mapped_column(String(20))
    side: Mapped[str] = mapped_column(String(4))
    type: Mapped[str] = mapped_column(String(6))
    quantity: Mapped[Decimal] = mapped_column(Money)
    price: Mapped[Decimal | None] = mapped_column(Money)  # limit or stop trigger
    status: Mapped[str] = mapped_column(String(9), default="pending", index=True)
    fill_price: Mapped[Decimal | None] = mapped_column(Money)
    fee: Mapped[Decimal | None] = mapped_column(Money)
    realized_pnl: Mapped[Decimal | None] = mapped_column(Money)
    reason: Mapped[str | None] = mapped_column(String(120))
    stop_loss: Mapped[Decimal | None] = mapped_column(Money)
    take_profit: Mapped[Decimal | None] = mapped_column(Money)
    parent_id: Mapped[int | None] = mapped_column(Integer, index=True)  # the buy this order protects
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    filled_at: Mapped[datetime | None] = mapped_column(DateTime)


class RiskProfile(Base):
    __tablename__ = "risk_profiles"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    risk_per_trade_pct: Mapped[Decimal] = mapped_column(Money, default=Decimal("0.5"))
    max_daily_loss_pct: Mapped[Decimal] = mapped_column(Money, default=Decimal("2"))
    max_drawdown_pct: Mapped[Decimal] = mapped_column(Money, default=Decimal("5"))
    min_reward_risk: Mapped[Decimal] = mapped_column(Money, default=Decimal("2"))
    max_position_pct: Mapped[Decimal] = mapped_column(Money, default=Decimal("20"))
    max_exposure_pct: Mapped[Decimal] = mapped_column(Money, default=Decimal("80"))
    max_positions: Mapped[int] = mapped_column(Integer, default=5)
    kill_switch: Mapped[bool] = mapped_column(default=False)
    peak_equity: Mapped[Decimal] = mapped_column(Money)
    day: Mapped[str] = mapped_column(String(10))
    day_start_equity: Mapped[Decimal] = mapped_column(Money)


class RiskEvent(Base):
    __tablename__ = "risk_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    message: Mapped[str] = mapped_column(String(160))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class AiSignal(Base):
    __tablename__ = "ai_signals"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    symbol: Mapped[str] = mapped_column(String(20))
    timeframe: Mapped[str] = mapped_column(String(3))
    data: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Strategy(Base):
    __tablename__ = "strategies"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(60))
    symbol: Mapped[str] = mapped_column(String(20))
    timeframe: Mapped[str] = mapped_column(String(3))
    kind: Mapped[str] = mapped_column(String(20))
    mode: Mapped[str] = mapped_column(String(8))  # approval | auto
    active: Mapped[bool] = mapped_column(default=False)
    last_candle: Mapped[int] = mapped_column(BigInteger, default=0)


class Proposal(Base):
    __tablename__ = "strategy_runs"
    __table_args__ = (UniqueConstraint("strategy_id", "candle_time"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    strategy_id: Mapped[int] = mapped_column(ForeignKey("strategies.id", ondelete="CASCADE"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    candle_time: Mapped[int] = mapped_column(BigInteger)
    side: Mapped[str] = mapped_column(String(4))
    atr: Mapped[Decimal] = mapped_column(Money)
    status: Mapped[str] = mapped_column(String(9), default="pending")
    reason: Mapped[str | None] = mapped_column(String(160))
    order_id: Mapped[int | None] = mapped_column(Integer)
    expires_at: Mapped[datetime] = mapped_column(DateTime)


class BrokerAccount(Base):
    __tablename__ = "broker_accounts"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    broker: Mapped[str] = mapped_column(String(30))
    label: Mapped[str] = mapped_column(String(40))
    api_key: Mapped[str] = mapped_column(String(500))  # encrypted
    api_secret: Mapped[str] = mapped_column(String(500))  # encrypted
    active: Mapped[bool] = mapped_column(default=True)


class BrokerOrder(Base):
    __tablename__ = "broker_orders"
    __table_args__ = (UniqueConstraint("account_id", "client_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("broker_accounts.id", ondelete="CASCADE"))
    client_id: Mapped[str] = mapped_column(String(36))
    symbol: Mapped[str] = mapped_column(String(20))
    side: Mapped[str] = mapped_column(String(4))
    type: Mapped[str] = mapped_column(String(6))
    quantity: Mapped[Decimal] = mapped_column(Money)
    price: Mapped[Decimal | None] = mapped_column(Money)
    status: Mapped[str] = mapped_column(String(20))
    executed_qty: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    reason: Mapped[str | None] = mapped_column(String(160))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Notification(Base):
    __tablename__ = "notifications"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    message: Mapped[str] = mapped_column(String(200))
    read: Mapped[bool] = mapped_column(default=False)
    email_due: Mapped[bool] = mapped_column(default=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class ShareTerms(Base):
    __tablename__ = "share_terms"
    id: Mapped[int] = mapped_column(primary_key=True)
    trader_pct: Mapped[Decimal] = mapped_column(Money)
    created_by: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class ShareConsent(Base):
    __tablename__ = "share_consents"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    terms_id: Mapped[int] = mapped_column(ForeignKey("share_terms.id"))
    accepted_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime)


class ProfitShare(Base):
    __tablename__ = "profit_shares"
    __table_args__ = (UniqueConstraint("source", "ref_id", name="uq_share_source_ref"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    order_id: Mapped[int | None] = mapped_column(ForeignKey("orders.id"), unique=True)  # paper sales only
    source: Mapped[str] = mapped_column(String(10), default="paper")  # paper | options | exchange
    ref_id: Mapped[int | None] = mapped_column(Integer)  # the order, contract or trade that was shared
    terms_id: Mapped[int] = mapped_column(ForeignKey("share_terms.id"))
    gross: Mapped[Decimal] = mapped_column(Money)
    expenses: Mapped[Decimal] = mapped_column(Money)
    net: Mapped[Decimal] = mapped_column(Money)
    eligible: Mapped[Decimal] = mapped_column(Money)
    trader_pct: Mapped[Decimal] = mapped_column(Money)
    trader_share: Mapped[Decimal] = mapped_column(Money)
    owner_share: Mapped[Decimal] = mapped_column(Money)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class FundMove(Base):
    __tablename__ = "fund_moves"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    amount: Mapped[Decimal] = mapped_column(Money)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Wallet(Base):
    """A broker wallet. Demo wallets hold virtual money; the real wallet stays at 0 until live trading is licensed."""
    __tablename__ = "wallets"
    __table_args__ = (UniqueConstraint("user_id", "kind"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16))  # demo_options | demo_exchange | real
    balance: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))  # USD, or USDT for demo_exchange


class ExchangeAsset(Base):
    """Demo exchange holdings other than USDT (which is the demo_exchange wallet balance)."""
    __tablename__ = "exchange_assets"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    asset: Mapped[str] = mapped_column(String(12), primary_key=True)
    amount: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    avg_cost: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))  # USDT per unit, carried across crypto-to-crypto trades


class ExchangeTrade(Base):
    __tablename__ = "exchange_trades"
    __table_args__ = (UniqueConstraint("user_id", "key"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(36))
    pair: Mapped[str] = mapped_column(String(20))
    side: Mapped[str] = mapped_column(String(4))
    base_amount: Mapped[Decimal] = mapped_column(Money)
    quote_amount: Mapped[Decimal] = mapped_column(Money)
    price: Mapped[Decimal] = mapped_column(Money)
    fee: Mapped[Decimal] = mapped_column(Money)  # charged in the asset received
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class OptionContract(Base):
    __tablename__ = "option_contracts"
    __table_args__ = (UniqueConstraint("user_id", "key"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    wallet_id: Mapped[int] = mapped_column(ForeignKey("wallets.id", ondelete="CASCADE"))
    key: Mapped[str] = mapped_column(String(36))
    symbol: Mapped[str] = mapped_column(String(12))
    side: Mapped[str] = mapped_column(String(4))  # rise | fall
    stake: Mapped[Decimal] = mapped_column(Money)
    payout: Mapped[Decimal] = mapped_column(Money)
    entry_price: Mapped[Decimal] = mapped_column(Money)
    exit_price: Mapped[Decimal | None] = mapped_column(Money)
    opened_at: Mapped[int] = mapped_column(BigInteger)  # epoch seconds
    expires_at: Mapped[int] = mapped_column(BigInteger, index=True)
    status: Mapped[str] = mapped_column(String(6), default="open", index=True)  # open | won | lost | draw
    profit: Mapped[Decimal | None] = mapped_column(Money)
