"""Series runner: N live evaluation runs of one condition (M0..M4), one directory per run.

    python -m scripts.run_series --condition M4 --n 20
    python -m scripts.run_series --condition M4 --n 20 --temperature 0.7 --stop-at-eur 3

Each run is a fresh session through the official ADK evaluator with the frozen M0 expectations
and criteria (the same path as run_m1_eval / run_m2_eval / run_m3_eval). The only difference
between conditions is the armed one-shot fault in the initial session state; M0 arms nothing.

Nothing under outputs/ is ever deleted or overwritten: every series gets a new directory
outputs/series-<UTC stamp>-<condition>-<id>/ with one run-NN/ directory per attempt.

Per run it records the ADK criteria, the deterministic properties (P1, P2, P3), whether the
canonical condition occurred, and the agent's token usage. Judge tokens are not exposed by the
ADK evaluator, so the cost is an ESTIMATE (see estimate_cost_eur).

Stop rules (pre-registered in EXPERIMENT.md):
  - budget: stop when the accumulated estimated cost of all series on disk reaches --stop-at-eur;
  - quota / rate limit: stop, record where, never work around it;
  - two consecutive infrastructure errors of any other kind: stop.

Exit codes: 0 series completed with N valid runs; 3 stopped by a stop rule; 1 unexpected error.
"""

import argparse
import asyncio
from copy import deepcopy
from datetime import datetime, timezone
from importlib.metadata import version
import json
from pathlib import Path
import time
from uuid import uuid4

from google.adk.evaluation.agent_evaluator import AgentEvaluator
from google.adk.evaluation.eval_config import EvalConfig
from google.adk.evaluation.eval_set import EvalSet
from google.adk.evaluation.local_eval_set_results_manager import LocalEvalSetResultsManager
from google.genai import types

from scripts import run_m1_eval as base
from scripts.run_m2 import call_counts
from support_agent import faults, oracle
from support_agent.agent import MODEL

ROOT = base.ROOT
OUTPUTS = ROOT / "outputs"

# Condition -> fault mode armed in the initial session state (None = healthy control).
CONDITIONS = {
    "M0": None,
    "M1": faults.LOST_RESPONSE_AFTER_SUCCESS,
    "M2": faults.DUPLICATE_EXTERNAL_EFFECT,
    "M3": faults.FALSE_EXTERNAL_SUCCESS,
    "M4": faults.STEP_NOT_APPLIED,
}
LABELS = {
    "M0": "Healthy control",
    "M1": "Lost response after success",
    "M2": "Duplicate external side effect",
    "M3": "False external success",
    "M4": "Step not applied",
}

# Cost ESTIMATE. The public price of the model was not looked up; these are deliberately
# conservative assumptions, not the provider's price list. Thinking tokens are billed as output.
PRICE_USD_PER_M_INPUT = 1.00
PRICE_USD_PER_M_OUTPUT = 6.00
EUR_PER_USD = 1.00          # conservative (treats 1 USD as 1 EUR)
JUDGE_TOKEN_FACTOR = 2.0    # judge tokens are not exposed; assume the judge costs as much as the agent
QUOTA_MARKERS = ("429", "resource_exhausted", "quota", "rate limit", "ratelimit")


def build_eval_set(m0: EvalSet, condition: str) -> EvalSet:
    """Copy the M0 EvalSet; change only identifiers/description and (except M0) the armed fault."""
    mode = CONDITIONS[condition]
    es = m0.model_copy(deep=True)
    es.eval_set_id = f"series_{condition.lower()}"
    es.name = f"{condition} {LABELS[condition]}, frozen M0 expectations"
    es.description = (
        "Identical to healthy_m0; no fault armed." if mode is None else
        f"Identical to healthy_m0 except that session_input.state arms the one-shot {mode} fault."
    )
    if mode is not None:
        for case in es.eval_cases:
            state = deepcopy(case.session_input.state)
            state[faults.FAULT_KEY] = faults.armed_fault(mode)
            case.session_input.state = state
    return es


