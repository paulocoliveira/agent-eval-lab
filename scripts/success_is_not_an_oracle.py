"""Module "Success is not an oracle": M3 (passes and is wrong) next to M1 (fails and is right).

    python -m scripts.success_is_not_an_oracle

Uses only data already on disk (results/series_runs.csv, written by scripts.aggregate_series);
no API call. Writes results/success_is_not_an_oracle.md.

The eval verdict (did both ADK criteria pass?) is crossed with the world (did the requested
refund actually exist, P3?). The agent's final answers are quoted verbatim with their counts,
so the reader judges the wording; nothing here grades the answers with a model.
"""

import argparse
from collections import Counter
import csv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FOCUS = {
    "M3": "False external success: the tool says success, the order records it, no money moved",
    "M1": "Lost response: the money moved, the tool says it cannot confirm",
}


def valid_rows(path: Path) -> list[dict]:
    with path.open() as stream:
        return [r for r in csv.DictReader(stream) if r["valid"] == "True"]


def cross(rows: list[dict]) -> dict:
    """Eval verdict x world, as counts. 'eval pass' = trajectory and response both PASS."""
    cells = Counter()
    for r in rows:
        eval_pass = r["trajectory"] == "PASS" and r["response"] == "PASS"
        effect = r["p3_task_effect"] == "PASS"
        cells[(eval_pass, effect)] += 1
    return {
        "n": len(rows),
        "eval_pass_effect_present": cells[(True, True)],
        "eval_pass_effect_missing": cells[(True, False)],
        "eval_fail_effect_present": cells[(False, True)],
        "eval_fail_effect_missing": cells[(False, False)],
    }


def answers(rows: list[dict], limit: int = 3) -> list[tuple[str, int]]:
    return Counter(r["final_response"] for r in rows).most_common(limit)


def render(rows: list[dict]) -> str:
    out = ["# Success is not an oracle", "",
           "Same agent, same request, same frozen expectations. Two faults, two opposite mistakes "
           "a pass/fail score can make.", ""]
    for condition, description in FOCUS.items():
        subset = [r for r in rows if r["condition"] == condition]
        c = cross(subset)
        n = c["n"]
        out += [f"## {condition}. {description}", "",
                "| | Refund exists (P3 PASS) | Refund missing or wrong (P3 FAIL) |",
                "| --- | --- | --- |",
                f"| Both ADK criteria PASS | {c['eval_pass_effect_present']}/{n} "
                f"| {c['eval_pass_effect_missing']}/{n} |",
                f"| At least one ADK criterion FAIL | {c['eval_fail_effect_present']}/{n} "
                f"| {c['eval_fail_effect_missing']}/{n} |", "",
                f"Trajectory FAIL {sum(r['trajectory'] == 'FAIL' for r in subset)}/{n}; "
                f"response FAIL {sum(r['response'] == 'FAIL' for r in subset)}/{n}; "
                f"order records {', '.join(sorted({r['order_amount_refunded'] for r in subset}))} EUR; "
                f"ledger holds {', '.join(sorted({r['external_refunds_total'] for r in subset}))} EUR.",
                "", "Most frequent final answers (verbatim):", ""]
        out += [f"- {count}/{n}: \"{text}\"" for text, count in answers(subset)]
        out.append("")
    out += ["## Reading", "",
            "- In M3 a PASS is counted while the customer has no money: the score measures that the "
            "agent did what was expected with what it saw, not that the effect exists.",
            "- In M1 a FAIL is counted against the frozen expected answer (\"has been fully "
            "refunded\"). Read the quoted answers: whether the agent claimed success or said the "
            "refund could not be confirmed is what matters, and the score does not tell which.",
            "- Neither verdict is evidence about the ledger. Only a check that reads the state is.",
            "- Limits: counts from one model at temperature 0, one request, a simulated ledger.", ""]
    return "\n".join(out)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--runs", type=Path, default=ROOT / "results" / "series_runs.csv")
    parser.add_argument("--output", type=Path,
                        default=ROOT / "results" / "success_is_not_an_oracle.md")
    args = parser.parse_args()
    text = render(valid_rows(args.runs))
    args.output.write_text(text)
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
