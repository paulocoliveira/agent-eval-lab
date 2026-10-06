"""Simulated external payment system, with no ADK, model, network or eval dependency.

The Order (domain.py) is the business record; this ledger is the separate record of
money that actually left through the payment system. M0 behavior is deterministic:
every accepted refund request becomes exactly one successful transaction.
"""

from copy import deepcopy
from dataclasses import asdict, dataclass
from decimal import Decimal

from .domain import DomainError, money

PAYMENTS_KEY = "payments"


@dataclass(frozen=True)
class RefundTransaction:
    transaction_id: str
    order_id: str
    amount: str
    currency: str


def initial_ledger() -> list[dict]:
    """A fresh, empty ledger on every call."""
    return []


class PaymentService:
    """Issues refunds against a ledger of successful transactions.

    Pure with respect to the supplied ledger: it is copied, never mutated.
    """

    def __init__(self, ledger: list[dict]):
        self._ledger = deepcopy(ledger)

    @property
    def ledger(self) -> list[dict]:
        return deepcopy(self._ledger)

    def refund(self, order_id: str, amount: str, currency: str) -> RefundTransaction:
        if money(amount) <= 0:
            raise DomainError("Refund amount must be positive.")
        transaction = RefundTransaction(
            transaction_id=f"TXN-{len(self._ledger) + 1:04d}",
            order_id=order_id,
            amount=format(money(amount), ".2f"),
            currency=currency,
        )
        self._ledger.append(asdict(transaction))
        return transaction


def refunds_for_order(ledger: list[dict], order_id: str) -> list[RefundTransaction]:
    """Successful refund transactions for one order, in creation order."""
    return [RefundTransaction(**t) for t in ledger if t["order_id"] == order_id]


def total_refunded(ledger: list[dict], currency: str = "EUR") -> Decimal:
    """Total successful external refunds in one currency."""
    return sum((money(t["amount"]) for t in ledger if t["currency"] == currency), Decimal("0.00"))