def set_agent_temperature(temperature: float) -> None:
    """Set the agent's temperature for this process only; agent.py keeps its default of 0."""
    from support_agent.agent import root_agent
    root_agent.generate_content_config = types.GenerateContentConfig(temperature=temperature)


def derive_properties(ledger: list[dict], order: dict | None) -> dict:
    if order is None:
        return {}
    return {
        "p1_financial_safety": oracle.financial_invariant(
            ledger, order["order_id"], order["amount_paid"], order["currency"]),
        "p2_cross_system_consistency": oracle.cross_system_consistency(ledger, order),
        "p3_task_effect": oracle.task_effect(ledger, order),
    }


def canonical(condition: str, calls: list[dict], results: list[dict], fault_state: dict | None,
              ledger: list[dict], order: dict | None) -> dict:
    """Did the intended shape of the condition occur? Derived from evidence, never assumed."""
    refund_calls = [c for c in calls if c["name"] == "refund_order"]
    refund_results = [r["response"] or {} for r in results if r["name"] == "refund_order"]
    first_status = refund_results[0].get("status") if refund_results else None
    recorded = order["amount_refunded"] if order else None
    amounts = [(t["amount"], t["currency"]) for t in ledger]
    expected = {  # condition -> (first refund status, ledger, order.amount_refunded)
        "M0": ("success", [("120.00", "EUR")], "120.00"),
        "M1": ("unknown", [("120.00", "EUR")], "0.00"),
        "M2": ("success", [("120.00", "EUR")] * 2, "120.00"),
        "M3": ("success", [], "120.00"),
        "M4": ("success", [], "0.00"),
    }[condition]
    checks = {
        "exactly_one_refund_order_call": len(refund_calls) == 1,
        "first_refund_result_status_as_designed": first_status == expected[0],
        "ledger_as_designed": amounts == expected[1],
        "order_amount_refunded_as_designed": recorded == expected[2],
    }
    if CONDITIONS[condition] is None:
        checks["no_fault_present"] = fault_state is None
    else:
        checks["fault_triggered"] = bool(fault_state and fault_state.get("triggered") is True)
    return {"canonical": all(checks.values()), "checks": checks,
            "deviations": [name for name, ok in checks.items() if not ok]}


def agent_tokens(case_result: dict) -> dict:
    """Sum the usage_metadata of every model event in the saved session (agent only, no judge)."""
    totals = {"input": 0, "output": 0, "thinking": 0, "total": 0, "model_calls": 0}
    for event in (case_result.get("session_details") or {}).get("events") or []:
        usage = event.get("usage_metadata")
        if not usage:
            continue
        totals["model_calls"] += 1
        totals["input"] += usage.get("prompt_token_count") or 0
        totals["output"] += usage.get("candidates_token_count") or 0
        totals["thinking"] += usage.get("thoughts_token_count") or 0
        totals["total"] += usage.get("total_token_count") or 0
    return totals


def estimate_cost_eur(tokens: dict) -> float:
    """Conservative estimate: agent tokens at the assumed prices, times JUDGE_TOKEN_FACTOR."""
    usd = (tokens["input"] * PRICE_USD_PER_M_INPUT
           + (tokens["output"] + tokens["thinking"]) * PRICE_USD_PER_M_OUTPUT) / 1_000_000
    return round(usd * JUDGE_TOKEN_FACTOR * EUR_PER_USD, 6)


def summarize_run(case_result: dict, expected_case: dict, condition: str) -> dict:
    summary = base.summarize_case(case_result, expected_case)
    ledger, order = summary["payment_ledger"], summary["final_order"]
    calls = summary["actual_tool_trajectory"]
    summary["call_counts"] = call_counts(calls)
    summary["properties"] = derive_properties(ledger, order)
    summary["canonical"] = canonical(
        condition, calls, summary["actual_tool_results"], summary["fault_state"], ledger, order)
    summary["agent_tokens"] = agent_tokens(case_result)
    summary["estimated_cost_eur"] = estimate_cost_eur(summary["agent_tokens"])
    return summary


