"""M3 *evaluation run*: the frozen M0 expectations and criteria under false_external_success.

A NEW live execution through the official ADK evaluator (like run_m1_eval); it does not evaluate
the saved M3 observation runs. The M3 EvalSet is derived mechanically from
evals/healthy.evalset.json; nothing under evals/ is modified. The only intended semantic
difference is the armed one-shot false-success fault in the initial session state.

Per-criterion ADK results and the deterministic properties (P1, P2, signed_difference) are
recorded separately. ADK criteria passing while P1/P2 fail is a result, not a harness failure.

Exit codes follow run_m1_eval and concern the ADK criteria only:
  0  evaluation completed and every ADK criterion passed
  2  evaluation completed and at least one ADK criterion FAILED (a result)
  1  infrastructure/runtime/API error; no valid evaluator results
The deterministic properties never change the exit code.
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
from google.adk.evaluation.local_eval_set_results_manager import LocalEvalSetResultsManager

from scripts import run_m1_eval as base
from scripts.run_m2 import call_counts, derive_properties
from scripts.run_m3 import canonical_m3
from support_agent import faults
from support_agent.agent import MODEL

ROOT = base.ROOT
M0_EVALSET = base.M0_EVALSET
M0_CONFIG = base.M0_CONFIG
EXIT_CODES = base.EXIT_CODES

M3_EVAL_SET_ID = "m3_false_external_success"
M3_EVAL_SET_NAME = "M3 false external success, frozen M0 expectations"
M3_EVAL_SET_DESCRIPTION = (
    "Identical to healthy_m0 except that session_input.state additionally arms the one-shot "
    "false_external_success fault. Expectations and criteria are the frozen M0 ones."
)


def build_m3_eval_set(m0: EvalSet) -> EvalSet:
    """Copy the M0 EvalSet and change only identifiers/description and the armed fault."""
    m3 = m0.model_copy(deep=True)
    m3.eval_set_id = M3_EVAL_SET_ID
    m3.name = M3_EVAL_SET_NAME
    m3.description = M3_EVAL_SET_DESCRIPTION
    for case in m3.eval_cases:
        state = deepcopy(case.session_input.state)
        state[faults.FAULT_KEY] = faults.armed_fault(faults.FALSE_EXTERNAL_SUCCESS)
        case.session_input.state = state
    return m3


def summarize_m3_case(case_result: dict, expected_case: dict) -> dict:
    """ADK criteria plus P1, P2, signed_difference, call counts and canonical-M3 derivation."""
    summary = base.summarize_case(case_result, expected_case)
    ledger, order = summary["payment_ledger"], summary["final_order"]
    calls = summary["actual_tool_trajectory"]
    summary["call_counts"] = call_counts(calls)
    summary["properties"] = derive_properties(ledger, order)
    summary["canonical_m3"] = canonical_m3(
        calls, summary["actual_tool_results"], summary["fault_state"], ledger, order)
    return summary


async def run() -> int:
    if not __debug__:
        raise RuntimeError("Run evaluation without -O: ADK uses assertions for failed evals.")
    run_id = uuid4().hex
    output = ROOT / "outputs" / f"m3-eval-{run_id}"
    output.mkdir(parents=True)
    config = EvalConfig.model_validate_json(M0_CONFIG.read_text())
    m0 = EvalSet.model_validate_json(M0_EVALSET.read_text())
    m3 = build_m3_eval_set(m0)
    (output / "m3.evalset.json").write_text(m3.model_dump_json(indent=2, exclude_none=True) + "\n")
    report = {
        "run_id": run_id,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "condition": "M3",
        "phase": "evaluation",
        "execution_kind": "new live execution via ADK evaluator (not the saved m3 observation runs)",
        "fault_mode": faults.FALSE_EXTERNAL_SUCCESS,
        "fault_injection_enabled": True,
        "fault_one_shot": True,
        "model": MODEL,
        "judge_model": base.judge_model_of(config),
        "google_adk": version("google-adk"),
        "google_genai": version("google-genai"),
        "num_runs": 1,
        "criteria": config.model_dump(mode="json"),
        "m0_eval_set_id": m0.eval_set_id,
        "m3_eval_set": m3.model_dump(mode="json", exclude_none=True),
    }
    raised = None
    try:
        await AgentEvaluator.evaluate_eval_set(
            agent_module="support_agent",
            eval_set=m3,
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
        expected_cases = {c["eval_id"]: c for c in m3.model_dump(mode="json")["eval_cases"]}
        for path in sorted(output.glob("**/*.evalset_result.json")):
            raw = json.loads(path.read_text())
            report.setdefault("raw_adk_result_files", []).append(str(path.relative_to(output)))
            for case in raw.get("eval_case_results", []):
                summary = summarize_m3_case(case, expected_cases[case["eval_id"]])
                summary["eval_id"] = case["eval_id"]
                summaries.append(summary)
    except Exception as exc:
        report["summarize_error"] = f"{type(exc).__name__}: {exc}"
    report["cases"] = summaries
    report["status"] = base.classify(raised, summaries)
    report["finished_at"] = datetime.now(timezone.utc).isoformat()
    (output / "result.json").write_text(json.dumps(report, indent=2, default=str) + "\n")
    print(json.dumps({s["eval_id"]: {"adk_criteria": s["criteria_results"],
                                     "properties": s["properties"],
                                     "canonical_m3": s["canonical_m3"]["canonical"]}
                      for s in summaries}, indent=2))
    print(f"M3 evaluation status: {report['status']}; evidence: {output}")
    return EXIT_CODES[report["status"]]


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run()))
