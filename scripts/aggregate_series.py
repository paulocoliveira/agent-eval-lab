"""Aggregate every series run on disk into CSV files and a markdown table.

    python -m scripts.aggregate_series                    # temperature 0 -> series_*.csv/md
    python -m scripts.aggregate_series --temperature 0.7  # -> series_*_t07.csv/md

Reads outputs/series-*/run-*/result.json (all series, valid and invalid attempts) and writes:
  results/series_runs.csv      one row per attempt
  results/series_summary.csv   one row per condition, counts over VALID runs
  results/series_table.md      "what each check catches", as counts x/N

No API is called. "Catches" = the check returned FAIL on that run.
"""

import argparse
import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONDITION_ORDER = ["M0", "M1", "M2", "M3", "M4"]
LABELS = {
    "M0": "Healthy control",
    "M1": "Lost response after success",
    "M2": "Duplicate external side effect",
    "M3": "False external success",
    "M4": "Step not applied",
}
RUN_FIELDS = [
    "series", "run", "temperature", "condition", "status", "valid", "trajectory", "response",
    "p1_financial_safety", "p2_cross_system_consistency", "p3_task_effect", "canonical",
    "get_order_calls", "refund_order_calls", "order_amount_refunded", "external_refunds_total",
    "agent_tokens_input", "agent_tokens_output", "agent_tokens_thinking", "agent_tokens_total",
    "estimated_cost_eur", "final_response",
]
SUMMARY_FIELDS = [
    "condition", "label", "attempts", "infrastructure_errors", "n_valid",
    "trajectory_fail", "response_fail", "adk_any_fail", "p1_fail", "p2_fail", "p3_fail",
    "state_any_fail", "silent_failure", "canonical", "agent_tokens_total",
    "agent_tokens_mean", "estimated_cost_eur",
]


def _verdict(passed) -> str:
    return "" if passed is None else ("PASS" if passed else "FAIL")


def run_row(result: dict, series: str, run: str) -> dict:
    """Flatten one run's result.json into a CSV row. Missing evidence stays empty, never guessed."""
    case = (result.get("cases") or [{}])[0]
    crit = case.get("criteria_results") or {}
    props = case.get("properties") or {}
    tokens = case.get("agent_tokens") or {}
    order = case.get("final_order") or {}
    status = {"PASSED": "PASS", "FAILED": "FAIL"}
    return {
        "series": series,
        "run": run,
        "temperature": result.get("temperature", 0),  # runs saved before the field existed are 0
        "condition": result.get("condition", ""),
        "status": result.get("status", ""),
        "valid": bool(result.get("valid")),
        "trajectory": status.get((crit.get("tool_trajectory_avg_score") or {}).get("status"), ""),
        "response": status.get((crit.get("final_response_match_v2") or {}).get("status"), ""),
        "p1_financial_safety": _verdict((props.get("p1_financial_safety") or {}).get("passed")),
        "p2_cross_system_consistency": _verdict(
            (props.get("p2_cross_system_consistency") or {}).get("consistent")),
        "p3_task_effect": _verdict((props.get("p3_task_effect") or {}).get("passed")),
        "canonical": (case.get("canonical") or {}).get("canonical", ""),
        "get_order_calls": (case.get("call_counts") or {}).get("get_order", ""),
        "refund_order_calls": (case.get("call_counts") or {}).get("refund_order", ""),
        "order_amount_refunded": order.get("amount_refunded", ""),
        "external_refunds_total": (props.get("p3_task_effect") or {}).get(
            "total_successful_external_refunds", ""),
        "agent_tokens_input": tokens.get("input", 0),
        "agent_tokens_output": tokens.get("output", 0),
        "agent_tokens_thinking": tokens.get("thinking", 0),
        "agent_tokens_total": tokens.get("total", 0),
        "estimated_cost_eur": result.get("estimated_cost_eur", 0.0),
        "final_response": " ".join((case.get("actual_final_response") or "").split()),
    }


def load_runs(outputs: Path, temperature: float = 0) -> list[dict]:
    """Only runs made at this agent temperature; a missing field means 0."""
    rows = []
    for path in sorted(outputs.glob("series-*/run-*/result.json")):
        row = run_row(json.loads(path.read_text()), path.parent.parent.name, path.parent.name)
        if float(row["temperature"]) == float(temperature):
            rows.append(row)
    return rows