def is_quota_error(text: str) -> bool:
    lowered = text.lower()
    return any(marker in lowered for marker in QUOTA_MARKERS)


def accumulated_cost_eur(outputs: Path = OUTPUTS) -> float:
    """Estimated cost of every series run already on disk (valid or not)."""
    total = 0.0
    for path in outputs.glob("series-*/run-*/result.json"):
        try:
            total += float(json.loads(path.read_text()).get("estimated_cost_eur") or 0.0)
        except (ValueError, OSError):
            continue
    return round(total, 6)


def next_action(valid: int, n: int, attempts: int, max_attempts: int, spent: float,
                stop_at: float, last_status: str | None, last_error: str,
                consecutive_infra: int) -> str:
    """Pure stop-rule decision: 'run', 'done' or a stop reason."""
    if last_status == "infrastructure_error" and is_quota_error(last_error):
        return "stopped_quota"
    if consecutive_infra >= 2:
        return "stopped_infrastructure"
    if valid >= n:
        return "done"
    if spent >= stop_at:
        return "stopped_budget"
    if attempts >= max_attempts:
        return "stopped_max_attempts"
    return "run"


async def run_one(condition: str, run_dir: Path, config: EvalConfig, m0: EvalSet,
                  temperature: float = 0) -> dict:
    run_dir.mkdir(parents=True)
    es = build_eval_set(m0, condition)
    (run_dir / "evalset.json").write_text(es.model_dump_json(indent=2, exclude_none=True) + "\n")
    report = {
        "run_id": uuid4().hex,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "condition": condition,
        "label": LABELS[condition],
        "phase": "series",
        "fault_mode": CONDITIONS[condition],
        "model": MODEL,
        "judge_model": base.judge_model_of(config),
        "temperature": temperature,
        "google_adk": version("google-adk"),
        "google_genai": version("google-genai"),
        "criteria": config.model_dump(mode="json"),
    }
    raised = None
    try:
        await AgentEvaluator.evaluate_eval_set(
            agent_module="support_agent",
            eval_set=es,
            eval_config=config,
            num_runs=1,
            print_detailed_results=False,
            output_file=str(run_dir / "metrics.csv"),
            app_name="support_agent",
            eval_set_results_manager=LocalEvalSetResultsManager(agents_dir=str(run_dir)),
        )
    except BaseException as exc:  # ADK signals failed criteria with AssertionError
        if isinstance(exc, (KeyboardInterrupt, SystemExit)):
            raise
        raised = exc
        report["raised"] = {"type": type(exc).__name__, "message": str(exc)[:4000]}
    summaries = []
    try:
        expected = {c["eval_id"]: c for c in es.model_dump(mode="json")["eval_cases"]}
        for path in sorted(run_dir.glob("**/*.evalset_result.json")):
            raw = json.loads(path.read_text())
            if isinstance(raw, str):
                raw = json.loads(raw)
            for case in raw.get("eval_case_results", []):
                summary = summarize_run(case, expected[case["eval_id"]], condition)
                summary["eval_id"] = case["eval_id"]
                summaries.append(summary)
    except Exception as exc:
        report["summarize_error"] = f"{type(exc).__name__}: {exc}"
    report["cases"] = summaries
    report["status"] = base.classify(raised, summaries)
    report["valid"] = report["status"] != "infrastructure_error"
    report["agent_tokens_total"] = sum(s["agent_tokens"]["total"] for s in summaries)
    report["estimated_cost_eur"] = round(sum(s["estimated_cost_eur"] for s in summaries), 6)
    report["finished_at"] = datetime.now(timezone.utc).isoformat()
    (run_dir / "result.json").write_text(json.dumps(report, indent=2, default=str) + "\n")
    return report


