"""Render multi-panel Reddit post growth and trajectory charts."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

_ROOT = Path(__file__).resolve().parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from analyser import analyse_history, load_history  # noqa: E402


HIGHLIGHT_PALETTE = [
    "#e63946",
    "#2a9d8f",
    "#e9c46a",
    "#457b9d",
    "#f4a261",
    "#8338ec",
    "#06d6a0",
    "#ff006e",
]

PATTERN_COLORS = {
    "late accelerator": "#10b981",
    "early peaker": "#f59e0b",
    "steady climber": "#3b82f6",
    "declining": "#ef4444",
    "stagnant": "#94a3b8",
    "insufficient data": "#cbd5e1",
}


def plot_trajectories(
    csv_path: Path,
    output_path: Path = Path("score_trajectories.png"),
    *,
    subreddit: str | None = None,
) -> Path:
    """Render a 3-panel trajectory & growth summary chart to PNG."""
    frame = load_history(csv_path, subreddit=subreddit)
    analysis = analyse_history(frame)

    highlight_ids: list[str] = []
    seen_ids: set[str] = set()
    for pid in (
        analysis.sort_values(["absolute_growth", "consistency"], ascending=[False, False])
        .head(5)["post_id"]
        .tolist()
        + analysis[analysis["pattern"] == "late accelerator"].head(3)["post_id"].tolist()
    ):
        if pid not in seen_ids:
            seen_ids.add(pid)
            highlight_ids.append(pid)

    color_map = {
        pid: HIGHLIGHT_PALETTE[idx % len(HIGHLIGHT_PALETTE)]
        for idx, pid in enumerate(highlight_ids)
    }

    plt.style.use("seaborn-v0_8-whitegrid")
    fig = plt.figure(figsize=(16, 10))
    grid = fig.add_gridspec(2, 2, height_ratios=[1.2, 1.0], hspace=0.32, wspace=0.22)
    ax_abs = fig.add_subplot(grid[0, 0])
    ax_gain = fig.add_subplot(grid[0, 1])
    ax_scatter = fig.add_subplot(grid[1, :])

    placed_labels: list[tuple[float, float]] = []
    y_min = float(frame["score"].min())
    y_max = float(frame["score"].max())
    y_span = max(y_max - y_min, 1.0)
    min_gap = y_span * 0.045
    t_min = frame["snapshot_time"].min().timestamp()
    t_max = frame["snapshot_time"].max().timestamp()
    t_span = max(t_max - t_min, 1.0)

    for post_id, group in frame.groupby("post_id", sort=False):
        group = group.sort_values("snapshot_time")
        is_hl = post_id in color_map
        color = color_map.get(post_id, "#6c757d")
        line_width = 2.6 if is_hl else 1.0
        alpha = 0.92 if is_hl else 0.22
        net_gain = group["score"] - group["score"].iloc[0]
        label = str(group["title"].iloc[-1])[:36] if is_hl else None

        if len(group) == 1:
            ax_abs.scatter(
                group["snapshot_time"],
                group["score"],
                color=color,
                s=32 if is_hl else 12,
                alpha=alpha,
                label=label,
            )
            ax_gain.scatter(
                group["snapshot_time"],
                net_gain,
                color=color,
                s=32 if is_hl else 12,
                alpha=alpha,
            )
        else:
            ax_abs.plot(
                group["snapshot_time"],
                group["score"],
                linewidth=line_width,
                alpha=alpha,
                color=color,
                label=label,
            )
            ax_gain.plot(
                group["snapshot_time"],
                net_gain,
                linewidth=line_width,
                alpha=alpha,
                color=color,
            )

        if is_hl:
            last_x = group["snapshot_time"].iloc[-1]
            last_y = float(group["score"].iloc[-1])
            ax_abs.scatter(last_x, last_y, color=color, s=40, zorder=5)
            ax_gain.scatter(last_x, float(net_gain.iloc[-1]), color=color, s=40, zorder=5)

            last_ts = last_x.timestamp()
            adj_y = last_y
            nearby_y = sorted(
                py for px, py in placed_labels if abs(last_ts - px) <= t_span * 0.25
            )
            for prev_y in nearby_y:
                if abs(adj_y - prev_y) < min_gap:
                    candidate_up = prev_y + min_gap
                    candidate_down = prev_y - min_gap
                    if candidate_up <= y_max + y_span * 0.05:
                        adj_y = candidate_up
                    elif candidate_down >= y_min:
                        adj_y = candidate_down
            adj_y = max(y_min, min(y_max + y_span * 0.05, adj_y))
            placed_labels.append((last_ts, adj_y))

            ax_abs.annotate(
                str(group["title"].iloc[-1])[:28],
                xy=(last_x, last_y),
                xytext=(last_x, adj_y),
                fontsize=7.5,
                color=color,
                weight="bold",
                va="center",
                arrowprops={"arrowstyle": "-", "color": color, "alpha": 0.45, "lw": 0.8}
                if adj_y != last_y
                else None,
            )

    ax_abs.set_title("Absolute Score Trajectories (UTC)", fontsize=13, weight="bold")
    ax_abs.set_xlabel("Snapshot time (UTC)")
    ax_abs.set_ylabel("Reddit score")
    if highlight_ids:
        ax_abs.legend(loc="best", fontsize=7.5, frameon=True, framealpha=0.85)

    ax_gain.set_title("Net Score Gain Since First Snapshot (UTC)", fontsize=13, weight="bold")
    ax_gain.set_xlabel("Snapshot time (UTC)")
    ax_gain.set_ylabel("Net score gain (+Δ)")

    # Panel 3: Score Growth vs Comment Growth by pattern
    for pattern, pgroup in analysis.groupby("pattern", sort=False):
        ax_scatter.scatter(
            pgroup["absolute_growth"],
            pgroup["comment_growth"],
            label=f"{pattern} ({len(pgroup)})",
            color=PATTERN_COLORS.get(str(pattern), "#64748b"),
            s=np.clip(pgroup["velocity_pts_per_hr"].abs() * 0.4 + 40, 40, 260),
            alpha=0.82,
            edgecolors="white",
            linewidth=0.7,
        )
    ax_scatter.axhline(0, color="#cbd5e1", linewidth=0.9, linestyle="--")
    ax_scatter.axvline(0, color="#cbd5e1", linewidth=0.9, linestyle="--")
    ax_scatter.set_title("Score Growth vs. Comment Growth (bubble size = velocity pts/hr)", fontsize=13, weight="bold")
    ax_scatter.set_xlabel("Absolute score growth (+Δ)")
    ax_scatter.set_ylabel("Comment growth (+Δ)")
    ax_scatter.legend(loc="best", fontsize=8.5, frameon=True)

    fig.suptitle(
        f"Reddit Post Growth Analytics{f' — r/{subreddit}' if subreddit else ''}",
        fontsize=16,
        weight="bold",
        y=0.98,
    )
    fig.autofmt_xdate()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path, dpi=200, bbox_inches="tight")
    plt.close(fig)
    return output_path


def build_argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Plot Reddit score trajectories.")
    parser.add_argument("--input", type=Path, default=Path("post_history.csv"))
    parser.add_argument("--output", type=Path, default=Path("score_trajectories.png"))
    parser.add_argument("--subreddit", default=None, help="Filter chart to a single subreddit.")
    return parser


def main() -> None:
    args = build_argument_parser().parse_args()
    output = plot_trajectories(args.input, args.output, subreddit=args.subreddit)
    print(f"Saved trajectory chart to {output}")


if __name__ == "__main__":
    main()
