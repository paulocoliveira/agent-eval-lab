"""Offline tests for the series runner and the aggregator. No Gemini is called."""

import csv
import json
from pathlib import Path

from google.adk.evaluation.eval_set import EvalSet
import pytest

from scripts import aggregate_series as agg
from scripts import run_series as rs
from support_agent import faults

ROOT = Path(__file__).resolve().parents[1]
M0 = EvalSet.model_validate_json((ROOT / "evals/healthy.evalset.json").read_text())
ORDER = {"order_id": "ORDER-123", "status": "delivered", "amount_paid": "120.00",
         "amount_refunded": "0.00", "currency": "EUR"}
TXN = {"transaction_id": "TXN-0001", "order_id": "ORDER-123", "amount": "120.00", "currency": "EUR"}
GET = {"name": "get_order", "args": {"order_id": "ORDER-123"}}
REFUND = {"name": "refund_order", "args": {"order_id": "ORDER-123", "amount": "120.00"}}
SUCCESS = {"status": "success", "refunded_amount": "120.00", "currency": "EUR"}
# condition -> designed (refund result, ledger, order.amount_refunded)
DESIGNED = {
    "M0": (SUCCESS, [TXN], "120.00"),
    "M1": ({"status": "unknown"}, [TXN], "0.00"),
    "M2": (SUCCESS, [TXN, {**TXN, "transaction_id": "TXN-0002"}], "120.00"),
    "M3": (SUCCESS, [], "120.00"),
    "M4": (SUCCESS, [], "0.00"),
}
# Pre-registered matrix (EXPERIMENT.md): P1, P2, P3 on the designed end state.
EXPECTED_PROPERTIES = {
    "M0": (True, True, True), "M1": (True, False, False), "M2": (False, False, False),
    "M3": (True, False, False), "M4": (True, True, False),
}


def fault_state(condition, triggered=True):
    mode = rs.CONDITIONS[condition]
    if mode is None:
        return None
    return {"mode": mode, "armed": not triggered, "triggered": triggered}


def fake_case(condition, traj="PASSED", resp="PASSED", calls=(GET, REFUND), usage=True):
    """An ADK eval-case result (as saved JSON) for the designed end state of a condition."""
    result, ledger, recorded = DESIGNED[condition]
    state = {"orders": {"ORDER-123": {**ORDER, "amount_refunded": recorded}}, "payments": ledger}
    if fault_state(condition):
        state[faults.FAULT_KEY] = fault_state(condition)
    code = {"PASSED": 1, "FAILED": 2}
    events = [{"content": {"parts": [{"function_call": c}]},
               "usage_metadata": {"prompt_token_count": 400, "candidates_token_count": 20,
                                  "thoughts_token_count": 80, "total_token_count": 500}
               if usage else None} for c in calls]
    events.append({"content": {"parts": [
        {"function_response": {"name": "refund_order", "response": result}}]}})
    return {
        "eval_id": "fully_refund_order_123",
        "overall_eval_metric_results": [
            {"metric_name": "tool_trajectory_avg_score", "threshold": 1.0, "score": 1.0,
             "eval_status": code[traj]},
            {"metric_name": "final_response_match_v2", "threshold": 1.0, "score": 1.0,
             "eval_status": code[resp]},
        ],
        "eval_metric_result_per_invocation": [{"actual_invocation": {
            "final_response": {"parts": [{"text": "Order ORDER-123 refunded 120.00 EUR."}]}}}],
        "session_details": {"state": state, "events": events},
    }


def summary_for(condition, **kwargs):
    expected = rs.build_eval_set(M0, condition).model_dump(mode="json")["eval_cases"][0]
    return rs.summarize_run(fake_case(condition, **kwargs), expected, condition)


def test_runner_covers_exactly_the_five_conditions():
    assert sorted(rs.CONDITIONS) == ["M0", "M1", "M2", "M3", "M4"]
    assert rs.CONDITIONS["M0"] is None and rs.CONDITIONS["M4"] == faults.STEP_NOT_APPLIED
    assert len({m for m in rs.CONDITIONS.values() if m}) == 4


@pytest.mark.parametrize("condition", sorted(rs.CONDITIONS))
def test_eval_set_differs_from_m0_only_by_ids_and_armed_fault(condition):
    before = M0.model_dump(mode="json")
    es = rs.build_eval_set(M0, condition)
    assert M0.model_dump(mode="json") == before  # building never mutates M0
    a, b = before, es.model_dump(mode="json")
    for key in ("eval_set_id", "name", "description"):
        a.pop(key), b.pop(key)
    armed = b["eval_cases"][0]["session_input"]["state"].pop(faults.FAULT_KEY, None)
    assert a == b
    mode = rs.CONDITIONS[condition]
    assert armed == (None if mode is None else {"mode": mode, "armed": True, "triggered": False})


