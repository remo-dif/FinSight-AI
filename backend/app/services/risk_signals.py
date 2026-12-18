import json
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from heapq import heappop, heappush
from itertools import groupby
from typing import Protocol
from uuid import NAMESPACE_URL, UUID, uuid5

from app.schemas.risk import RiskSignal


class RiskTransaction(Protocol):
    id: UUID
    posted_at: date
    merchant: str
    amount: Decimal
    currency: str


@dataclass(slots=True)
class _Payment:
    """Validated, normalized view shared by every risk rule."""

    id: UUID
    posted_at: date
    merchant: str
    merchant_key: str
    amount: Decimal
    currency: str


@dataclass(frozen=True)
class RiskSignalConfig:
    duplicate_window_days: int = 3
    velocity_minimum_payments: int = 3
    amount_minimum_history: int = 4
    amount_multiplier: Decimal = Decimal(3)
    new_merchant_minimum_prior_payments: int = 5
    max_transaction_references: int = 25

    def __post_init__(self) -> None:
        integers = (
            self.duplicate_window_days,
            self.velocity_minimum_payments,
            self.amount_minimum_history,
            self.new_merchant_minimum_prior_payments,
            self.max_transaction_references,
        )
        if (
            any(type(value) is not int or value < 1 for value in integers)
            or not isinstance(self.amount_multiplier, Decimal)
            or not self.amount_multiplier.is_finite()
            or self.amount_multiplier <= 1
        ):
            raise ValueError("Risk signal thresholds must be positive and multiplier must exceed 1")


def _merchant_key(value: str) -> str:
    return " ".join(value.split()).casefold()


def _merchant_display(value: str) -> str:
    return " ".join(value.split())


def _currency_key(value: str) -> str:
    return value.strip().upper()


def _signal_id(
    signal_type: str,
    observed_at: date,
    context: Iterable[object],
    rows: Iterable[RiskTransaction],
) -> str:
    def canonical(value: object) -> str:
        if isinstance(value, Decimal):
            return format(value.normalize(), "f")
        return str(value)

    identity = json.dumps(
        {
            "context": [canonical(value) for value in context],
            "observed_at": observed_at.isoformat(),
            "rule_version": "1",
            "signal_type": signal_type,
            "transaction_ids": [str(row.id) for row in rows],
        },
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    )
    return f"{signal_type}_v1_{uuid5(NAMESPACE_URL, identity)}"


def _payments(rows: Iterable[RiskTransaction]) -> list[_Payment]:
    unique: dict[UUID, RiskTransaction] = {}
    for row in rows:
        identifier = getattr(row, "id", None)
        posted_at = getattr(row, "posted_at", None)
        merchant = getattr(row, "merchant", None)
        amount = getattr(row, "amount", None)
        currency = getattr(row, "currency", None)
        if not isinstance(identifier, UUID):
            raise TypeError("Transaction identifiers must be UUID values")
        if type(posted_at) is not date:
            raise TypeError("Transaction posting dates must be date values")
        if not isinstance(merchant, str):
            raise TypeError("Transaction merchants must be strings")
        if not merchant.strip():
            raise ValueError("Transaction merchants must be non-empty strings")
        if not isinstance(currency, str):
            raise TypeError("Transaction currencies must be strings")
        if not currency.strip():
            raise ValueError("Transaction currencies must be non-empty strings")
        if not isinstance(amount, Decimal):
            raise TypeError("Transaction amounts must be Decimal values")
        if not amount.is_finite():
            raise ValueError("Transaction amounts must be finite Decimal values")
        existing = unique.get(identifier)
        if existing is not None and (
            existing.posted_at,
            existing.merchant,
            existing.amount,
            existing.currency,
        ) != (row.posted_at, row.merchant, row.amount, row.currency):
            raise ValueError("Conflicting transaction records share the same identifier")
        unique.setdefault(identifier, row)
    merchant_views: dict[str, tuple[str, str]] = {}
    currencies: dict[str, str] = {}

    def payment(row: RiskTransaction) -> _Payment:
        try:
            display, key = merchant_views[row.merchant]
        except KeyError:
            display, key = _merchant_display(row.merchant), _merchant_key(row.merchant)
            merchant_views[row.merchant] = display, key
        try:
            currency = currencies[row.currency]
        except KeyError:
            currency = currencies[row.currency] = _currency_key(row.currency)
        return _Payment(row.id, row.posted_at, display, key, -row.amount, currency)

    payments = (payment(row) for row in unique.values() if row.amount < 0)
    return sorted(payments, key=lambda row: (row.posted_at, str(row.id)))


