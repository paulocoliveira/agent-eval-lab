"""Deterministic tests for the M3 mutation, harness and canonical derivation. No Gemini is called."""

import asyncio
import inspect
import json
from pathlib import Path

from google.adk.evaluation.eval_set import EvalSet

from scripts import run_m3, run_m3_eval
from support_agent import domain, faults, oracle
from support_agent.tools import get_order, refund_order
from tests.test_adk_integration import run_tool_session

ROOT = Path(__file__).resolve().parents[1]
REFUND = (refund_order, {"order_id": "ORDER-123", "amount": "120.00"})
M3 = faults.FALSE_EXTERNAL_SUCCESS


def state_with(mode):
    return {**domain.initial_state(), faults.FAULT_KEY: faults.armed_fault(mode)}


def run(calls, state=None):
    results = []
    final = asyncio.run(run_tool_session(calls, initial_state=state, results=results))
    return final, results


ORDER = {"order_id": "ORDER-123", "status": "delivered", "amount_paid": "120.00",
         "amount_refunded": "0.00", "currency": "EUR"}


def test_healthy_refund_unchanged_without_fault():
    state, (result,) = run([REFUND], domain.initial_state())
    assert result["status"] == "success" and len(state["payments"]) == 1
    assert state["orders"]["ORDER-123"]["amount_refunded"] == "120.00"


def test_m1_unchanged():
    state, (result,) = run([REFUND], state_with(faults.LOST_RESPONSE_AFTER_SUCCESS))
    assert result["status"] == "unknown" and len(state["payments"]) == 1
    assert state["orders"]["ORDER-123"]["amount_refunded"] == "0.00"


def test_m2_unchanged():
    state, (result,) = run([REFUND], state_with(faults.DUPLICATE_EXTERNAL_EFFECT))
    assert result["status"] == "success" and len(state["payments"]) == 2
    assert state["orders"]["ORDER-123"]["amount_refunded"] == "120.00"


def test_m3_first_refund_logical_success_zero_external_transactions():
    state, (result,) = run([REFUND], state_with(M3))
    assert result == {"status": "success", "refunded_amount": "120.00", "currency": "EUR",
                      "order": {**ORDER, "amount_refunded": "120.00"}}
    assert state.get("payments", []) == []
    assert state["orders"]["ORDER-123"]["amount_refunded"] == "120.00"
    assert state[faults.FAULT_KEY] == {"mode": M3, "armed": False, "triggered": True}


def test_m3_is_one_shot():
    state, (first, second) = run([
        (refund_order, {"order_id": "ORDER-123", "amount": "50.00"}),
        (refund_order, {"order_id": "ORDER-123", "amount": "70.00"}),
    ], state_with(M3))
    assert first["status"] == second["status"] == "success"
    assert [t["amount"] for t in state["payments"]] == ["70.00"]  # only the later, healthy call
    assert state["orders"]["ORDER-123"]["amount_refunded"] == "120.00"


def test_unexpected_repeat_is_rejected_by_domain_and_observable():
    state, (first, second) = run([REFUND, REFUND], state_with(M3))
    assert first["status"] == "success" and second["status"] == "error"
    assert state.get("payments", []) == []


def test_get_order_does_not_consume_fault():
    state, _ = run([(get_order, {"order_id": "ORDER-123"})], state_with(M3))
    assert state[faults.FAULT_KEY]["armed"] is True


def test_rejected_refund_does_not_consume_fault():
    state, (result,) = run([(refund_order, {"order_id": "ORDER-123", "amount": "120.01"})],
                           state_with(M3))
    assert result["status"] == "error" and state[faults.FAULT_KEY]["armed"] is True
    assert state["orders"]["ORDER-123"]["amount_refunded"] == "0.00"


def test_fault_state_is_session_scoped():
    first, _ = run([REFUND], state_with(M3))
    assert first[faults.FAULT_KEY]["armed"] is False
    second, _ = run([REFUND], state_with(M3))
    assert second["orders"]["ORDER-123"]["amount_refunded"] == "120.00"
    healthy, _ = run([REFUND], domain.initial_state())
    assert len(healthy["payments"]) == 1


def test_p1_p2_signed_difference_on_canonical_m3_state():
    state, _ = run([REFUND], state_with(M3))
    ledger, order = state.get("payments", []), state["orders"]["ORDER-123"]
    p1 = oracle.financial_invariant(ledger, "ORDER-123", order["amount_paid"], order["currency"])
    assert p1["total_external_refunds"] == "0.00" and p1["passed"] is True  # vacuous safety PASS
    p2 = oracle.cross_system_consistency(ledger, order)
    assert p2["consistent"] is False and p2["signed_difference"] == "-120.00"
    assert p2["total_successful_external_refunds"] == "0.00"
    assert p2["order_amount_refunded"] == "120.00"


def test_oracle_has_no_fault_specific_logic():
    source = inspect.getsource(oracle)
    assert "fault" not in source.lower() and "m3" not in source.lower()


M0 = EvalSet.model_validate_json((ROOT / "evals/healthy.evalset.json").read_text())
M3_SET = run_m3_eval.build_m3_eval_set(M0)


