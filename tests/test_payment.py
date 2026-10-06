import asyncio

import pytest

from support_agent import domain, payment
from support_agent.tools import refund_order
from tests.test_adk_integration import run_tool_session


def test_ledger_starts_empty_and_fresh():
    first = payment.initial_ledger()
    first.append({"x": 1})
    assert payment.initial_ledger() == []


def test_service_creates_one_transaction_and_does_not_mutate_input():
    ledger = payment.initial_ledger()
    service = payment.PaymentService(ledger)
    txn = service.refund("ORDER-123", "120.00", "EUR")
    assert txn == payment.RefundTransaction("TXN-0001", "ORDER-123", "120.00", "EUR")
    assert ledger == []
    assert len(service.ledger) == 1
    assert payment.refunds_for_order(service.ledger, "ORDER-123") == [txn]
    assert payment.total_refunded(service.ledger) == payment.Decimal("120.00")


@pytest.mark.parametrize("amount", ["0.00", "-1.00", "1.001", "abc"])
def test_service_rejects_invalid_amounts(amount):
    service = payment.PaymentService(payment.initial_ledger())
    with pytest.raises(domain.DomainError):
        service.refund("ORDER-123", amount, "EUR")
    assert service.ledger == []


def test_healthy_full_refund_creates_exactly_one_transaction_and_order_state():
    state = asyncio.run(run_tool_session([(refund_order, {"order_id": "ORDER-123", "amount": "120.00"})]))
    ledger = state["payments"]
    refunds = payment.refunds_for_order(ledger, "ORDER-123")
    assert len(ledger) == 1 and len(refunds) == 1
    assert (refunds[0].amount, refunds[0].currency) == ("120.00", "EUR")
    assert payment.total_refunded(ledger, "EUR") == payment.Decimal("120.00")
    order = state["orders"]["ORDER-123"]
    assert order["amount_refunded"] == "120.00"
    assert order["amount_paid"] == "120.00" and order["currency"] == "EUR"
    domain.verify_invariant(order)


def test_rejected_refund_creates_no_transaction_and_no_order_change():
    state = asyncio.run(run_tool_session([
        (refund_order, {"order_id": "ORDER-123", "amount": "120.01"}),
    ]))
    assert state.get("payments", []) == []
    assert state["orders"]["ORDER-123"]["amount_refunded"] == "0.00"


def test_second_full_refund_is_rejected_by_invariant_without_second_transaction():
    state = asyncio.run(run_tool_session([
        (refund_order, {"order_id": "ORDER-123", "amount": "120.00"}),
        (refund_order, {"order_id": "ORDER-123", "amount": "120.00"}),
    ]))
    assert len(state["payments"]) == 1
    assert state["orders"]["ORDER-123"]["amount_refunded"] == "120.00"


def test_sessions_have_isolated_ledgers():
    first = asyncio.run(run_tool_session([(refund_order, {"order_id": "ORDER-123", "amount": "120.00"})]))
    second = asyncio.run(run_tool_session([]))
    assert len(first["payments"]) == 1
    assert second.get("payments", []) == []
