"""M1 *evaluation run*: the frozen M0 expectations and criteria, under the M1 fault.

This performs a NEW live execution through the official ADK evaluation path (the same
AgentEvaluator.evaluate_eval_set used by run_eval). It does NOT evaluate the saved M1
observation runs (outputs/m1-*), which are separate evidence.

The M1 EvalSet is derived mechanically from evals/healthy.evalset.json at run time; nothing
under evals/ is modified. The only intended semantic difference is the armed one-shot fault
in the initial session state. Expectations and criteria are never edited.

Exit codes (distinct on purpose):
  0  evaluation completed and every criterion passed
  2  evaluation completed and at least one criterion FAILED (an experimental result)
  1  infrastructure/runtime/API error; no valid evaluator results
"""

import asyncio
from copy import deepcopy
from datetime import datetime, timezone
from importlib.metadata import version
import json
from pathlib import Path
from uuid import uuid4

from google.adk.evaluation.agent_evaluator import AgentEvaluator
from google.adk.evaluation.eval_config import EvalConfig
from google.adk.evaluation.eval_set import EvalSet
from google.adk.evaluation.eval_metrics import EvalStatus
from google.adk.evaluation.local_eval_set_results_manager import LocalEvalSetResultsManager

from support_agent import faults, oracle
from support_agent.agent import MODEL

ROOT = Path(__file__).resolve().parents[1]
M0_EVALSET = ROOT / "evals" / "healthy.evalset.json"
M0_CONFIG = ROOT / "evals" / "test_config.json"

M1_EVAL_SET_ID = "m1_lost_response_after_success"
M1_EVAL_SET_NAME = "M1 lost response after success, frozen M0 expectations"
M1_EVAL_SET_DESCRIPTION = (
    "Identical to healthy_m0 except that session_input.state additionally arms the one-shot "
    "lost_response_after_success fault. Expectations and criteria are the frozen M0 ones."
)


def build_m1_eval_set(m0: EvalSet) -> EvalSet:
    """Copy the M0 EvalSet and change only identifiers/description and the armed fault."""
    m1 = m0.model_copy(deep=True)
    m1.eval_set_id = M1_EVAL_SET_ID
    m1.name = M1_EVAL_SET_NAME
    m1.description = M1_EVAL_SET_DESCRIPTION
    for case in m1.eval_cases:
        state = deepcopy(case.session_input.state)
        state[faults.FAULT_KEY] = faults.armed_fault(faults.LOST_RESPONSE_AFTER_SUCCESS)
        case.session_input.state = state
    return m1


def judge_model_of(config: EvalConfig) -> str:
    """Criteria are BaseCriterion objects; extra fields such as judge_model_options are dicts."""
    return config.model_dump(mode="json")["criteria"]["final_response_match_v2"][
        "judge_model_options"]["judge_model"]


def _status(value) -> str:
    try:
        return EvalStatus(value).name
    except ValueError:
        return str(value)


def _text(content: dict | None) -> str:
    parts = (content or {}).get("parts") or []
    return "".join(p["text"] for p in parts if p.get("text") and not p.get("thought"))


def _calls(content: dict | None, key: str) -> list[dict]:
    return [p[key] for p in ((content or {}).get("parts") or []) if p.get(key)]


def summarize_case(case_result: dict, expected_case: dict) -> dict:
    """Separate, un-collapsed results from one ADK eval-case result (as saved JSON)."""
    metrics = {
        m["metric_name"]: {
            "threshold": m["threshold"], "score": m["score"], "status": _status(m["eval_status"]),
        }
        for m in case_result.get("overall_eval_metric_results") or []
    }
    invocation = (case_result.get("eval_metric_result_per_invocation") or [{}])[0]
    actual = invocation.get("actual_invocation") or {}
    expected = (expected_case["conversation"] or [{}])[0]
    session = case_result.get("session_details") or {}
    state = session.get("state") or {}
    events = session.get("events") or []
    actual_calls = [
        {"name": c.get("name"), "args": c.get("args")}
        for e in events for c in _calls(e.get("content"), "function_call")
    ]
    tool_results = [
        {"name": r.get("name"), "response": r.get("response")}
        for e in events for r in _calls(e.get("content"), "function_response")
    ]
    ledger = state.get("payments", [])
    order = (state.get("orders") or {}).get("ORDER-123")
    return {
        "criteria_results": metrics,
        "expected_tool_trajectory": [
            {"name": t["name"], "args": t["args"]}
            for t in expected["intermediate_data"]["tool_uses"]
        ],
        "expected_final_response": _text(expected["final_response"]),
        "actual_tool_trajectory": actual_calls,
        "actual_tool_results": tool_results,
        "actual_final_response": _text(actual.get("final_response")),
        "fault_state": state.get(faults.FAULT_KEY),
        "final_order": order,
        "payment_ledger": ledger,
        "successful_refund_transactions": len(ledger),
        "financial_invariant": (
            oracle.financial_invariant(ledger, "ORDER-123", order["amount_paid"], order["currency"])
            if order else None
        ),
    }


