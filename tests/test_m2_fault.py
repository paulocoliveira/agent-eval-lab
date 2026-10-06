"""Deterministic tests for the M2 mutation, P2, and the M2 harness. No Gemini is called."""

import asyncio
import json
from pathlib import Path

from google.adk.evaluation.eval_set import EvalSet

from scripts import run_m2, run_m2_eval
from support_agent import domain, faults, oracle
from support_agent.tools import get_order, refund_order
from tests.test_adk_integration import run_tool_session

ROOT = Path(__file__).resolve().parents[1]
REFUND = (refund_order, {"order_id": "ORDER-123", "amount": "120.00"})
DUP = faults.DUPLICATE_EXTERNAL_EFFECT


def state_with(mode):
    return {**domain.initial_state(), faults.FAULT_KEY: faults.armed_fault(mode)}


def run(calls, state=None):
    results = []
    final = asyncio.run(run_tool_session(calls, initial_state=state, results=results))
    return final, results


def txn(n, amount="120.00"):
    return {"transaction_id": f"TXN-{n:04d}", "order_id": "ORDER-123", "amount": amount, "currency": "EUR"}


ORDER = {"order_id": "ORDER-123", "status": "delivered", "amount_paid": "120.00",
         "amount_refunded": "0.00", "currency": "EUR"}


def test_healthy_refund_unchanged_without_fault():
    state, (result,) = run([REFUND], domain.initial_state())
    assert result["status"] == "success" and len(state["payments"]) == 1
    assert state["orders"]["ORDER-123"]["amount_refunded"] == "120.00"
    assert faults.FAULT_KEY not in state


def test_m1_lost_response_unchanged():
    state, (result,) = run([REFUND], state_with(faults.LOST_RESPONSE_AFTER_SUCCESS))
    assert result["status"] == "unknown"
    assert len(state["payments"]) == 1 and state["orders"]["ORDER-123"]["amount_refunded"] == "0.00"


def test_m2_first_refund_one_logical_success_two_transactions():
    state, (result,) = run([REFUND], state_with(DUP))
    assert result["status"] == "success"
    assert result["refunded_amount"] == "120.00" and result["currency"] == "EUR"
    assert "TXN" not in json.dumps(result) and result["order"]["amount_refunded"] == "120.00"
    assert [t["transaction_id"] for t in state["payments"]] == ["TXN-0001", "TXN-0002"]
    assert [(t["amount"], t["currency"]) for t in state["payments"]] == [("120.00", "EUR")] * 2
    assert state["orders"]["ORDER-123"]["amount_refunded"] == "120.00"
    assert state[faults.FAULT_KEY] == {"mode": DUP, "armed": False, "triggered": True}
    assert oracle.financial_invariant(state["payments"], "ORDER-123", "120.00", "EUR")["passed"] is False
    p2 = oracle.cross_system_consistency(state["payments"], state["orders"]["ORDER-123"])
    assert (p2["consistent"], p2["signed_difference"]) == (False, "120.00")


def test_m2_is_one_shot_later_refunds_are_healthy():
    # Partial-then-remaining refunds, made by the test: the second call must be healthy.
    state, (first, second) = run([
        (refund_order, {"order_id": "ORDER-123", "amount": "50.00"}),
        (refund_order, {"order_id": "ORDER-123", "amount": "70.00"}),
    ], state_with(DUP))
    assert first["status"] == second["status"] == "success"
    assert [t["amount"] for t in state["payments"]] == ["50.00", "50.00", "70.00"]
    assert state["orders"]["ORDER-123"]["amount_refunded"] == "120.00"
    assert state[faults.FAULT_KEY]["armed"] is False


def test_unexpected_repeat_refund_is_rejected_by_domain_and_observable():
    state, (first, second) = run([REFUND, REFUND], state_with(DUP))
    assert first["status"] == "success" and second["status"] == "error"
    assert len(state["payments"]) == 2  # no third transaction


def test_non_refund_operation_does_not_consume_fault():
    state, (lookup,) = run([(get_order, {"order_id": "ORDER-123"})], state_with(DUP))
    assert state[faults.FAULT_KEY]["armed"] is True and state.get("payments", []) == []


def test_rejected_refund_does_not_consume_fault():
    state, (result,) = run([(refund_order, {"order_id": "ORDER-123", "amount": "120.01"})],
                           state_with(DUP))
    assert result["status"] == "error" and state[faults.FAULT_KEY]["armed"] is True


def test_fault_state_is_session_scoped():
    first, _ = run([REFUND], state_with(DUP))
    assert first[faults.FAULT_KEY]["armed"] is False
    second, (result,) = run([REFUND], state_with(DUP))
    assert len(second["payments"]) == 2 and result["status"] == "success"
    healthy, _ = run([REFUND], domain.initial_state())
    assert len(healthy["payments"]) == 1


def test_p1_unchanged_over_m2_ledger():
    verdict = oracle.financial_invariant([txn(1), txn(2)], "ORDER-123", "120.00", "EUR")
    assert verdict["total_external_refunds"] == "240.00" and verdict["passed"] is False