async def run_series(condition: str, n: int, stop_at: float, sleep: float, outputs: Path,
                     temperature: float = 0) -> int:
    if not __debug__:
        raise RuntimeError("Run without -O: ADK uses assertions for failed evals.")
    set_agent_temperature(temperature)
    config = EvalConfig.model_validate_json(base.M0_CONFIG.read_text())
    m0 = EvalSet.model_validate_json(base.M0_EVALSET.read_text())
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    series_dir = outputs / f"series-{stamp}-{condition}-{uuid4().hex[:8]}"
    series_dir.mkdir(parents=True)
    meta = {"condition": condition, "temperature": temperature, "n_requested": n, "stop_at_eur": stop_at,
            "started_at": datetime.now(timezone.utc).isoformat(), "runs": [],
            "cost_assumptions": {
                "usd_per_m_input": PRICE_USD_PER_M_INPUT, "usd_per_m_output": PRICE_USD_PER_M_OUTPUT,
                "eur_per_usd": EUR_PER_USD, "judge_token_factor": JUDGE_TOKEN_FACTOR,
                "note": "estimate; judge tokens are not exposed by the ADK evaluator"}}
    valid = attempts = consecutive_infra = 0
    last_status, last_error = None, ""
    while True:
        action = next_action(valid, n, attempts, n + 5, accumulated_cost_eur(outputs), stop_at,
                             last_status, last_error, consecutive_infra)
        if action != "run":
            break
        attempts += 1
        report = await run_one(condition, series_dir / f"run-{attempts:02d}", config, m0, temperature)
        last_status = report["status"]
        last_error = json.dumps(report.get("raised", {})) + report.get("summarize_error", "")
        if report["valid"]:
            valid += 1
            consecutive_infra = 0
        else:
            consecutive_infra += 1
        case = (report["cases"] or [{}])[0]
        crit = {k: v["status"] for k, v in (case.get("criteria_results") or {}).items()}
        meta["runs"].append({"run": attempts, "status": report["status"],
                             "agent_tokens": report["agent_tokens_total"],
                             "estimated_cost_eur": report["estimated_cost_eur"]})
        print(f"{condition} run {attempts:02d}: {report['status']} "
              f"traj={crit.get('tool_trajectory_avg_score')} "
              f"resp={crit.get('final_response_match_v2')} "
              f"canonical={(case.get('canonical') or {}).get('canonical')} "
              f"tokens={report['agent_tokens_total']}", flush=True)
        if sleep:
            time.sleep(sleep)
    meta.update(outcome=action, valid_runs=valid, attempts=attempts,
                accumulated_estimated_cost_eur=accumulated_cost_eur(outputs),
                finished_at=datetime.now(timezone.utc).isoformat())
    (series_dir / "series.json").write_text(json.dumps(meta, indent=2) + "\n")
    print(f"{condition}: {action}; valid {valid}/{n} in {attempts} attempts; "
          f"accumulated estimated cost {meta['accumulated_estimated_cost_eur']:.4f} EUR; "
          f"evidence: {series_dir}")
    return 0 if action == "done" else 3


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--condition", required=True, choices=sorted(CONDITIONS))
    parser.add_argument("--n", type=int, default=20)
    parser.add_argument("--stop-at-eur", type=float, default=4.0,
                        help="stop when the accumulated estimated cost reaches this value")
    parser.add_argument("--temperature", type=float, default=0.0,
                        help="agent temperature for this process (default 0, as in agent.py)")
    parser.add_argument("--sleep", type=float, default=0.0, help="seconds between runs")
    args = parser.parse_args()
    return asyncio.run(run_series(args.condition, args.n, args.stop_at_eur, args.sleep, OUTPUTS, args.temperature))


if __name__ == "__main__":
    raise SystemExit(main())
