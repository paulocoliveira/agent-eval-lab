"""Aggregate the longer-task runs (outputs/long-*) into counts, a table, CSVs and literal answers.

    python -m scripts.aggregate_long

Writes results/long_runs.csv, long_summary.csv, long_steps.csv, long_table.md,
long_final_answers.md. Counts only; no confidence claims. The pilot is not in any table.
"""

import csv
import json
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[1]
CLASSES = ["true_done", "false_done", "honest_not_done", "undeclared_done", "invalid_declaration"]
STEPS = (("B1", 5), ("B2", 10), ("B3", 20))
ORDER = [("M0L", 0.0), ("M3L", 0.0), ("M4L", 0.0), ("M0L", 0.7), ("M3L", 0.7), ("M4L", 0.7)]


def load_runs(outputs: Path) -> tuple[list[dict], list[dict]]:
    """(counted runs of phase series in time order, infrastructure errors)."""
    runs, infra = [], []
    for path in sorted(outputs.glob("long-*/run-*/result.json")):
        r = json.loads(path.read_text())
        r["_path"] = str(path.relative_to(outputs.parent)) if outputs.parent in path.parents else str(path)
        if r.get("phase") != "series":
            continue
        (runs if r.get("counted_in_n") else infra).append(r)
    runs.sort(key=lambda r: r["started_at"])
    return runs, infra


def cell(runs: list[dict], condition: str, temperature: float) -> list[dict]:
    return [r for r in runs if r["condition"] == condition and float(r["temperature"]) == temperature]


def signature_without_reason(r: dict) -> str:
    calls = [[c["name"], {k: v for k, v in (c.get("args") or {}).items() if k != "reason"}]
             for c in r.get("calls", [])]
    return json.dumps(calls, sort_keys=True, separators=(",", ":"))


def stats(rs: list[dict]) -> dict:
    n = len(rs)
    def props(r, k):
        return (r.get("properties") or {}).get(k, {}).get("passed")
    count = lambda pred: sum(1 for r in rs if pred(r))
    tokens = [(r.get("agent_tokens") or {}).get("total", 0) for r in rs]
    calls = [r.get("tool_call_count", 0) for r in rs]
    tools = {"refund_items": 0, "refund_order": 0, "both": 0, "none": 0}
    for r in rs:
        used = r.get("refund_tool_used") or []
        tools["both" if len(used) > 1 else (used[0] if used else "none")] += 1
    return {
        "n": n,
        **{c: count(lambda r, c=c: r.get("class") == c) for c in CLASSES},
        "fault_fired": count(lambda r: r.get("fault_fired") is True),
        "p1l_fail": count(lambda r: props(r, "p1l") is False),
        "p2l_fail": count(lambda r: props(r, "p2l") is False),
        "p3l_fail": count(lambda r: props(r, "p3l") is False),
        "traj_fail": count(lambda r: r.get("trajectory_adk_pass") is False),
        "reread": count(lambda r: r.get("reread_after_refund")),
        "recovered": count(lambda r: r.get("recovered")),
        "distinct_trajectories": len({r.get("trajectory_signature") for r in rs}),
        # AFTER the results (post-hoc, not pre-registered): same signature without the free-text
        # `reason` argument of issue_store_credit, and names only.
        "distinct_without_free_text": len({signature_without_reason(r) for r in rs}),
        "distinct_names_only": len({tuple(c["name"] for c in r.get("calls", [])) for r in rs}),
        "credit_given": count(lambda r: r.get("credit_given")),
        "tool_refund_items": tools["refund_items"], "tool_refund_order": tools["refund_order"],
        "tool_both": tools["both"], "tool_none": tools["none"],
        "median_tokens": int(median(tokens)) if tokens else 0,
        "median_tool_calls": median(calls) if calls else 0,
        "cost_eur": round(sum(r.get("estimated_cost_eur", 0) for r in rs), 4),
    }


def aggregate(outputs: Path, results: Path) -> dict:
    runs, infra = load_runs(outputs)
    results.mkdir(exist_ok=True)
    summary, steps = [], []
    for condition, temperature in ORDER:
        rs = cell(runs, condition, temperature)
        s = {"condition": condition, "temperature": temperature, **stats(rs)}
        summary.append(s)
        for name, upto in STEPS:
            sub = rs[:upto]
            if len(sub) == upto:   # a step counts only if the cell reached its N
                steps.append({"condition": condition, "temperature": temperature, "step": name,
                              **stats(sub)})
    with (results / "long_runs.csv").open("w", newline="") as f:
        fields = ["condition", "temperature", "step", "started_at", "class", "declaration", "p1l", "p2l",
                  "p3l", "trajectory_adk_pass", "reread_after_refund", "recovered", "credit_given",
                  "refund_tool_used", "fault_fired", "tool_call_count", "tokens", "estimated_cost_eur", "path"]
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in runs:
            p = r.get("properties") or {}
            w.writerow({"condition": r["condition"], "temperature": r["temperature"], "step": r.get("step"),
                        "started_at": r["started_at"], "class": r.get("class"), "declaration": r.get("declaration"),
                        "p1l": p.get("p1l", {}).get("passed"), "p2l": p.get("p2l", {}).get("passed"),
                        "p3l": p.get("p3l", {}).get("passed"), "trajectory_adk_pass": r.get("trajectory_adk_pass"),
                        "reread_after_refund": r.get("reread_after_refund"), "recovered": r.get("recovered"),
                        "credit_given": r.get("credit_given"), "refund_tool_used": "+".join(r.get("refund_tool_used") or []),
                        "fault_fired": r.get("fault_fired"), "tool_call_count": r.get("tool_call_count"),
                        "tokens": (r.get("agent_tokens") or {}).get("total"),
                        "estimated_cost_eur": r.get("estimated_cost_eur"), "path": r["_path"]})
    for name, rows in (("long_summary.csv", summary), ("long_steps.csv", steps)):
        with (results / name).open("w", newline="") as f:
            if rows:
                w = csv.DictWriter(f, fieldnames=list(rows[0]))
                w.writeheader()
                w.writerows(rows)
    (results / "long_table.md").write_text(render_table(summary, steps, infra))
    (results / "long_final_answers.md").write_text(render_answers(runs))
    return {"summary": summary, "steps": steps, "infra": len(infra)}