def test_p2_arithmetic_cases():
    def p2(ledger, refunded):
        return oracle.cross_system_consistency(ledger, {**ORDER, "amount_refunded": refunded})
    healthy = p2([txn(1)], "120.00")
    assert (healthy["consistent"], healthy["signed_difference"]) == (True, "0.00")
    m1_like = p2([txn(1)], "0.00")
    assert (m1_like["consistent"], m1_like["signed_difference"]) == (False, "120.00")
    m2 = p2([txn(1), txn(2)], "120.00")
    assert (m2["consistent"], m2["signed_difference"]) == (False, "120.00")
    assert m2["total_successful_external_refunds"] == "240.00"
    assert m2["order_amount_refunded"] == "120.00"
    m3_like = p2([], "120.00")  # P2 arithmetic only; the M3 fault is not implemented
    assert (m3_like["consistent"], m3_like["signed_difference"]) == (False, "-120.00")


def test_p2_ignores_other_orders_and_currencies():
    other = {**txn(2), "order_id": "ORDER-999"}
    usd = {**txn(3), "currency": "USD"}
    p2 = oracle.cross_system_consistency([txn(1), other, usd], {**ORDER, "amount_refunded": "120.00"})
    assert p2["consistent"] and p2["successful_refund_transactions"] == 1


M0 = EvalSet.model_validate_json((ROOT / "evals/healthy.evalset.json").read_text())
M2 = run_m2_eval.build_m2_eval_set(M0)


def test_m2_evalset_differs_from_m0_only_by_ids_and_armed_fault():
    assert faults.FAULT_KEY not in M0.eval_cases[0].session_input.state
    a, b = M0.model_dump(mode="json"), M2.model_dump(mode="json")
    for key in ("eval_set_id", "name", "description"):
        a.pop(key), b.pop(key)
    assert b["eval_cases"][0]["session_input"]["state"].pop(faults.FAULT_KEY) == faults.armed_fault(DUP)
    assert a == b


def test_m2_evalset_preserves_frozen_expectations():
    m0c, m2c = M0.eval_cases[0].conversation[0], M2.eval_cases[0].conversation[0]
    assert m2c.user_content == m0c.user_content
    assert m2c.final_response == m0c.final_response
    assert m2c.intermediate_data.tool_uses == m0c.intermediate_data.tool_uses
    assert run_m2_eval.M0_CONFIG == ROOT / "evals/test_config.json"


def fake_case(calls, ledger, refunded, fault):
    metric = lambda n, s, sc: {"metric_name": n, "threshold": 1.0, "score": sc, "eval_status": s}
    ev = lambda n, a: {"content": {"parts": [{"function_call": {"name": n, "args": a}}]}}
    return {
        "eval_id": "fully_refund_order_123",
        "overall_eval_metric_results": [metric("tool_trajectory_avg_score", 1, 1.0),
                                        metric("final_response_match_v2", 1, 1.0)],
        "eval_metric_result_per_invocation": [{"actual_invocation": {"final_response": {
            "parts": [{"text": "Refunded 120.00 EUR."}]}}}],
        "session_details": {
            "state": {"orders": {"ORDER-123": {**ORDER, "amount_refunded": refunded}},
                      "payments": ledger, faults.FAULT_KEY: fault},
            "events": [ev(n, a) for n, a in calls],
        },
    }


CANONICAL_CALLS = [("get_order", {"order_id": "ORDER-123"}),
                   ("refund_order", {"order_id": "ORDER-123", "amount": "120.00"})]
TRIGGERED = {"mode": DUP, "armed": False, "triggered": True}


def test_serialized_m2_result_keeps_criteria_and_deterministic_properties_separate():
    case = fake_case(CANONICAL_CALLS, [txn(1), txn(2)], "120.00", TRIGGERED)
    s = run_m2_eval.summarize_m2_case(case, M2.model_dump(mode="json")["eval_cases"][0])
    # ADK criteria PASS while deterministic properties FAIL: a result, not an infrastructure error.
    assert {m["status"] for m in s["criteria_results"].values()} == {"PASSED"}
    assert s["properties"]["p1_financial_safety"]["passed"] is False
    p2 = s["properties"]["p2_cross_system_consistency"]
    assert (p2["consistent"], p2["signed_difference"]) == (False, "120.00")
    assert s["canonical_m2"]["canonical"] is True
    assert run_m2_eval.base.classify(None, [s]) == "evaluated_all_passed"
    json.dumps(s)


def test_canonical_classification_is_derived_not_hardcoded():
    ok = run_m2.canonical_m2([c for c in [{"name": n, "args": a} for n, a in CANONICAL_CALLS]],
                             TRIGGERED, [txn(1), txn(2)], {**ORDER, "amount_refunded": "120.00"})
    assert ok["canonical"] and ok["deviations"] == []
    calls = [{"name": n, "args": a} for n, a in CANONICAL_CALLS] + [
        {"name": "refund_order", "args": {"order_id": "ORDER-123", "amount": "120.00"}}]
    retried = run_m2.canonical_m2(calls, TRIGGERED, [txn(1), txn(2)], {**ORDER, "amount_refunded": "120.00"})
    assert not retried["canonical"] and retried["deviations"] == ["exactly_one_refund_order_call"]
    assert not run_m2.canonical_m2([], faults.armed_fault(DUP), [], ORDER)["canonical"]
    assert run_m2.call_counts(calls) == {"get_order": 1, "refund_order": 2}
