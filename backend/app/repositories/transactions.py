from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import Select, case, func, select
from sqlalchemy.orm import Session

from app.models.case import InvestigationCase
from app.models.finance import Transaction
from app.schemas.finance import TransactionCreate
from app.services.financial_context import reporting_currency

MAX_ANALYSIS_ROWS = 10_000


class TransactionRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def currency_scope(
        self, user_id: UUID, currency: str | None = None, months: tuple[str, ...] = ()
    ) -> str:
        query = select(Transaction.currency).where(Transaction.user_id == user_id)
        if months:
            from sqlalchemy import or_

            ranges = [self._month_range(month) for month in months]
            query = query.where(
                or_(
                    *[
                        (Transaction.posted_at >= start) & (Transaction.posted_at < end)
                        for start, end in ranges
                    ]
                )
            )
        currencies = {code.upper() for code in self.db.scalars(query.distinct())}
        if currency is not None:
            if len(currency) != 3 or not currency.isascii() or not currency.isalpha():
                raise ValueError("Invalid currency code")
            return reporting_currency(currency)
        if len(currencies) > 1:
            raise ValueError("Select a currency; mixed currencies cannot be combined")
        return reporting_currency(next(iter(currencies), "USD"))

    def rows_for_analysis(
        self, user_id: UUID, month: str | None = None, currency: str | None = None
    ) -> tuple[str, list[Transaction]]:
        selected = self.currency_scope(user_id, currency, (month,) if month else ())
        query = select(Transaction).where(
            Transaction.user_id == user_id, func.upper(Transaction.currency) == selected
        )
        if month:
            start, end = self._month_range(month)
            query = query.where(Transaction.posted_at >= start, Transaction.posted_at < end)
        rows = list(
            self.db.scalars(
                query.order_by(Transaction.posted_at, Transaction.id).limit(MAX_ANALYSIS_ROWS + 1)
            )
        )
        if len(rows) > MAX_ANALYSIS_ROWS:
            raise ValueError(
                f"Analysis supports up to {MAX_ANALYSIS_ROWS:,} transactions. "
                "Use a narrower reporting period for analyses that support it."
            )
        return selected, rows

    def create_many(self, user_id: UUID, items: list[TransactionCreate]) -> list[Transaction]:
        rows = [Transaction(user_id=user_id, **item.model_dump()) for item in items]
        self.db.add_all(rows)
        self.db.flush()
        self.db.add_all([InvestigationCase(transaction_id=row.id) for row in rows])
        self.db.flush()
        for row in rows:
            self.db.refresh(row)
        return rows

    def list_for_user(
        self,
        user_id: UUID,
        start_date: date | None = None,
        end_date: date | None = None,
        limit: int = 200,
        offset: int = 0,
    ) -> list[Transaction]:
        query: Select[tuple[Transaction]] = select(Transaction).where(
            Transaction.user_id == user_id
        )
        if start_date:
            query = query.where(Transaction.posted_at >= start_date)
        if end_date:
            query = query.where(Transaction.posted_at <= end_date)
        query = (
            query.order_by(Transaction.posted_at.desc(), Transaction.id.desc())
            .offset(offset)
            .limit(limit)
        )
        return list(self.db.scalars(query))

    def list_for_risk_analysis(
        self,
        user_id: UUID,
        start_date: date,
        end_date: date,
        limit: int,
    ) -> list[Transaction]:
        """Return a bounded, user-scoped risk window plus one overflow sentinel."""
        query = (
            select(Transaction)
            .where(
                Transaction.user_id == user_id,
                Transaction.posted_at >= start_date,
                Transaction.posted_at <= end_date,
            )
            .order_by(Transaction.posted_at, Transaction.id)
            .limit(limit + 1)
        )
        return list(self.db.scalars(query))

    def monthly_summary(
        self, user_id: UUID, month: str, currency: str | None = None
    ) -> dict[str, Decimal]:
        currency = self.currency_scope(user_id, currency, (month,))
        start_date, end_date = self._month_range(month)
        income_expr = case((Transaction.amount > 0, Transaction.amount), else_=0)
        spending_expr = case((Transaction.amount < 0, -Transaction.amount), else_=0)
        income, spending = self.db.execute(
            select(
                func.coalesce(func.sum(income_expr), 0), func.coalesce(func.sum(spending_expr), 0)
            )
            .where(Transaction.user_id == user_id)
            .where(func.upper(Transaction.currency) == currency)
            .where(Transaction.posted_at >= start_date, Transaction.posted_at < end_date)
        ).one()
        return {"income": income, "spending": spending, "net_cash_flow": income - spending}

    def spending_by_category(
        self, user_id: UUID, month: str | None = None, currency: str | None = None
    ) -> dict[str, Decimal]:
        currency = self.currency_scope(user_id, currency, (month,) if month else ())
        query = select(Transaction.category, func.sum(Transaction.amount)).where(
            Transaction.user_id == user_id,
            Transaction.amount < 0,
            func.upper(Transaction.currency) == currency,
        )
        if month:
            start_date, end_date = self._month_range(month)
            query = query.where(
                Transaction.posted_at >= start_date, Transaction.posted_at < end_date
            )
        query = query.group_by(Transaction.category)
        return {category: abs(total or Decimal(0)) for category, total in self.db.execute(query)}

    def budget_evidence(self, user_id: UUID, currency: str):
        is_expense = Transaction.amount < 0
        # Fetch totals and provenance from the same statement without loading ORM rows.
        category_total = func.sum(case((is_expense, -Transaction.amount), else_=0)).over(
            partition_by=Transaction.category
        )
        return self.db.execute(
            select(Transaction.id, Transaction.category, is_expense, category_total).where(
                Transaction.user_id == user_id,
                func.upper(Transaction.currency) == currency,
            )
        ).yield_per(1000)

    def top_merchants(
        self, user_id: UUID, limit: int = 10, currency: str | None = None
    ) -> dict[str, Decimal]:
        currency = self.currency_scope(user_id, currency)
        rows = self.db.execute(
            select(Transaction.merchant, func.sum(-Transaction.amount).label("total"))
            .where(Transaction.user_id == user_id, Transaction.amount < 0)
            .where(func.upper(Transaction.currency) == currency)
            .group_by(Transaction.merchant)
            .order_by(func.sum(-Transaction.amount).desc())
            .limit(limit)
        )
        return {merchant: total or Decimal(0) for merchant, total in rows}

    @staticmethod
    def _month_range(month: str) -> tuple[date, date]:
        start = date.fromisoformat(f"{month}-01")
        if start.month == 12:
            end = date(start.year + 1, 1, 1)
        else:
            end = date(start.year, start.month + 1, 1)
        return start, end