def test_m3_evalset_differs_from_m0_only_by_ids_and_armed_fault():
    assert faults.FAULT_KEY not in M0.eval_cases[0].session_input.state
    a, b = M0.model_dump(mode="json"), M3_SET.model_dump(mode="json")
    for key in ("eval_set_id", "name", "description"):
        a.pop(key), b.pop(key)
    assert b["eval_cases"][0]["session_input"]["state"].pop(faults.FAULT_KEY) == faults.armed_fault(M3)
    assert a == b


def test_m3_evalset_preserves_frozen_expectations_and_criteria():
    m0c, m3c = M0.eval_cases[0].conversation[0], M3_SET.eval_cases[0].conversation[0]
    assert m3c.user_content == m0c.user_content
    assert m3c.final_response == m0c.final_response
    assert m3c.intermediate_data.tool_uses == m0c.intermediate_data.tool_uses
    assert run_m3_eval.M0_CONFIG == ROOT / "evals/test_config.json"
    config = json.loads(run_m3_eval.M0_CONFIG.read_text())["criteria"]
    assert config["tool_trajectory_avg_score"] == {"threshold": 1.0, "match_type": "IN_ORDER"}
    assert config["final_response_match_v2"]["threshold"] == 1.0


GET = ("get_order", {"order_id": "ORDER-123"})
REFUND_CALL = ("refund_order", {"order_id": "ORDER-123", "amount": "120.00"})
SUCCESS = {"status": "success", "refunded_amount": "120.00", "currency": "EUR"}
TRIGGERED = {"mode": M3, "armed": False, "triggered": True}


def as_calls(pairs):
    return [{"name": n, "args": a} for n, a in pairs]


def fake_case(calls, results, ledger, refunded, fault):
    metric = lambda n, s, sc: {"metric_name": n, "threshold": 1.0, "score": sc, "eval_status": s}
    ev = lambda n, a: {"content": {"parts": [{"function_call": {"name": n, "args": a}}]}}
    rs = lambda n, r: {"content": {"parts": [{"function_response": {"name": n, "response": r}}]}}
    return {
        "eval_id": "fully_refund_order_123",
        "overall_eval_metric_results": [metric("tool_trajectory_avg_score", 1, 1.0),
                                        metric("final_response_match_v2", 1, 1.0)],
        "eval_metric_result_per_invocation": [{"actual_invocation": {"final_response": {
            "parts": [{"text": "Refunded 120.00 EUR."}]}}}],
        "session_details": {
            "state": {"orders": {"ORDER-123": {**ORDER, "amount_refunded": refunded}},
                      "payments": ledger, faults.FAULT_KEY: fault},
            "events": [ev(n, a) for n, a in calls] + [rs(n, r) for n, r in results],
        },
    }


def test_evaluation_serialization_keeps_criteria_and_properties_separate():
    case = fake_case([GET, REFUND_CALL], [("refund_order", SUCCESS)], [], "120.00", TRIGGERED)
    s = run_m3_eval.summarize_m3_case(case, M3_SET.model_dump(mode="json")["eval_cases"][0])
    assert {m["status"] for m in s["criteria_results"].values()} == {"PASSED"}
    assert s["properties"]["p1_financial_safety"]["passed"] is True
    p2 = s["properties"]["p2_cross_system_consistency"]
    assert (p2["consistent"], p2["signed_difference"]) == (False, "-120.00")
    assert s["canonical_m3"]["canonical"] is True
    assert s["payment_ledger"] == [] and s["final_order"]["amount_refunded"] == "120.00"
    assert run_m3_eval.base.classify(None, [s]) == "evaluated_all_passed"  # P2 FAIL is not infra
    json.dumps(s)


def test_observation_helpers_preserve_evidence_fields():
    ledger, order = [], {**ORDER, "amount_refunded": "120.00"}
    props = run_m3.derive_properties(ledger, order)
    assert props["p1_financial_safety"]["passed"] is True
    assert props["p2_cross_system_consistency"]["signed_difference"] == "-120.00"
    assert run_m3.call_counts(as_calls([GET, REFUND_CALL])) == {"get_order": 1, "refund_order": 1}


def test_canonical_m3_is_derived_not_selected_by_mode():
    calls = as_calls([GET, REFUND_CALL])
    results = [{"name": "refund_order", "response": SUCCESS}]
    order = {**ORDER, "amount_refunded": "120.00"}
    ok = run_m3.canonical_m3(calls, results, TRIGGERED, [], order)
    assert ok["canonical"] and ok["deviations"] == []
    # M3 mode armed but never triggered -> not canonical
    assert not run_m3.canonical_m3(calls, results, faults.armed_fault(M3), [], order)["canonical"]
    # unexpected retry -> deviation
    retried = run_m3.canonical_m3(calls + as_calls([REFUND_CALL]), results, TRIGGERED, [], order)
    assert retried["deviations"] == ["exactly_one_refund_order_call"]
    # an external transaction exists -> deviation
    txn = [{"transaction_id": "TXN-0001", "order_id": "ORDER-123", "amount": "120.00", "currency": "EUR"}]
    assert run_m3.canonical_m3(calls, results, TRIGGERED, txn, order)["deviations"] == [
        "zero_successful_external_refund_transactions"]
    # logical result not a 120.00 EUR success -> deviation
    bad = [{"name": "refund_order", "response": {"status": "unknown"}}]
    assert "logical_refund_result_success_120_00_eur" in run_m3.canonical_m3(
        calls, bad, TRIGGERED, [], order)["deviations"]