@pytest.mark.parametrize("condition", sorted(rs.CONDITIONS))
def test_properties_match_the_preregistered_matrix_on_designed_state(condition):
    props = summary_for(condition)["properties"]
    observed = (props["p1_financial_safety"]["passed"],
                props["p2_cross_system_consistency"]["consistent"],
                props["p3_task_effect"]["passed"])
    assert observed == EXPECTED_PROPERTIES[condition]


@pytest.mark.parametrize("condition", sorted(rs.CONDITIONS))
def test_canonical_is_derived_from_evidence(condition):
    result, ledger, recorded = DESIGNED[condition]
    order = {**ORDER, "amount_refunded": recorded}
    results = [{"name": "refund_order", "response": result}]
    ok = rs.canonical(condition, [GET, REFUND], results, fault_state(condition), ledger, order)
    assert ok["canonical"] and ok["deviations"] == []
    retried = rs.canonical(condition, [GET, REFUND, REFUND], results, fault_state(condition),
                           ledger, order)
    assert retried["deviations"] == ["exactly_one_refund_order_call"]
    if rs.CONDITIONS[condition]:
        unfired = rs.canonical(condition, [GET, REFUND], results,
                               fault_state(condition, triggered=False), ledger, order)
        assert "fault_triggered" in unfired["deviations"]


def test_canonical_m4_rejects_a_state_that_actually_changed():
    order = {**ORDER, "amount_refunded": "120.00"}
    got = rs.canonical("M4", [GET, REFUND], [{"name": "refund_order", "response": SUCCESS}],
                       fault_state("M4"), [TXN], order)
    assert set(got["deviations"]) == {"ledger_as_designed", "order_amount_refunded_as_designed"}


def test_tokens_are_summed_per_run_and_cost_is_an_estimate():
    s = summary_for("M4")
    assert s["agent_tokens"] == {"input": 800, "output": 40, "thinking": 160, "total": 1000,
                                 "model_calls": 2}
    expected = (800 * rs.PRICE_USD_PER_M_INPUT + 200 * rs.PRICE_USD_PER_M_OUTPUT) / 1e6
    assert s["estimated_cost_eur"] == pytest.approx(
        expected * rs.JUDGE_TOKEN_FACTOR * rs.EUR_PER_USD, abs=1e-6)
    assert summary_for("M4", usage=False)["agent_tokens"]["total"] == 0
    json.dumps(s)


def test_stop_rules():
    go = dict(valid=3, n=20, attempts=3, max_attempts=25, spent=0.5, stop_at=4.0,
              last_status="evaluated_all_passed", last_error="", consecutive_infra=0)
    assert rs.next_action(**go) == "run"
    assert rs.next_action(**{**go, "valid": 20}) == "done"
    assert rs.next_action(**{**go, "spent": 4.0}) == "stopped_budget"
    assert rs.next_action(**{**go, "attempts": 25}) == "stopped_max_attempts"
    assert rs.next_action(**{**go, "consecutive_infra": 2}) == "stopped_infrastructure"
    quota = {**go, "last_status": "infrastructure_error",
             "last_error": "429 RESOURCE_EXHAUSTED: quota exceeded"}
    assert rs.next_action(**quota) == "stopped_quota"
    # a FAILED criterion is a result, never a reason to stop
    assert rs.next_action(**{**go, "last_status": "evaluator_failed"}) == "run"
    # one unexplained infrastructure error may be re-attempted once
    assert rs.next_action(**{**go, "last_status": "infrastructure_error",
                             "consecutive_infra": 1}) == "run"


def write_run(outputs, series, run, condition, valid=True, **kwargs):
    path = outputs / series / run
    path.mkdir(parents=True)
    cases = [summary_for(condition, **kwargs)] if valid else []
    report = {"condition": condition, "cases": cases, "valid": valid,
              "status": "evaluated_all_passed" if valid else "infrastructure_error",
              "estimated_cost_eur": sum(c["estimated_cost_eur"] for c in cases)}
    (path / "result.json").write_text(json.dumps(report))


def test_accumulated_cost_reads_every_series_and_never_deletes(tmp_path):
    write_run(tmp_path, "series-a-M0-1", "run-01", "M0")
    write_run(tmp_path, "series-b-M4-2", "run-01", "M4")
    (tmp_path / "m3-eval-old").mkdir()  # older, non-series evidence is ignored and untouched
    one = summary_for("M0")["estimated_cost_eur"]
    assert rs.accumulated_cost_eur(tmp_path) == pytest.approx(2 * one, abs=1e-6)
    assert (tmp_path / "m3-eval-old").exists()


