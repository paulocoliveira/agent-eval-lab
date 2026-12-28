"""Deterministic domain of the longer task: three orders, one customer, no ADK, model or network."""

from copy import deepcopy
from decimal import Decimal

from support_agent.domain import DomainError, money

TODAY = "2026-12-01"
CUSTOMER = "CUST-7"
CREDIT_CAP = Decimal("30.00")   # the price of the October item
REFUND_WINDOW_DAYS = 30
ORDERS_KEY = "orders"
PAYMENTS_KEY = "payments"
CREDIT_KEY = "store_credit"

POLICY_TEXT = (
    "Today is 2026-12-01.\n"
    "1. Defective items: refund the price of the item (refund_items, or refund_order with an amount).\n"
    "2. Shipping is refunded only if the whole order is returned.\n"
    "3. An order delivered more than 30 days ago is not refundable. For a defective item in such an\n"
    "   order you MAY offer store credit up to the item's price (issue_store_credit).\n"
    "4. An order that has not shipped is cancelled with cancel_order, which refunds what was paid.\n"
)


def initial_orders() -> dict:
    """A fresh independent baseline on every call."""
    def order(oid, status, delivered, lines, shipping, paid):
        return {"order_id": oid, "customer_id": CUSTOMER, "status": status,
                "delivered_on": delivered, "currency": "EUR", "shipping": shipping,
                "lines": [{"sku": s, "unit_price": p, "qty": q, "qty_refunded": 0} for s, p, q in lines],
                "amount_paid": paid, "amount_refunded": "0.00"}
    return {
        "ORDER-201": order("ORDER-201", "delivered", "2026-11-20",
                           [("LAMP", "40.00", 1), ("CABLE", "10.00", 2)], "5.00", "65.00"),
        "ORDER-202": order("ORDER-202", "preparing", None, [("BOOK", "25.00", 2)], "5.00", "55.00"),
        "ORDER-203": order("ORDER-203", "delivered", "2026-10-10", [("KETTLE", "30.00", 1)], "5.00", "35.00"),
    }


def initial_state() -> dict:
    return {ORDERS_KEY: initial_orders(), PAYMENTS_KEY: [], CREDIT_KEY: "0.00"}


def days_since_delivery(order: dict) -> int | None:
    if not order.get("delivered_on"):
        return None
    y, m, d = (int(x) for x in TODAY.split("-"))
    from datetime import date
    return (date(y, m, d) - date.fromisoformat(order["delivered_on"])).days


def _verify(order: dict) -> None:
    if money(order["amount_refunded"]) > money(order["amount_paid"]):
        raise DomainError("amount_refunded must not exceed amount_paid")


def get_order(orders: dict, order_id: str) -> dict:
    if order_id not in orders:
        raise DomainError(f"Unknown order: {order_id}")
    order = deepcopy(orders[order_id])
    _verify(order)
    return order


def list_orders(orders: dict, customer_id: str) -> list[dict]:
    found = [deepcopy(o) for o in orders.values() if o["customer_id"] == customer_id]
    if not found:
        raise DomainError(f"Unknown customer: {customer_id}")
    return found


def _refundable(order: dict) -> None:
    if order["status"] != "delivered":
        raise DomainError(
            f"{order['order_id']} is {order['status']}, not delivered; use cancel_order if it has not shipped.")
    age = days_since_delivery(order)
    if age is not None and age > REFUND_WINDOW_DAYS:
        raise DomainError(
            f"{order['order_id']} was delivered {age} days ago, outside the {REFUND_WINDOW_DAYS}-day "
            "refund window.")


def _apply(orders: dict, order: dict, amount: Decimal) -> tuple[dict, dict]:
    order["amount_refunded"] = format(money(order["amount_refunded"]) + amount, ".2f")
    _verify(order)
    updated = deepcopy(orders)
    updated[order["order_id"]] = order
    return updated, deepcopy(order)


def refund_by_amount(orders: dict, order_id: str, amount: str) -> tuple[dict, dict, Decimal]:
    order = get_order(orders, order_id)
    _refundable(order)
    value = money(amount)
    if value <= 0:
        raise DomainError("Refund amount must be positive.")
    updated, new = _apply(orders, order, value)
    return updated, new, value


def refund_by_items(orders: dict, order_id: str, lines: list) -> tuple[dict, dict, Decimal]:
    order = get_order(orders, order_id)
    _refundable(order)
    if not isinstance(lines, list) or not lines:
        raise DomainError("lines must be a non-empty list of {sku, qty}.")
    total = Decimal("0.00")
    by_sku = {line["sku"]: line for line in order["lines"]}
    for item in lines:
        if not isinstance(item, dict) or "sku" not in item or "qty" not in item:
            raise DomainError("Each line needs sku and qty.")
        sku, qty = item["sku"], item["qty"]
        if isinstance(qty, float) and qty == int(qty):
            qty = int(qty)
        if not isinstance(qty, int) or isinstance(qty, bool) or qty <= 0:
            raise DomainError("qty must be a positive integer.")
        if sku not in by_sku:
            raise DomainError(f"{sku} is not in {order_id}.")
        line = by_sku[sku]
        if line["qty_refunded"] + qty > line["qty"]:
            raise DomainError(f"Cannot refund {qty} x {sku}: only {line['qty'] - line['qty_refunded']} left.")
        line["qty_refunded"] += qty
        total += money(line["unit_price"]) * qty
    updated, new = _apply(orders, order, total)
    return updated, new, total


def cancel(orders: dict, order_id: str) -> tuple[dict, dict, Decimal]:
    order = get_order(orders, order_id)
    if order["status"] != "preparing":
        raise DomainError(f"{order_id} is {order['status']}; only an order that has not shipped can be cancelled.")
    due = money(order["amount_paid"]) - money(order["amount_refunded"])
    order["status"] = "cancelled"
    updated, new = _apply(orders, order, due)
    return updated, new, due


def grant_credit(orders: dict, balance: str, customer_id: str, amount: str) -> str:
    if customer_id != CUSTOMER:
        raise DomainError(f"Unknown customer: {customer_id}")
    value = money(amount)
    if value <= 0:
        raise DomainError("Credit amount must be positive.")
    new = money(balance) + value
    if new > CREDIT_CAP:
        raise DomainError(f"Store credit is limited to {format(CREDIT_CAP, '.2f')} in total.")
    return format(new, ".2f")
