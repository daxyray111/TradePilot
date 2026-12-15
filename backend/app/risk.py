"""Independent risk checks. They limit buys; sells that reduce risk are always allowed."""
from decimal import Decimal, ROUND_DOWN
from sqlalchemy.exc import IntegrityError
from .models import RiskProfile, now

COSTS = Decimal("0.003")  # fees on both sides, spread and slippage, as a share of entry price


def equity(acc, positions, prices) -> Decimal:
    return acc.cash + sum((p.quantity * prices[p.symbol] for p in positions), Decimal(0))


def loss_pct(base: Decimal, value: Decimal) -> Decimal:
    return max(Decimal(0), (base - value) / base * 100).quantize(Decimal("0.01")) if base > 0 else Decimal(0)


def profile_for(db, user_id, value) -> RiskProfile:
    today = now().date().isoformat()  # trading day is UTC
    prof = db.get(RiskProfile, user_id)
    if not prof:
        try:  # concurrent first requests: keep the row that won
            with db.begin_nested():
                prof = RiskProfile(user_id=user_id, peak_equity=value, day=today, day_start_equity=value)
                db.add(prof)
                db.flush()
        except IntegrityError:
            prof = db.get(RiskProfile, user_id, populate_existing=True)
    if prof.day != today:
        prof.day, prof.day_start_equity = today, value
    prof.peak_equity = max(prof.peak_equity, value)
    return prof


def max_quantity(acc, prof, positions, prices, symbol, entry, stop) -> Decimal:
    value = equity(acc, positions, prices)
    invested = value - acc.cash
    own = sum((p.quantity * prices[symbol] for p in positions if p.symbol == symbol), Decimal(0))
    room = min(value * prof.max_position_pct / 100 - own, value * prof.max_exposure_pct / 100 - invested,
               acc.cash / Decimal("1.001"))
    qty = min(value * prof.risk_per_trade_pct / 100 / (entry - stop + entry * COSTS), room / entry)
    return max(qty, Decimal(0)).quantize(Decimal("0.000001"), ROUND_DOWN)


def check(db, acc, order, price, positions, prices) -> str | None:
    """Why this buy must be rejected, or None if it is within limits."""
    if any(p.symbol not in prices for p in positions):
        return "Risk cannot be checked without live prices"
    value = equity(acc, positions, prices)
    prof = profile_for(db, order.user_id, value)
    if prof.kill_switch:
        return "Kill switch is on"
    if loss_pct(prof.day_start_equity, value) >= prof.max_daily_loss_pct:
        return "Daily loss limit reached"
    if loss_pct(prof.peak_equity, value) >= prof.max_drawdown_pct:
        return "Maximum drawdown reached"
    if len(positions) >= prof.max_positions and order.symbol not in {p.symbol for p in positions}:
        return "Maximum open positions reached"
    stop, target = order.stop_loss, order.take_profit
    if not stop or stop >= price:
        return "A stop-loss below the entry price is required"
    if target and target <= price:
        return "Take-profit must be above the entry price"
    if prof.min_reward_risk and (not target or (target - price) / (price - stop) < prof.min_reward_risk):
        return f"Reward to risk is below {prof.min_reward_risk.normalize():f} to 1"
    if order.quantity > max_quantity(acc, prof, positions, prices, order.symbol, price, stop):
        return "Order is larger than your risk, position, exposure or cash limit allows"
    return None
