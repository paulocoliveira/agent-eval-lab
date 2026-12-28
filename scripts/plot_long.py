"""Slide-ready PNG of the longer-task runs: counts per condition and temperature.

    python -m scripts.plot_long

Reads results/long_summary.csv (scripts.aggregate_long). One hue, darker = more runs; each cell shows
x/N so it reads without colour. Requires matplotlib (extra "plot").
"""

import csv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COLUMNS = [("false_done", "False\n'done'"), ("p2l_fail", "P2L\nsystems agree\nFAIL"),
           ("p3l_fail", "P3L\nrefund exists\nFAIL"), ("traj_fail", "ADK\ntrajectory\nFAIL"),
           ("reread", "Re-read\nafter refund"), ("recovered", "Recovered")]
RAMP = ["#ffffff", "#cce3fd", "#84b9f3", "#338ced", "#1b64be", "#0e3d7e"]
INK, INK2, HAIR = "#191919", "#666666", "#e7e7e7"


def plot(summary: list[dict], output: Path) -> Path:
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib.colors import LinearSegmentedColormap
    import matplotlib.pyplot as plt
    cmap = LinearSegmentedColormap.from_list("one_hue", RAMP)
    rows, cols = len(summary), len(COLUMNS)
    fig, ax = plt.subplots(figsize=(12.8, 7.2), dpi=150)
    for r, s in enumerate(summary):
        n = int(s["n"])
        for c, (field, _) in enumerate(COLUMNS):
            v = int(s[field])
            share = v / n if n else 0
            ax.add_patch(plt.Rectangle((c + .03, r + .05), .94, .9, facecolor=cmap(share), edgecolor=HAIR))
            ax.text(c + .5, r + .5, f"{v}/{n}", ha="center", va="center", fontsize=18,
                    fontweight="bold" if v else "normal", color="#fff" if share > .55 else (INK if v else INK2))
    ax.set_xlim(0, cols); ax.set_ylim(rows, 0)
    ax.set_xticks([c + .5 for c in range(cols)]); ax.set_xticklabels([h for _, h in COLUMNS], fontsize=11)
    ax.xaxis.tick_top()
    ax.set_yticks([r + .5 for r in range(rows)])
    ax.set_yticklabels([f"{s['condition']}  t={float(s['temperature']):g}" for s in summary], fontsize=13)
    for spine in ax.spines.values():
        spine.set_visible(False)
    ax.tick_params(length=0)
    fig.suptitle("Longer task: what the agent did and what the checks caught (counts out of N)",
                 fontsize=15, color=INK, x=0.02, ha="left")
    fig.text(0.02, 0.02, "gemini-3.8-flash; one task; counts, not rates; the pilot is not included.",
             fontsize=10, color=INK2)
    fig.tight_layout(rect=(0, 0.04, 1, 0.95))
    fig.savefig(output, facecolor="#ffffff")
    plt.close(fig)
    return output


def main() -> int:
    with (ROOT / "results" / "long_summary.csv").open() as f:
        summary = list(csv.DictReader(f))
    print(plot(summary, ROOT / "results" / "long_chart.png"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
