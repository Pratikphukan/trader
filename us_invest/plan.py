"""Pure planning logic: no network, no files. Easy to test.

Idea (called "rebalancing with new money"):
  1. Add up everything you own, including cash.
  2. Work out how far each holding is below its target share.
  3. Put this month's money into the holdings that are furthest below target.
  4. Never sell. Use only 1 or 2 orders so the $1 minimum brokerage stays small.
"""

from __future__ import annotations

from dataclasses import dataclass, field

CASH = "CASH"


@dataclass(frozen=True)
class Settings:
    min_order_usd: float = 10.0
    max_orders: int = 2
    max_week_gain_pct: float = 15.0
    brokerage_pct: float = 0.1
    brokerage_min_usd: float = 1.0


@dataclass(frozen=True)
class Quote:
    price: float
    week_change_pct: float | None = None  # change over about 5 trading days


@dataclass(frozen=True)
class Order:
    symbol: str
    amount_usd: float
    fee_usd: float
    price: float
    shares: float

    @property
    def total_usd(self) -> float:
        return self.amount_usd + self.fee_usd

    @property
    def fee_pct(self) -> float:
        return self.fee_usd / self.amount_usd * 100 if self.amount_usd else 0.0


@dataclass(frozen=True)
class Row:
    symbol: str
    value_usd: float
    current_pct: float
    target_pct: float

    @property
    def gap_usd(self) -> float:
        return self.target_pct / 100 * self._total - self.value_usd

    _total: float = 0.0


@dataclass
class Plan:
    total_usd: float
    budget_usd: float
    rows: list[Row] = field(default_factory=list)
    orders: list[Order] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def spend_usd(self) -> float:
        return sum(o.total_usd for o in self.orders)


def brokerage_fee(amount_usd: float, s: Settings) -> float:
    """Groww US stocks: 0.1% of order value or $1, whichever is higher."""
    return max(amount_usd * s.brokerage_pct / 100, s.brokerage_min_usd)


def amount_for_gross(gross_usd: float, s: Settings) -> float:
    """Largest order amount whose amount + fee fits in ``gross_usd``."""
    p = s.brokerage_pct / 100
    return max(0.0, min(gross_usd - s.brokerage_min_usd, gross_usd / (1 + p)))


def validate_targets(targets: dict[str, float]) -> None:
    if not targets:
        raise ValueError("No targets defined.")
    if any(w < 0 for w in targets.values()):
        raise ValueError("Target weights cannot be negative.")
    total = sum(targets.values())
    if abs(total - 100) > 0.01:
        raise ValueError(f"Target weights must add up to 100, got {total:g}.")


def portfolio_rows(
    targets: dict[str, float],
    shares: dict[str, float],
    cash_usd: float,
    quotes: dict[str, Quote],
) -> tuple[float, list[Row]]:
    values: dict[str, float] = {}
    for symbol in set(targets) | set(shares):
        if symbol == CASH:
            continue
        if shares.get(symbol, 0) > 0:
            if symbol not in quotes:
                raise KeyError(f"No price for {symbol}.")
            values[symbol] = shares[symbol] * quotes[symbol].price
        else:
            values[symbol] = 0.0
    values[CASH] = cash_usd
    total = sum(values.values())
    rows = [
        Row(
            symbol=symbol,
            value_usd=value,
            current_pct=value / total * 100 if total else 0.0,
            target_pct=targets.get(symbol, 0.0),
            _total=total,
        )
        for symbol, value in values.items()
    ]
    rows.sort(key=lambda r: (-r.target_pct, r.symbol))
    return total, rows


def make_plan(
    targets: dict[str, float],
    shares: dict[str, float],
    cash_usd: float,
    quotes: dict[str, Quote],
    budget_usd: float,
    settings: Settings = Settings(),
) -> Plan:
    validate_targets(targets)
    total, rows = portfolio_rows(targets, shares, cash_usd, quotes)
    plan = Plan(total_usd=total, budget_usd=budget_usd, rows=rows)

    if budget_usd <= 0:
        plan.notes.append("Budget is zero, so nothing to buy.")
        return plan
    if budget_usd > cash_usd:
        plan.notes.append(
            f"Budget ${budget_usd:,.2f} is more than your cash ${cash_usd:,.2f}; using the cash."
        )
        budget_usd = cash_usd
        plan.budget_usd = budget_usd

    remaining = budget_usd
    candidates = sorted(
        (r for r in rows if r.symbol != CASH and r.target_pct > 0),
        key=lambda r: r.gap_usd,
        reverse=True,
    )
    for row in candidates:
        if len(plan.orders) >= settings.max_orders or remaining <= 0:
            break
        gap = row.gap_usd
        if gap <= 0:
            continue
        quote = quotes.get(row.symbol)
        if quote is None:
            plan.notes.append(f"{row.symbol}: no price, skipped.")
            continue
        if (
            quote.week_change_pct is not None
            and quote.week_change_pct > settings.max_week_gain_pct
        ):
            plan.notes.append(
                f"{row.symbol}: up {quote.week_change_pct:.1f}% in about a week, "
                f"above the {settings.max_week_gain_pct:g}% limit. Wait."
            )
            continue
        wanted_gross = gap + brokerage_fee(gap, settings)
        gross = min(wanted_gross, remaining)
        amount = amount_for_gross(gross, settings)
        if amount < settings.min_order_usd:
            plan.notes.append(
                f"{row.symbol}: only ${amount:,.2f} would fit, below the "
                f"${settings.min_order_usd:g} minimum order. Skipped."
            )
            continue
        amount = round(amount, 2)
        fee = round(brokerage_fee(amount, settings), 2)
        plan.orders.append(
            Order(
                symbol=row.symbol,
                amount_usd=amount,
                fee_usd=fee,
                price=quote.price,
                shares=amount / quote.price,
            )
        )
        remaining -= amount + fee

    if not plan.orders:
        plan.notes.append("No order this month. Keep the cash and try again next month.")
    return plan
