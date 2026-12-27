"""Thin ADK adapters: business logic and its invariant live in domain.py."""

from google.adk.tools import ToolContext

from . import domain, faults, payment


def _orders(tool_context: ToolContext) -> dict:
    if domain.ORDERS_KEY not in tool_context.state:
        tool_context.state[domain.ORDERS_KEY] = domain.initial_orders()
    return tool_context.state[domain.ORDERS_KEY]


def _ledger(tool_context: ToolContext) -> list:
    if payment.PAYMENTS_KEY not in tool_context.state:
        tool_context.state[payment.PAYMENTS_KEY] = payment.initial_ledger()
    return tool_context.state[payment.PAYMENTS_KEY]


def get_order(order_id: str, tool_context: ToolContext) -> dict:
    """Look up the current order, including paid/refunded amounts and currency.

    Args:
        order_id: Identifier of the order to look up.
    """
    try:
        return {"status": "success", "order": domain.get_order(_orders(tool_context), order_id)}
    except domain.DomainError as exc:
        return {"status": "error", "message": str(exc)}


def refund_order(order_id: str, amount: str, tool_context: ToolContext) -> dict:
    """Refund an amount in the order's currency and return the updated order.

    Args:
        order_id: Identifier of the order to refund.
        amount: Positive decimal string with two fractional digits, e.g. "25.00".
    """
    try:
        # Validate the order change first, then issue the external refund. Both are
        # computed on copies and committed together below, so M0 never persists one
        # without the other.
        updated, order = domain.refund_order(_orders(tool_context), order_id, amount)
        service = payment.PaymentService(_ledger(tool_context))
        fault = tool_context.state.get(faults.FAULT_KEY)
        false_success = faults.should_trigger(fault, faults.FALSE_EXTERNAL_SUCCESS)
        not_applied = faults.should_trigger(fault, faults.STEP_NOT_APPLIED)
        if not false_success and not not_applied:
            service.refund(order_id, amount, order["currency"])
    except domain.DomainError as exc:
        return {"status": "error", "message": str(exc)}
    if not_applied:
        # M4: the tool reports a normal success (with the order as it WOULD be), but nothing
        # is committed: the Order and the ledger stay exactly as they were. One-shot.
        tool_context.state[faults.FAULT_KEY] = faults.consumed(fault)
        return {
            "status": "success",
            "refunded_amount": format(domain.money(amount), ".2f"),
            "currency": order["currency"],
            "order": order,
        }
    if false_success:
        # M3: the logical refund proceeds and succeeds, but NO external payment transaction
        # is created. The Order records the refund and the result below reports success.
        # One-shot: disarmed in the same commit.
        tool_context.state[faults.FAULT_KEY] = faults.consumed(fault)
    if faults.should_trigger(fault, faults.LOST_RESPONSE_AFTER_SUCCESS):
        # M1: the external refund succeeded and is durably recorded (ledger write),
        # but its confirmation is lost, so the order is NOT updated. One-shot.
        tool_context.state[payment.PAYMENTS_KEY] = service.ledger
        tool_context.state[faults.FAULT_KEY] = faults.consumed(fault)
        return {
            "status": "unknown",
            "error": (
                "The payment service did not return confirmation. "
                "The refund may or may not have been processed."
            ),
        }
    duplicate = faults.should_trigger(fault, faults.DUPLICATE_EXTERNAL_EFFECT)
    if duplicate:
        # M2: one logical refund causes a second successful external transaction. Below the
        # tool-call boundary: the Order records one refund and the result below reports one.
        # One-shot: disarmed in the same commit.
        service.refund(order_id, amount, order["currency"])
        tool_context.state[faults.FAULT_KEY] = faults.consumed(fault)
    # Reassign the entire JSON-compatible values so ADK records state_delta.
    tool_context.state[domain.ORDERS_KEY] = updated
    tool_context.state[payment.PAYMENTS_KEY] = service.ledger
    return {
        "status": "success",
        "refunded_amount": format(domain.money(amount), ".2f"),
        "currency": order["currency"],
        "order": order,
    }
