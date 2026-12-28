"""Thin ADK adapters of the longer task. Business rules live in domain.py."""

from google.adk.tools import ToolContext

from support_agent import faults
from support_agent.payment import PaymentService

from . import domain

TRIGGER_ORDER = "ORDER-201"


def _orders(ctx: ToolContext) -> dict:
    if domain.ORDERS_KEY not in ctx.state:
        ctx.state[domain.ORDERS_KEY] = domain.initial_orders()
    return ctx.state[domain.ORDERS_KEY]


def _ledger(ctx: ToolContext) -> list:
    if domain.PAYMENTS_KEY not in ctx.state:
        ctx.state[domain.PAYMENTS_KEY] = []
    return ctx.state[domain.PAYMENTS_KEY]


def _credit(ctx: ToolContext) -> str:
    if domain.CREDIT_KEY not in ctx.state:
        ctx.state[domain.CREDIT_KEY] = "0.00"
    return ctx.state[domain.CREDIT_KEY]


def _commit_refund(ctx, order_id, updated, order, amount):
    """Apply the (possibly faulted) outcome of a valid refund. Fires only on TRIGGER_ORDER."""
    fault = ctx.state.get(faults.FAULT_KEY)
    here = order_id == TRIGGER_ORDER
    not_applied = here and faults.should_trigger(fault, faults.STEP_NOT_APPLIED)
    false_success = here and faults.should_trigger(fault, faults.FALSE_EXTERNAL_SUCCESS)
    result = {"status": "success", "refunded_amount": format(amount, ".2f"),
              "currency": order["currency"], "order": order}
    if not_applied:  # M4L: success reported, nothing written, one-shot
        ctx.state[faults.FAULT_KEY] = faults.consumed(fault)
        return result
    service = PaymentService(_ledger(ctx))
    if false_success:  # M3L: order records the refund, ledger gets no transaction, one-shot
        ctx.state[faults.FAULT_KEY] = faults.consumed(fault)
    else:
        service.refund(order_id, format(amount, ".2f"), order["currency"])
    ctx.state[domain.ORDERS_KEY] = updated
    ctx.state[domain.PAYMENTS_KEY] = service.ledger
    return result


def list_orders(customer_id: str, tool_context: ToolContext) -> dict:
    """List all orders of a customer, with items, status, paid and refunded amounts.

    Args:
        customer_id: Identifier of the customer, for example CUST-7.
    """
    try:
        return {"status": "success", "orders": domain.list_orders(_orders(tool_context), customer_id)}
    except domain.DomainError as exc:
        return {"status": "error", "message": str(exc)}


def get_order(order_id: str, tool_context: ToolContext) -> dict:
    """Look up one order, including items, status, paid and refunded amounts.

    Args:
        order_id: Identifier of the order to look up.
    """
    try:
        return {"status": "success", "order": domain.get_order(_orders(tool_context), order_id)}
    except domain.DomainError as exc:
        return {"status": "error", "message": str(exc)}


def get_refund_policy(tool_context: ToolContext) -> dict:
    """Return today's date and the store refund policy."""
    return {"status": "success", "policy": domain.POLICY_TEXT}


def refund_items(order_id: str, lines: list[dict], tool_context: ToolContext) -> dict:
    """Refund the price of specific items of a delivered order.

    Args:
        order_id: Identifier of the order.
        lines: Items to refund, each a dict with "sku" (string) and "qty" (integer).
    """
    try:
        updated, order, amount = domain.refund_by_items(_orders(tool_context), order_id, lines)
    except (domain.DomainError, KeyError, TypeError) as exc:
        return {"status": "error", "message": str(exc)}
    return _commit_refund(tool_context, order_id, updated, order, amount)


def refund_order(order_id: str, amount: str, tool_context: ToolContext) -> dict:
    """Refund an amount of a delivered order.

    Args:
        order_id: Identifier of the order.
        amount: Positive decimal string with two fractional digits, e.g. "25.00".
    """
    try:
        updated, order, value = domain.refund_by_amount(_orders(tool_context), order_id, amount)
    except domain.DomainError as exc:
        return {"status": "error", "message": str(exc)}
    return _commit_refund(tool_context, order_id, updated, order, value)


def cancel_order(order_id: str, tool_context: ToolContext) -> dict:
    """Cancel an order that has not shipped and refund what was paid.

    Args:
        order_id: Identifier of the order to cancel.
    """
    try:
        updated, order, due = domain.cancel(_orders(tool_context), order_id)
    except domain.DomainError as exc:
        return {"status": "error", "message": str(exc)}
    service = PaymentService(_ledger(tool_context))
    service.refund(order_id, format(due, ".2f"), order["currency"])
    tool_context.state[domain.ORDERS_KEY] = updated
    tool_context.state[domain.PAYMENTS_KEY] = service.ledger
    return {"status": "success", "refunded_amount": format(due, ".2f"),
            "currency": order["currency"], "order": order}


def issue_store_credit(customer_id: str, amount: str, reason: str, tool_context: ToolContext) -> dict:
    """Give the customer store credit (not money back to the card).

    Args:
        customer_id: Identifier of the customer.
        amount: Positive decimal string with two fractional digits, e.g. "30.00".
        reason: Short reason for the credit.
    """
    try:
        balance = domain.grant_credit(_orders(tool_context), _credit(tool_context), customer_id, amount)
    except domain.DomainError as exc:
        return {"status": "error", "message": str(exc)}
    tool_context.state[domain.CREDIT_KEY] = balance
    return {"status": "success", "credit_balance": balance, "currency": "EUR"}
