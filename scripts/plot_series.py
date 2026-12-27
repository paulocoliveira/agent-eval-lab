"""Slide-ready PNG of the series: how many runs each check flagged, per condition.

    python -m scripts.plot_series

Reads results/series_summary.csv (written by scripts.aggregate_series) and writes
results/series_catch.png. A grid, one hue: darker = more runs flagged; every cell shows the
count x/N, so the figure can be read without the colour. Requires matplotlib (extra "plot").
"""

import argparse
import csv
from pathlib import Path

from scripts.aggregate_series import suffix_for

ROOT = Path(__file__).resolve().parents[1]
COLUMNS = [  # (summary field, column header, group)
    ("trajectory_fail", "Trajectory", "Standard agent evals"),
    ("response_fail", "Final answer", "Standard agent evals"),
    ("p1_fail", "P1 no\nover-refund", "Independent state checks"),
    ("p2_fail", "P2 systems\nagree", "Independent state checks"),
    ("p3_fail", "P3 refund\nexists", "Independent state checks"),
]
RAMP = ["#ffffff", "#cce3fd", "#84b9f3", "#338ced", "#1b64be", "#0e3d7e"]  # one hue, light -> dark
INK, INK_SECONDARY, HAIRLINE = "#191919", "#666666", "#e7e7e7"


def read_summary(path: Path) -> list[dict]:
    with path.open() as stream:
        return list(csv.DictReader(stream))


def grid(summary: list[dict]) -> tuple[list[str], list[list[tuple[int, int]]]]:
    """Row labels and, per row, (fails, n_valid) for each column."""
    labels = [f"{s['condition']}  {s['label']}" for s in summary]
    cells = [[(int(s[field]), int(s["n_valid"])) for field, _, _ in COLUMNS] for s in summary]
    return labels, cells


def plot(summary: list[dict], output: Path, model: str = "gemini-3.8-flash",
         temperature: float = 0) -> Path:
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib.colors import LinearSegmentedColormap
    import matplotlib.pyplot as plt

    labels, cells = grid(summary)
    cmap = LinearSegmentedColormap.from_list("one_hue", RAMP)
    rows, cols = len(labels), len(COLUMNS)
    fig, ax = plt.subplots(figsize=(12.8, 7.2), dpi=150)  # 16:9
    fig.patch.set_facecolor("#ffffff")
    for r, row in enumerate(cells):
        for c, (fails, n) in enumerate(row):
            share = fails / n if n else 0.0
            ax.add_patch(plt.Rectangle((c + 0.03, r + 0.05), 0.94, 0.90, facecolor=cmap(share),
                                       edgecolor=HAIRLINE, linewidth=1))
            ax.text(c + 0.5, r + 0.5, f"{fails}/{n}", ha="center", va="center", fontsize=20,
                    fontweight="bold" if fails else "normal",
                    color="#ffffff" if share > 0.55 else (INK if fails else INK_SECONDARY))
    ax.set_xlim(0, cols)
    ax.set_ylim(rows, -1.1)
    ax.set_xticks([])
    for c, (_, header, _) in enumerate(COLUMNS):
        ax.text(c + 0.5, -0.08, header, ha="center", va="bottom", fontsize=13, color=INK)
    ax.set_yticks([r + 0.5 for r in range(rows)])
    ax.set_yticklabels(labels, fontsize=14, color=INK)
    ax.tick_params(length=0, pad=8)
    for spine in ax.spines.values():
        spine.set_visible(False)
    groups = [g for _, _, g in COLUMNS]
    for group in dict.fromkeys(groups):
        first, count = groups.index(group), groups.count(group)
        ax.plot([first + 0.06, first + count - 0.06], [-0.72, -0.72], color=INK_SECONDARY,
                linewidth=1, clip_on=False)
        ax.text(first + count / 2, -0.78, group, ha="center", va="bottom", fontsize=13,
                color=INK_SECONDARY, clip_on=False)
    n_values = sorted({n for row in cells for _, n in row})
    n_text = f"N = {n_values[0]}" if len(n_values) == 1 else f"N = {n_values[0]} to {n_values[-1]}"
    fig.suptitle("Which check flagged the run?", x=0.02, y=0.975, ha="left", fontsize=24,
                 fontweight="bold", color=INK)
    fig.text(0.02, 0.905, "Runs where the check returned FAIL, out of valid runs per condition. "
             "M0 is healthy; M1 to M4 each inject one fault.", ha="left", fontsize=13,
             color=INK_SECONDARY)
    fig.text(0.02, 0.025, f"{n_text} per condition, {model} as agent and judge, agent temperature {temperature:g}, "
             "one request, simulated payment ledger. Counts, not general rates.",
             ha="left", fontsize=11, color=INK_SECONDARY)
    fig.subplots_adjust(left=0.30, right=0.98, top=0.86, bottom=0.08)
    output.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output, facecolor=fig.get_facecolor())
    plt.close(fig)
    return output


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--temperature", type=float, default=0.0,
                        help="agent temperature of the series (selects the t07 files, and the label)")
    parser.add_argument("--summary", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    suffix = suffix_for(args.temperature)
    summary_path = args.summary or ROOT / "results" / f"series_summary{suffix}.csv"
    output = args.output or ROOT / "results" / f"series_catch{suffix}.png"
    print(plot(read_summary(summary_path), output, temperature=args.temperature))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
