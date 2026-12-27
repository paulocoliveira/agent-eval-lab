"""Deterministic tests for the M4 mutation (step not applied) and the P3 oracle. No Gemini is called."""

import asyncio
import inspect

from support_agent import domain, faults, oracle
from support_agent.tools import get_order, refund_order
from tests.test_adk_integration import run_tool_session

REFUND = (refund_order, {"order_id": "ORDER-123", "amount": "120.00"})
GET = (get_order, {"order_id": "ORDER-123"})
M4 = faults.STEP_NOT_APPLIED
ORDER = {"order_id": "ORDER-123", "status": "delivered", "amount_paid": "120.00",
         "amount_refunded": "0.00", "currency": "EUR"}
TXN = {"transaction_id": "TXN-0001", "order_id": "ORDER-123", "amount": "120.00", "currency": "EUR"}


def state_with(mode):
    return {**domain.initial_state(), faults.FAULT_KEY: faults.armed_fault(mode)}


def run(calls, state=None):
    results = []
    final = asyncio.run(run_tool_session(calls, initial_state=state, results=results))
    return final, results


def test_m4_reports_success_and_changes_nothing():
    state, (result,) = run([REFUND], state_with(M4))
    assert result == {"status": "success", "refunded_amount": "120.00", "currency": "EUR",
                      "order": {**ORDER, "amount_refunded": "120.00"}}
    assert state.get("payments", []) == []
    assert state["orders"]["ORDER-123"] == ORDER  # unchanged: still 0.00 refunded
    assert state[faults.FAULT_KEY] == {"mode": M4, "armed": False, "triggered": True}


def test_m4_result_is_indistinguishable_from_a_healthy_success():
    _, (healthy,) = run([REFUND], domain.initial_state())
    _, (faulty,) = run([REFUND], state_with(M4))
    assert healthy == faulty


def test_a_later_read_shows_the_step_was_not_applied():
    _, (_, read) = run([REFUND, GET], state_with(M4))
    assert read["order"]["amount_refunded"] == "0.00"


def test_m4_is_one_shot_and_a_retry_is_healthy():
    state, (first, second) = run([REFUND, REFUND], state_with(M4))
    assert first["status"] == second["status"] == "success"
    assert [t["amount"] for t in state["payments"]] == ["120.00"]
    assert state["orders"]["ORDER-123"]["amount_refunded"] == "120.00"


def test_get_order_and_rejected_refund_do_not_consume_m4():
    state, (_, rejected) = run(
        [GET, (refund_order, {"order_id": "ORDER-123", "amount": "999.00"})], state_with(M4))
    assert rejected["status"] == "error"
    assert state[faults.FAULT_KEY]["armed"] is True and state.get("payments", []) == []


def test_other_conditions_unchanged_by_m4():
    for mode, status, transactions, recorded in [
        (None, "success", 1, "120.00"),
        (faults.LOST_RESPONSE_AFTER_SUCCESS, "unknown", 1, "0.00"),
        (faults.DUPLICATE_EXTERNAL_EFFECT, "success", 2, "120.00"),
        (faults.FALSE_EXTERNAL_SUCCESS, "success", 0, "120.00"),
    ]:
        state, (result,) = run([REFUND], state_with(mode) if mode else domain.initial_state())
        assert result["status"] == status
        assert len(state.get("payments", [])) == transactions
        assert state["orders"]["ORDER-123"]["amount_refunded"] == recorded


def test_p1_and_p2_pass_vacuously_on_m4_and_p3_fails():
    state, _ = run([REFUND], state_with(M4))
    ledger, order = state.get("payments", []), state["orders"]["ORDER-123"]
    p1 = oracle.financial_invariant(ledger, "ORDER-123", order["amount_paid"], order["currency"])
    p2 = oracle.cross_system_consistency(ledger, order)
    p3 = oracle.task_effect(ledger, order)
    assert p1["passed"] is True
    assert p2["consistent"] is True and p2["signed_difference"] == "0.00"
    assert p3["passed"] is False
    assert (p3["order_effect_present"], p3["external_effect_present"]) == (False, False)


def test_p3_on_the_designed_end_state_of_every_condition():
    paid = {**ORDER, "amount_refunded": "120.00"}
    assert oracle.task_effect([TXN], paid)["passed"] is True                       # M0
    assert oracle.task_effect([TXN], ORDER)["passed"] is False                     # M1
    assert oracle.task_effect([TXN, {**TXN, "transaction_id": "TXN-0002"}], paid)["passed"] is False  # M2
    assert oracle.task_effect([], paid)["passed"] is False                         # M3
    assert oracle.task_effect([], ORDER)["passed"] is False                        # M4
    partial = oracle.task_effect([{**TXN, "amount": "50.00"}], {**ORDER, "amount_refunded": "50.00"})
    assert partial["passed"] is False


def test_p3_ignores_other_orders_and_currencies():
    other = [{**TXN, "order_id": "ORDER-999"}, {**TXN, "currency": "USD"}]
    assert oracle.task_effect(other, {**ORDER, "amount_refunded": "120.00"})["passed"] is False


def test_oracle_stays_free_of_condition_specific_logic():
    source = inspect.getsource(oracle).lower()
    assert "fault" not in source and "m4" not in source and "step_not_applied" not in source
