"""Render post score trajectories as a single matplotlib chart."""

from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib.pyplot as plt

from analyser import analyse_history, load_history


def plot_trajectories(csv_path: Path, output_path: Path = Path("score_trajectories.png")) -> Path:
    frame = load_history(csv_path)
    analysis = analyse_history(frame)

    highlight_ids = set(
        analysis.sort_values(["absolute_growth", "consistency"], ascending=[False, False])
        .head(5)["post_id"]
        .tolist()
    )
    highlight_ids.update(analysis[analysis["pattern"] == "late accelerator"].head(3)["post_id"].tolist())

    plt.style.use("seaborn-v0_8-whitegrid")
    fig, ax = plt.subplots(figsize=(14, 8))

    for post_id, group in frame.groupby("post_id", sort=False):
        group = group.sort_values("snapshot_time")
        line_width = 2.8 if post_id in highlight_ids else 1.0
        alpha = 0.95 if post_id in highlight_ids else 0.25
        color = "#d1495b" if post_id in highlight_ids else "#6c757d"
        ax.plot(group["snapshot_time"], group["score"], linewidth=line_width, alpha=alpha, color=color)

        if post_id in highlight_ids:
            ax.scatter(group["snapshot_time"].iloc[-1], group["score"].iloc[-1], color=color, s=35)
            ax.text(
                group["snapshot_time"].iloc[-1],
                group["score"].iloc[-1],
                str(group["title"].iloc[0])[:35],
                fontsize=8,
                alpha=0.9,
                va="bottom",
            )

    ax.set_title("Reddit Post Score Trajectories", fontsize=16, weight="bold")
    ax.set_xlabel("Snapshot time")
    ax.set_ylabel("Reddit score")
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(output_path, dpi=200, bbox_inches="tight")
    plt.close(fig)
    return output_path


def build_argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Plot Reddit score trajectories.")
    parser.add_argument("--input", type=Path, default=Path("post_history.csv"))
    parser.add_argument("--output", type=Path, default=Path("score_trajectories.png"))
    return parser


def main() -> None:
    args = build_argument_parser().parse_args()
    output = plot_trajectories(args.input, args.output)
    print(f"Saved trajectory chart to {output}")


if __name__ == "__main__":
    main()