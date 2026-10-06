"""Deterministic domain, with no ADK, model, network or evaluation dependency."""

from copy import deepcopy
from decimal import Decimal, InvalidOperation

ORDERS_KEY = "orders"


class DomainError(ValueError):
    """Invalid input or an operation not allowed by the domain."""


class InvariantViolation(DomainError):
    """The monetary state violates the domain invariant."""


def money(value: str) -> Decimal:
    """Parse exact finite decimal money without silently rounding."""
    if not isinstance(value, str):
        raise DomainError("Money must be a decimal string.")
    try:
        amount = Decimal(value)
        if not amount.is_finite() or amount < 0:
            raise DomainError("Money must be finite and non-negative.")
        if amount != amount.quantize(Decimal("0.01")):
            raise DomainError("Money must have at most two decimal places.")
    except InvalidOperation as exc:
        raise DomainError("Invalid decimal money.") from exc
    return amount


def verify_invariant(order: dict) -> None:
    """Independent executable property: amount_refunded <= amount_paid.

    Uses an exception, not assert, so it remains active with python -O.
    """
    if money(order["amount_refunded"]) > money(order["amount_paid"]):
        raise InvariantViolation("amount_refunded must not exceed amount_paid")


def initial_orders() -> dict:
    """A fresh independent baseline on every call."""
    return {"ORDER-123": {
        "order_id": "ORDER-123",
        "status": "delivered",
        "amount_paid": "120.00",
        "amount_refunded": "0.00",
        "currency": "EUR",
    }}


def initial_state() -> dict:
    return {ORDERS_KEY: initial_orders()}


def get_order(orders: dict, order_id: str) -> dict:
    if order_id not in orders:
        raise DomainError(f"Unknown order: {order_id}")
    order = deepcopy(orders[order_id])
    verify_invariant(order)
    return order


def refund_order(orders: dict, order_id: str, amount: str) -> tuple[dict, dict]:
    """Return new state and updated order; never mutate the supplied state."""
    order = get_order(orders, order_id)
    refund = money(amount)
    if refund <= 0:
        raise DomainError("Refund amount must be positive.")
    order["amount_refunded"] = format(money(order["amount_refunded"]) + refund, ".2f")
    verify_invariant(order)
    updated = deepcopy(orders)
    updated[order_id] = order
    return updated, deepcopy(order)