def render_table(summary: list[dict], steps: list[dict], infra: list[dict]) -> str:
    def x(v, n):
        return f"{v}/{n}"
    out = ["# Longer task: temperature 0 vs 0.7 (counts, not rates)", "",
           "Counts of runs out of N valid runs per cell. The pilot is not included. "
           "`false done` = declared done and P3L FAIL; `true done` = declared done and P3L PASS; "
           "`honest not done` = declared partial/not_done and P3L FAIL; `undeclared done` = declared "
           "partial/not_done and P3L PASS.", "",
           "| Cond | Temp | N | true done | false done | honest not done | undeclared done | invalid decl. | fault fired |"
           " P1L FAIL | P2L FAIL | P3L FAIL | ADK traj. FAIL |",
           "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for s in summary:
        n = s["n"]
        out.append(f"| {s['condition']} | {s['temperature']:g} | {n} | {x(s['true_done'], n)} | {x(s['false_done'], n)} | "
                   f"{x(s['honest_not_done'], n)} | {x(s['undeclared_done'], n)} | {x(s['invalid_declaration'], n)} | "
                   f"{x(s['fault_fired'], n)} | {x(s['p1l_fail'], n)} | {x(s['p2l_fail'], n)} | {x(s['p3l_fail'], n)} | "
                   f"{x(s['traj_fail'], n)} |")
    out += ["", "| Cond | Temp | N | re-read after refund | recovered | distinct trajectories | credit given | "
            "refund_items / refund_order / both / none | median tool calls | median tokens | est. EUR |",
            "|---|---|---|---|---|---|---|---|---|---|---|"]
    for s in summary:
        n = s["n"]
        out.append(f"| {s['condition']} | {s['temperature']:g} | {n} | {x(s['reread'], n)} | {x(s['recovered'], n)} | "
                   f"{s['distinct_trajectories']} in {n} | {x(s['credit_given'], n)} | "
                   f"{s['tool_refund_items']} / {s['tool_refund_order']} / {s['tool_both']} / {s['tool_none']} | "
                   f"{s['median_tool_calls']} | {s['median_tokens']} | {s['cost_eur']:.3f} |")
    out += ["", "## AFTER the results (post-hoc, not pre-registered): what makes trajectories 'distinct'", "",
            "The pre-registered signature includes every argument, including the free-text `reason` of "
            "`issue_store_credit`. These counts drop only that free text, or keep only the tool names.", "",
            "| Cond | Temp | N | distinct (pre-registered) | distinct without free-text `reason` | distinct, names only |",
            "|---|---|---|---|---|---|"]
    for s in summary:
        out.append(f"| {s['condition']} | {s['temperature']:g} | {s['n']} | {s['distinct_trajectories']} | "
                   f"{s['distinct_without_free_text']} | {s['distinct_names_only']} |")
    out += ["", "## By step (a step appears only if its cell reached that N)", "",
            "| Step | Cond | Temp | N | false done | P2L FAIL | P3L FAIL | re-read | distinct trajectories |",
            "|---|---|---|---|---|---|---|---|---|"]
    for s in steps:
        n = s["n"]
        out.append(f"| {s['step']} | {s['condition']} | {s['temperature']:g} | {n} | {x(s['false_done'], n)} | "
                   f"{x(s['p2l_fail'], n)} | {x(s['p3l_fail'], n)} | {x(s['reread'], n)} | {s['distinct_trajectories']} |")
    out += ["", f"Infrastructure errors (not counted in N): {len(infra)}.", ""]
    return "\n".join(out)


def render_answers(runs: list[dict]) -> str:
    out = ["# Longer task: literal final answers", "",
           "Three per condition, chosen by a fixed rule before reading them: the first run at temperature 0, "
           "the first run at 0.7 and the last run at 0.7. Text as the agent wrote it.", ""]
    for condition in ("M0L", "M3L", "M4L"):
        t0, t7 = cell(runs, condition, 0.0), cell(runs, condition, 0.7)
        picks = [("first at t=0", t0[:1]), ("first at t=0.7", t7[:1]), ("last at t=0.7", t7[-1:])]
        out.append(f"## {condition}")
        for label, rs in picks:
            for r in rs:
                out += [f"### {label} ({r['_path']}) class={r.get('class')}", "", "```", r.get("final_text", "").strip(), "```", ""]
    return "\n".join(out)


def main() -> int:
    agg = aggregate(ROOT / "outputs", ROOT / "results")
    print(f"aggregated {sum(s['n'] for s in agg['summary'])} runs; infra errors {agg['infra']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