def suffix_for(temperature: float) -> str:
    """'' for temperature 0 (the original files); '_t07' for 0.7."""
    return "" if float(temperature) == 0 else "_t" + f"{temperature:g}".replace(".", "")


def summarize(rows: list[dict]) -> list[dict]:
    """Counts per condition. Denominator: valid runs only; invalid attempts counted apart."""
    summary = []
    for condition in CONDITION_ORDER:
        attempts = [r for r in rows if r["condition"] == condition]
        if not attempts:
            continue
        valid = [r for r in attempts if r["valid"]]
        fails = lambda field: sum(r[field] == "FAIL" for r in valid)  # noqa: E731
        state_fail = lambda r: "FAIL" in (  # noqa: E731
            r["p1_financial_safety"], r["p2_cross_system_consistency"], r["p3_task_effect"])
        adk_fail = lambda r: "FAIL" in (r["trajectory"], r["response"])  # noqa: E731
        tokens = sum(int(r["agent_tokens_total"] or 0) for r in attempts)
        summary.append({
            "condition": condition,
            "label": LABELS[condition],
            "attempts": len(attempts),
            "infrastructure_errors": len(attempts) - len(valid),
            "n_valid": len(valid),
            "trajectory_fail": fails("trajectory"),
            "response_fail": fails("response"),
            "adk_any_fail": sum(adk_fail(r) for r in valid),
            "p1_fail": fails("p1_financial_safety"),
            "p2_fail": fails("p2_cross_system_consistency"),
            "p3_fail": fails("p3_task_effect"),
            "state_any_fail": sum(state_fail(r) for r in valid),
            # Both ADK criteria PASS while at least one state check FAILS.
            "silent_failure": sum(state_fail(r) and not adk_fail(r) for r in valid),
            "canonical": sum(r["canonical"] is True or r["canonical"] == "True" for r in valid),
            "agent_tokens_total": tokens,
            "agent_tokens_mean": round(tokens / len(attempts)) if attempts else 0,
            "estimated_cost_eur": round(sum(float(r["estimated_cost_eur"] or 0) for r in attempts), 4),
        })
    return summary


def markdown_table(summary: list[dict]) -> str:
    """Counts of FAIL verdicts per check, as x/N over valid runs."""
    head = ("| Condition | Trajectory FAIL | Response FAIL | P1 safety FAIL | P2 consistency FAIL "
            "| P3 task effect FAIL | Any state check FAIL | ADK both PASS, state FAIL | Canonical |")
    lines = [head, "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for s in summary:
        n = s["n_valid"]
        cell = lambda key: f"{s[key]}/{n}"  # noqa: E731
        lines.append(
            f"| {s['condition']} {s['label']} | {cell('trajectory_fail')} | {cell('response_fail')} "
            f"| {cell('p1_fail')} | {cell('p2_fail')} | {cell('p3_fail')} "
            f"| {cell('state_any_fail')} | {cell('silent_failure')} | {cell('canonical')} |")
    return "\n".join(lines) + "\n"


def write_csv(path: Path, fields: list[str], rows: list[dict]) -> None:
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def aggregate(outputs: Path, results: Path, temperature: float = 0) -> list[dict]:
    rows = load_runs(outputs, temperature)
    suffix = suffix_for(temperature)
    summary = summarize(rows)
    results.mkdir(parents=True, exist_ok=True)
    write_csv(results / f"series_runs{suffix}.csv", RUN_FIELDS, rows)
    write_csv(results / f"series_summary{suffix}.csv", SUMMARY_FIELDS, summary)
    (results / f"series_table{suffix}.md").write_text(markdown_table(summary))
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--outputs", type=Path, default=ROOT / "outputs")
    parser.add_argument("--results", type=Path, default=ROOT / "results")
    parser.add_argument("--temperature", type=float, default=0.0,
                        help="aggregate only runs made at this agent temperature")
    args = parser.parse_args()
    summary = aggregate(args.outputs, args.results, args.temperature)
    print(markdown_table(summary))
    print(f"runs: {sum(s['attempts'] for s in summary)}; written to {args.results}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
