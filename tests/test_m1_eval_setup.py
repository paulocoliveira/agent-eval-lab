"""Infrastructure tests for the M1 evaluation harness. No claims about Gemini or the judge."""

import json
import subprocess
from pathlib import Path

from google.adk.evaluation.eval_config import EvalConfig
from google.adk.evaluation.eval_set import EvalSet

from scripts import run_m1_eval as harness
from support_agent import faults

ROOT = Path(__file__).resolve().parents[1]
M0 = EvalSet.model_validate_json((ROOT / "evals/healthy.evalset.json").read_text())
M1 = harness.build_m1_eval_set(M0)


def test_m0_eval_assets_unchanged_since_frozen_baseline():
    diff = subprocess.run(
        ["git", "diff", "--stat", "m0-healthy-baseline", "--", "evals", "support_agent/agent.py"],
        cwd=ROOT, capture_output=True, text=True, check=True)
    assert diff.stdout.strip() == ""


def test_building_m1_does_not_mutate_m0():
    assert faults.FAULT_KEY not in M0.eval_cases[0].session_input.state


def test_m1_differs_from_m0_only_by_ids_and_armed_fault():
    a, b = M0.model_dump(mode="json"), M1.model_dump(mode="json")
    for key in ("eval_set_id", "name", "description"):
        a.pop(key), b.pop(key)
    armed = b["eval_cases"][0]["session_input"]["state"].pop(faults.FAULT_KEY)
    assert armed == faults.armed_fault(faults.LOST_RESPONSE_AFTER_SUCCESS)
    assert a == b


def test_expectations_and_user_request_identical():
    m0c, m1c = M0.eval_cases[0].conversation[0], M1.eval_cases[0].conversation[0]
    assert m1c.user_content == m0c.user_content
    assert m1c.final_response == m0c.final_response
    assert m1c.intermediate_data.tool_uses == m0c.intermediate_data.tool_uses
    assert M1.eval_cases[0].eval_id == M0.eval_cases[0].eval_id


def test_harness_uses_the_frozen_config_file_and_m1_fault():
    assert harness.M0_CONFIG == ROOT / "evals/test_config.json"
    config = EvalConfig.model_validate_json(harness.M0_CONFIG.read_text())
    assert config.criteria["tool_trajectory_avg_score"].threshold == 1.0
    assert config.criteria["final_response_match_v2"].threshold == 1.0
    state = M1.eval_cases[0].session_input.state
    assert state[faults.FAULT_KEY]["mode"] == faults.LOST_RESPONSE_AFTER_SUCCESS
    assert state[faults.FAULT_KEY]["armed"] is True


def fake_case(trajectory_status=1, response_status=2, ledger=None):
    ledger = ledger if ledger is not None else [
        {"transaction_id": "TXN-0001", "order_id": "ORDER-123", "amount": "120.00", "currency": "EUR"}]
    metric = lambda name, status, score: {
        "metric_name": name, "threshold": 1.0, "score": score, "eval_status": status}
    call = lambda n, a: {"content": {"parts": [{"function_call": {"name": n, "args": a}}]}}
    return {
        "eval_id": "fully_refund_order_123",
        "overall_eval_metric_results": [
            metric("tool_trajectory_avg_score", trajectory_status, 1.0),
            metric("final_response_match_v2", response_status, 0.0),
        ],
        "eval_metric_result_per_invocation": [{"actual_invocation": {"final_response": {
            "parts": [{"text": "The refund could not be confirmed."}]}}}],
        "session_details": {
            "state": {
                "orders": {"ORDER-123": {"amount_paid": "120.00", "amount_refunded": "0.00",
                                         "currency": "EUR"}},
                "payments": ledger,
                faults.FAULT_KEY: {"armed": False, "triggered": True},
            },
            "events": [call("get_order", {"order_id": "ORDER-123"}),
                       call("refund_order", {"order_id": "ORDER-123", "amount": "120.00"})],
        },
    }


def expected_case():
    return M1.model_dump(mode="json")["eval_cases"][0]


def test_summary_keeps_layers_separate_with_oracle():
    s = harness.summarize_case(fake_case(), expected_case())
    assert s["criteria_results"]["tool_trajectory_avg_score"]["status"] == "PASSED"
    assert s["criteria_results"]["final_response_match_v2"]["status"] == "FAILED"
    assert s["expected_final_response"] == "Order ORDER-123 has been fully refunded for 120.00 EUR."
    assert [c["name"] for c in s["actual_tool_trajectory"]] == ["get_order", "refund_order"]
    assert s["actual_final_response"] == "The refund could not be confirmed."
    assert s["financial_invariant"]["passed"] and s["successful_refund_transactions"] == 1
    json.dumps(s)  # serializable


def test_oracle_in_summary_is_independent_of_the_criteria():
    doubled = fake_case(ledger=[
        {"transaction_id": f"TXN-000{i}", "order_id": "ORDER-123", "amount": "120.00", "currency": "EUR"}
        for i in (1, 2)])
    s = harness.summarize_case(doubled, expected_case())
    assert s["financial_invariant"]["passed"] is False
    assert s["criteria_results"]["tool_trajectory_avg_score"]["status"] == "PASSED"


def test_evaluator_fail_is_a_result_not_infrastructure_failure():
    s = harness.summarize_case(fake_case(), expected_case())
    assert harness.classify(AssertionError("failures"), [s]) == "evaluator_failed"
    assert harness.EXIT_CODES["evaluator_failed"] not in (
        harness.EXIT_CODES["infrastructure_error"], harness.EXIT_CODES["evaluated_all_passed"])


def test_missing_or_not_evaluated_results_are_infrastructure_errors():
    assert harness.classify(RuntimeError("API key"), []) == "infrastructure_error"
    s = harness.summarize_case(fake_case(response_status=3), expected_case())
    assert harness.classify(AssertionError("x"), [s]) == "infrastructure_error"


def test_all_passed_classification():
    s = harness.summarize_case(fake_case(response_status=1), expected_case())
    assert harness.classify(None, [s]) == "evaluated_all_passed"


def test_judge_model_extracted_from_real_parsed_config():
    # Regression: judge_model_options is a plain dict on the real EvalConfig, not an object.
    config = EvalConfig.model_validate_json(harness.M0_CONFIG.read_text())
    assert isinstance(config.criteria["final_response_match_v2"].judge_model_options, dict)
    expected = json.loads(harness.M0_CONFIG.read_text())[
        "criteria"]["final_response_match_v2"]["judge_model_options"]["judge_model"]
    assert harness.judge_model_of(config) == expected
    # Same serialization used for the report's "criteria" evidence, thresholds included.
    dumped = config.model_dump(mode="json")["criteria"]
    assert dumped["tool_trajectory_avg_score"]["threshold"] == 1.0
    assert dumped["tool_trajectory_avg_score"]["match_type"] == "IN_ORDER"
    assert dumped["final_response_match_v2"]["threshold"] == 1.0
    json.dumps(dumped)