def _references(
    rows: list[_Payment],
    config: RiskSignalConfig,
    terminal: _Payment | None = None,
) -> list[UUID]:
    limit = config.max_transaction_references
    if len(rows) <= limit:
        return [row.id for row in rows]
    if terminal is None:
        return [row.id for row in rows[:limit]]
    earlier = [row.id for row in rows if row.id != terminal.id]
    return [*earlier[: max(0, limit - 1)], terminal.id]


def _duplicate_signals(rows: list[_Payment], config: RiskSignalConfig) -> list[RiskSignal]:
    grouped: dict[tuple[str, Decimal, str], list[_Payment]] = defaultdict(list)
    for row in rows:
        grouped[(row.merchant_key, row.amount, row.currency)].append(row)

    signals: list[RiskSignal] = []
    for (merchant, amount, currency), candidates in sorted(grouped.items()):
        cluster: list[_Payment] = []
        for row in candidates:
            if (
                cluster
                and (row.posted_at - cluster[-1].posted_at).days > config.duplicate_window_days
            ):
                if len(cluster) > 1:
                    signals.append(_duplicate_signal(cluster, merchant, amount, currency, config))
                cluster = []
            cluster.append(row)
        if len(cluster) > 1:
            signals.append(_duplicate_signal(cluster, merchant, amount, currency, config))
    return signals


def _duplicate_signal(rows, merchant, amount, currency, config) -> RiskSignal:
    references = _references(rows, config, terminal=rows[-1])
    return RiskSignal(
        signal_id=_signal_id(
            "duplicate_payment_candidate",
            rows[-1].posted_at,
            (merchant, amount, currency),
            rows,
        ),
        signal_type="duplicate_payment_candidate",
        observed_at=rows[-1].posted_at,
        explanation=(
            "Payments form a consecutive chain sharing normalized merchant, amount and "
            "currency, with each neighboring date inside the configured window; review "
            "for a possible duplicate, not confirmed fraud."
        ),
        evidence={
            "merchant_normalized": merchant,
            "amount": f"{amount:.2f}",
            "currency": currency,
            "payment_count": len(rows),
            "cluster_span_days": (rows[-1].posted_at - rows[0].posted_at).days,
            "referenced_payment_count": len(references),
            "references_truncated": len(references) < len(rows),
        },
        transaction_ids=references,
        thresholds={"window_days": config.duplicate_window_days},
        risk_level="medium",
    )


def _velocity_signals(rows: list[_Payment], config: RiskSignalConfig) -> list[RiskSignal]:
    grouped: dict[tuple[date, str], list[_Payment]] = defaultdict(list)
    for row in rows:
        grouped[(row.posted_at, row.currency)].append(row)
    signals: list[RiskSignal] = []
    for (day, currency), items in sorted(grouped.items()):
        if len(items) < config.velocity_minimum_payments:
            continue
        references = _references(items, config)
        signals.append(
            RiskSignal(
                signal_id=_signal_id("daily_velocity", day, (currency,), items),
                signal_type="daily_velocity",
                observed_at=day,
                explanation=(
                    "Payment count in one currency reached the configured daily threshold; "
                    "review the concentration, not as confirmed fraud."
                ),
                evidence={
                    "currency": currency,
                    "payment_count": len(items),
                    "referenced_payment_count": len(references),
                    "references_truncated": len(references) < len(items),
                },
                transaction_ids=references,
                thresholds={
                    "minimum_payments": config.velocity_minimum_payments,
                    "window_days": 1,
                },
                risk_level="medium",
            )
        )
    return signals


class _RunningMedian:
    def __init__(self) -> None:
        self.lower: list[Decimal] = []
        self.upper: list[Decimal] = []

    def add(self, value: Decimal) -> None:
        if not self.lower or value <= -self.lower[0]:
            heappush(self.lower, -value)
        else:
            heappush(self.upper, value)
        if len(self.lower) > len(self.upper) + 1:
            heappush(self.upper, -heappop(self.lower))
        elif len(self.upper) > len(self.lower):
            heappush(self.lower, -heappop(self.upper))

    def value(self) -> Decimal:
        if len(self.lower) == len(self.upper):
            return (-self.lower[0] + self.upper[0]) / Decimal(2)
        return -self.lower[0]

    def __len__(self) -> int:
        return len(self.lower) + len(self.upper)