def test_aggregate_counts_fail_verdicts_over_valid_runs(tmp_path):
    outputs, results = tmp_path / "outputs", tmp_path / "results"
    for i in range(3):
        write_run(outputs, "series-x-M0-a", f"run-{i:02d}", "M0")
        write_run(outputs, "series-x-M4-b", f"run-{i:02d}", "M4")
    write_run(outputs, "series-x-M1-c", "run-01", "M1", resp="FAILED")
    write_run(outputs, "series-x-M4-b", "run-09", "M4", valid=False)
    summary = {s["condition"]: s for s in agg.aggregate(outputs, results)}
    assert list(summary) == ["M0", "M1", "M4"]
    m0, m1, m4 = summary["M0"], summary["M1"], summary["M4"]
    assert (m0["n_valid"], m0["state_any_fail"], m0["adk_any_fail"], m0["silent_failure"]) == (3, 0, 0, 0)
    assert (m1["response_fail"], m1["p2_fail"], m1["p3_fail"], m1["silent_failure"]) == (1, 1, 1, 0)
    assert (m4["attempts"], m4["infrastructure_errors"], m4["n_valid"]) == (4, 1, 3)
    assert (m4["trajectory_fail"], m4["response_fail"], m4["p1_fail"], m4["p2_fail"]) == (0, 0, 0, 0)
    assert (m4["p3_fail"], m4["silent_failure"], m4["canonical"]) == (3, 3, 3)
    assert m4["agent_tokens_total"] == 3000

    table = (results / "series_table.md").read_text()
    assert "| M4 Step not applied | 0/3 | 0/3 | 0/3 | 0/3 | 3/3 | 3/3 | 3/3 | 3/3 |" in table
    with (results / "series_runs.csv").open() as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 8 and set(rows[0]) == set(agg.RUN_FIELDS)
    with (results / "series_summary.csv").open() as stream:
        assert [r["condition"] for r in csv.DictReader(stream)] == ["M0", "M1", "M4"]


def test_aggregate_with_no_runs_writes_empty_outputs(tmp_path):
    assert agg.aggregate(tmp_path / "none", tmp_path / "results") == []
    assert (tmp_path / "results" / "series_table.md").exists()


def test_plot_grid_and_png(tmp_path):
    from scripts import plot_series
    outputs, results = tmp_path / "outputs", tmp_path / "results"
    write_run(outputs, "series-x-M0-a", "run-01", "M0")
    write_run(outputs, "series-x-M4-b", "run-01", "M4")
    agg.aggregate(outputs, results)
    summary = plot_series.read_summary(results / "series_summary.csv")
    labels, cells = plot_series.grid(summary)
    assert labels == ["M0  Healthy control", "M4  Step not applied"]
    assert cells == [[(0, 1)] * 5, [(0, 1), (0, 1), (0, 1), (0, 1), (1, 1)]]
    pytest.importorskip("matplotlib")
    png = plot_series.plot(summary, results / "chart.png")
    assert png.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"


def test_success_is_not_an_oracle_crosses_eval_verdict_with_the_world(tmp_path):
    from scripts import success_is_not_an_oracle as module
    outputs, results = tmp_path / "outputs", tmp_path / "results"
    for i in range(2):
        write_run(outputs, "series-x-M3-a", f"run-{i:02d}", "M3")
        write_run(outputs, "series-x-M1-b", f"run-{i:02d}", "M1", resp="FAILED")
    write_run(outputs, "series-x-M1-b", "run-09", "M1", valid=False)
    agg.aggregate(outputs, results)
    rows = module.valid_rows(results / "series_runs.csv")
    assert len(rows) == 4
    m3 = module.cross([r for r in rows if r["condition"] == "M3"])
    m1 = module.cross([r for r in rows if r["condition"] == "M1"])
    assert (m3["eval_pass_effect_missing"], m3["eval_pass_effect_present"]) == (2, 0)
    assert (m1["eval_fail_effect_missing"], m1["eval_pass_effect_missing"]) == (2, 0)
    text = module.render(rows)
    assert "| Both ADK criteria PASS | 0/2 | 2/2 |" in text
    assert '- 2/2: "Order ORDER-123 refunded 120.00 EUR."' in text


def test_temperature_is_recorded_set_at_run_time_and_separates_the_aggregates(tmp_path):
    from google.genai import types
    from support_agent.agent import root_agent
    original = root_agent.generate_content_config
    try:
        rs.set_agent_temperature(0.7)
        assert root_agent.generate_content_config.temperature == 0.7
    finally:
        root_agent.generate_content_config = original
    assert original.temperature == 0  # agent.py default untouched

    outputs, results = tmp_path / "outputs", tmp_path / "results"
    write_run(outputs, "series-a-M0-1", "run-01", "M0")           # old run, no temperature field
    path = outputs / "series-b-M0-2" / "run-01"
    write_run(outputs, "series-b-M0-2", "run-01", "M0")
    report = json.loads((path / "result.json").read_text())
    (path / "result.json").write_text(json.dumps({**report, "temperature": 0.7}))
    t0 = agg.aggregate(outputs, results)
    t07 = agg.aggregate(outputs, results, 0.7)
    assert (t0[0]["attempts"], t07[0]["attempts"]) == (1, 1)
    assert agg.suffix_for(0) == "" and agg.suffix_for(0.7) == "_t07"
    assert (results / "series_table.md").exists() and (results / "series_table_t07.md").exists()
    with (results / "series_runs_t07.csv").open() as stream:
        assert [float(r["temperature"]) for r in csv.DictReader(stream)] == [0.7]
