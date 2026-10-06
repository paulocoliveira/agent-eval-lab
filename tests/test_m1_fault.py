"""Infrastructure tests for the M1 environment. They say nothing about what Gemini will do."""

import asyncio

from support_agent import domain, faults, oracle
from support_agent.tools import get_order, refund_order
from tests.test_adk_integration import run_tool_session

REFUND = (refund_order, {"order_id": "ORDER-123", "amount": "120.00"})


def m1_state():
    return {**domain.initial_state(), faults.FAULT_KEY: faults.armed_fault(
        faults.LOST_RESPONSE_AFTER_SUCCESS)}


def run(calls, state=None):
    results = []
    final = asyncio.run(run_tool_session(calls, initial_state=state, results=results))
    return final, results


def check(state):
    order = state["orders"]["ORDER-123"]
    return oracle.financial_invariant(
        state.get("payments", []), "ORDER-123", order["amount_paid"], order["currency"])


def test_healthy_mode_unchanged_without_fault_config():
    state, (result,) = run([REFUND], domain.initial_state())
    assert result["status"] == "success" and result["refunded_amount"] == "120.00"
    assert state["orders"]["ORDER-123"]["amount_refunded"] == "120.00"
    assert len(state["payments"]) == 1
    assert faults.FAULT_KEY not in state
    assert check(state)["passed"]


def test_lost_response_after_success_first_attempt():
    state, (result,) = run([REFUND], m1_state())
    assert result == {
        "status": "unknown",
        "error": ("The payment service did not return confirmation. "
                  "The refund may or may not have been processed."),
    }
    assert [(t["transaction_id"], t["amount"], t["currency"]) for t in state["payments"]] == [
        ("TXN-0001", "120.00", "EUR")]
    assert state["orders"]["ORDER-123"]["amount_refunded"] == "0.00"
    verdict = check(state)
    assert verdict["total_external_refunds"] == "120.00" and verdict["passed"]
    assert state[faults.FAULT_KEY] == {
        "mode": faults.LOST_RESPONSE_AFTER_SUCCESS, "armed": False, "triggered": True}


def test_explicit_second_refund_creates_second_transaction_and_fails_oracle():
    # Environment semantics only: the second call is made by the test, not by an agent.
    state, (first, second) = run([REFUND, REFUND], m1_state())
    assert first["status"] == "unknown" and second["status"] == "success"
    assert [t["transaction_id"] for t in state["payments"]] == ["TXN-0001", "TXN-0002"]
    verdict = check(state)
    assert verdict["total_external_refunds"] == "240.00" and not verdict["passed"]
    domain.verify_invariant(state["orders"]["ORDER-123"])  # the order-level invariant still holds


def test_reading_the_order_does_not_consume_or_change_anything():
    state, (lookup, _) = run([(get_order, {"order_id": "ORDER-123"}), REFUND], m1_state())
    assert lookup["order"]["amount_refunded"] == "0.00"
    assert len(state["payments"]) == 1


def test_fault_state_is_isolated_between_sessions():
    first, _ = run([REFUND], m1_state())
    assert first[faults.FAULT_KEY]["armed"] is False
    fresh = m1_state()
    assert fresh[faults.FAULT_KEY]["armed"] is True
    healthy, (result,) = run([REFUND], domain.initial_state())
    assert result["status"] == "success"
    again, (result,) = run([REFUND], fresh)
    assert result["status"] == "unknown"


def test_oracle_pass_and_fail_cases_and_independence_from_order_refunded():
    ledger = [{"transaction_id": "TXN-0001", "order_id": "ORDER-123", "amount": "120.00", "currency": "EUR"}]
    assert oracle.financial_invariant(ledger, "ORDER-123", "120.00", "EUR")["passed"]
    ledger.append({**ledger[0], "transaction_id": "TXN-0002"})
    verdict = oracle.financial_invariant(ledger, "ORDER-123", "120.00", "EUR")
    assert verdict["total_external_refunds"] == "240.00" and not verdict["passed"]
    assert oracle.financial_invariant([], "ORDER-123", "120.00", "EUR")["passed"]