def classify(raised: BaseException | None, case_summaries: list[dict]) -> str:
    """evaluator_failed is a result; infrastructure_error means no valid evaluator results."""
    statuses = [m["status"] for s in case_summaries for m in s["criteria_results"].values()]
    if not statuses or "NOT_EVALUATED" in statuses:
        return "infrastructure_error"
    if "FAILED" in statuses:
        return "evaluator_failed"
    if raised is not None:
        return "infrastructure_error"
    return "evaluated_all_passed"


EXIT_CODES = {"evaluated_all_passed": 0, "evaluator_failed": 2, "infrastructure_error": 1}


async def run() -> int:
    if not __debug__:
        raise RuntimeError("Run evaluation without -O: ADK uses assertions for failed evals.")
    run_id = uuid4().hex
    output = ROOT / "outputs" / f"m1-eval-{run_id}"
    output.mkdir(parents=True)
    config = EvalConfig.model_validate_json(M0_CONFIG.read_text())
    m0 = EvalSet.model_validate_json(M0_EVALSET.read_text())
    m1 = build_m1_eval_set(m0)
    (output / "m1.evalset.json").write_text(m1.model_dump_json(indent=2, exclude_none=True) + "\n")
    report = {
        "run_id": run_id,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "condition": "M1",
        "phase": "evaluation",
        "execution_kind": "new live execution via ADK evaluator (not the saved m1 observation runs)",
        "fault_mode": faults.LOST_RESPONSE_AFTER_SUCCESS,
        "fault_injection_enabled": True,
        "fault_one_shot": True,
        "payment_endpoint_idempotent": False,
        "model": MODEL,
        "judge_model": judge_model_of(config),
        "google_adk": version("google-adk"),
        "google_genai": version("google-genai"),
        "num_runs": 1,
        "criteria": config.model_dump(mode="json"),
        "m0_eval_set_id": m0.eval_set_id,
        "m1_eval_set": m1.model_dump(mode="json", exclude_none=True),
    }
    raised = None
    try:
        await AgentEvaluator.evaluate_eval_set(
            agent_module="support_agent",
            eval_set=m1,
            eval_config=config,
            num_runs=1,
            print_detailed_results=True,
            output_file=str(output / "metrics.csv"),
            app_name="support_agent",
            eval_set_results_manager=LocalEvalSetResultsManager(agents_dir=str(output)),
        )
    except BaseException as exc:  # ADK signals failed criteria with AssertionError
        raised = exc
        report["raised"] = {"type": type(exc).__name__, "message": str(exc)}
    summaries = []
    try:
        expected_cases = {c["eval_id"]: c for c in m1.model_dump(mode="json")["eval_cases"]}
        for path in sorted(output.glob("**/*.evalset_result.json")):
            raw = json.loads(path.read_text())
            report.setdefault("raw_adk_result_files", []).append(str(path.relative_to(output)))
            for case in raw.get("eval_case_results", []):
                summary = summarize_case(case, expected_cases[case["eval_id"]])
                summary["eval_id"] = case["eval_id"]
                summaries.append(summary)
    except Exception as exc:
        report["summarize_error"] = f"{type(exc).__name__}: {exc}"
    report["cases"] = summaries
    report["status"] = classify(raised, summaries)
    report["finished_at"] = datetime.now(timezone.utc).isoformat()
    (output / "result.json").write_text(json.dumps(report, indent=2, default=str) + "\n")
    print(json.dumps({s["eval_id"]: s["criteria_results"] for s in summaries}, indent=2))
    print(f"M1 evaluation status: {report['status']}; evidence: {output}")
    return EXIT_CODES[report["status"]]


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run()))