def _amount_deviation_signals(rows: list[_Payment], config: RiskSignalConfig) -> list[RiskSignal]:
    grouped: dict[tuple[str, str], list[_Payment]] = defaultdict(list)
    for row in rows:
        grouped[(row.merchant_key, row.currency)].append(row)

    signals: list[RiskSignal] = []
    for (merchant, currency), items in sorted(grouped.items()):
        history = _RunningMedian()
        history_references: list[_Payment] = []
        for _, same_day in groupby(items, key=lambda item: item.posted_at):
            day_items = list(same_day)
            if len(history) >= config.amount_minimum_history:
                baseline = history.value()
                for row in day_items:
                    observed = row.amount
                    if baseline <= 0 or observed <= baseline * config.amount_multiplier:
                        continue
                    references = _references([*history_references, row], config, terminal=row)
                    signals.append(
                        RiskSignal(
                            signal_id=_signal_id(
                                "amount_deviation",
                                row.posted_at,
                                (merchant, currency),
                                (row,),
                            ),
                            signal_type="amount_deviation",
                            observed_at=row.posted_at,
                            explanation=(
                                "Payment amount exceeds the configured multiple of the prior "
                                "same-merchant, same-currency median; review as an anomaly."
                            ),
                            evidence={
                                "merchant_normalized": merchant,
                                "currency": currency,
                                "baseline_amount": f"{baseline:.2f}",
                                "observed_amount": f"{observed:.2f}",
                                "history_count": len(history),
                                "referenced_history_count": len(references) - 1,
                                "references_truncated": (len(references) - 1 < len(history)),
                            },
                            transaction_ids=references,
                            thresholds={
                                "minimum_history": config.amount_minimum_history,
                                "multiplier": str(config.amount_multiplier),
                            },
                            risk_level="high",
                        )
                    )
            for row in day_items:
                history.add(row.amount)
                if len(history_references) < max(0, config.max_transaction_references - 1):
                    history_references.append(row)
    return signals


def _new_merchant_signals(rows: list[_Payment], config: RiskSignalConfig) -> list[RiskSignal]:
    by_currency: dict[str, list[_Payment]] = defaultdict(list)
    for row in rows:
        by_currency[row.currency].append(row)

    signals: list[RiskSignal] = []
    for currency, items in sorted(by_currency.items()):
        seen: set[str] = set()
        prior_count = 0
        for _, same_day in groupby(items, key=lambda item: item.posted_at):
            day_items = list(same_day)
            first_today: dict[str, _Payment] = {}
            for row in day_items:
                merchant = row.merchant_key
                if merchant not in seen:
                    first_today.setdefault(merchant, row)
            if prior_count >= config.new_merchant_minimum_prior_payments:
                for merchant, row in sorted(first_today.items()):
                    signals.append(
                        RiskSignal(
                            signal_id=_signal_id(
                                "new_merchant",
                                row.posted_at,
                                (merchant, currency),
                                (row,),
                            ),
                            signal_type="new_merchant",
                            observed_at=row.posted_at,
                            explanation=(
                                "This is the first observed payment to the normalized merchant "
                                "after sufficient prior currency history; new does not imply "
                                "fraudulent."
                            ),
                            evidence={
                                "merchant": row.merchant,
                                "merchant_normalized": merchant,
                                "currency": currency,
                                "prior_payment_count": prior_count,
                            },
                            transaction_ids=[row.id],
                            thresholds={
                                "minimum_prior_payments": (
                                    config.new_merchant_minimum_prior_payments
                                )
                            },
                            risk_level="low",
                        )
                    )
            seen.update(first_today)
            prior_count += len(day_items)
    return signals


def evaluate_risk_signals(
    rows: Iterable[RiskTransaction], config: RiskSignalConfig | None = None
) -> list[RiskSignal]:
    policy = config or RiskSignalConfig()
    selected = _payments(rows)
    signals = [
        *_duplicate_signals(selected, policy),
        *_velocity_signals(selected, policy),
        *_amount_deviation_signals(selected, policy),
        *_new_merchant_signals(selected, policy),
    ]
    return sorted(
        signals,
        key=lambda signal: (
            signal.observed_at,
            signal.signal_type,
            tuple(str(item) for item in signal.transaction_ids),
        ),
    )
