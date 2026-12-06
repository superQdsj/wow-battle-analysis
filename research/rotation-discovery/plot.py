"""Plot first observed burst timings from the per-pull audit JSON."""
import argparse
import json

import matplotlib.pyplot as plt

from battle_analysis import paths
from cohort import OUTPUT


def first_offset(row, key):
    records = row["time_events"][key]
    return (records[0]["timestamp"] - row["start"]) / 1000 if records else None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default="results/rotation-discovery/burst-timing.png")
    args = parser.parse_args()
    cohorts = [("discovery", "+24 discovery"), ("same-era", "+24 earlier check"),
               ("holdout", "+24 forward holdout"), ("transfer", "+23 forward transfer")]
    markers = [("pre_blades", "Blades in the 60 s before pull", "#64748b", "o"),
               ("first_dance", "First Dance in the boss window", "#0e7490", "^"),
               ("in_blades", "First Blades in the boss window", "#b45309", "D"),
               ("calls", "First Lucre’s Call", "#8b5cf6", "|")]
    fig, axes = plt.subplots(1, 4, figsize=(13.4, 5.0), layout="constrained", sharex=True)
    for axis, (cohort, title) in zip(axes, cohorts, strict=True):
        rows = json.loads((OUTPUT / f"{cohort}-detail.json").read_bytes())
        rows.sort(key=lambda row: first_offset(row, "in_blades"))
        axis.axvline(0, color="#334155", linewidth=1)
        axis.axvspan(51, 61, color="#ede9fe", zorder=0)
        for key, label, color, shape in markers:
            points = [(first_offset(row, key), index) for index, row in enumerate(rows, 1)]
            if valid := [(x, y) for x, y in points if x is not None]:
                axis.scatter(*zip(*valid), marker=shape, color=color, s=27, label=label, zorder=3)
        axis.set_title(f"{title} (n={len(rows)})", fontsize=11)
        axis.set_xlim(-65, 70)
        axis.set_ylim(0.3, len(rows) + 0.7)
        axis.set_xticks([-60, -30, 0, 30, 60])
        axis.set_yticks(range(1, len(rows) + 1))
        axis.tick_params(axis="y", labelleft=False, length=0)
        axis.grid(axis="y", color="#e2e8f0", linewidth=0.6)
        axis.spines[["top", "right", "left"]].set_visible(False)
        axis.set_xlabel("Seconds from pull start")
    fig.suptitle("Golden Serpent | First burst timings and Lucre’s Call", fontsize=15)
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="outside lower center", ncols=2, frameon=False, fontsize=9)
    fig.savefig(paths.resolve(args.output), dpi=150)


if __name__ == "__main__":
    main()
