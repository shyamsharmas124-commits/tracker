"""Analyse Reddit snapshot history (CSV or SQLite) and generate growth reports."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd

_ROOT = Path(__file__).resolve().parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from storage import load_snapshots_db  # noqa: E402


REQUIRED_COLUMNS = {"snapshot_time", "post_id", "title", "score"}


def _prepare_frame(frame: pd.DataFrame) -> pd.DataFrame:
    missing = REQUIRED_COLUMNS - set(frame.columns)
    if missing:
        raise ValueError(f"Missing required columns: {', '.join(sorted(missing))}")

    df = frame.copy()
    df["snapshot_time"] = pd.to_datetime(df["snapshot_time"], utc=True, errors="coerce")
    df["score"] = pd.to_numeric(df["score"], errors="coerce")
    df = df.dropna(subset=["snapshot_time", "post_id", "score"])
    df["post_id"] = df["post_id"].astype(str).str.strip()
    df = df[df["post_id"] != ""]

    if df.empty:
        raise ValueError("No valid snapshot rows remain after cleaning.")

    df["score"] = df["score"].astype(int)
    if "num_comments" in df.columns:
        df["num_comments"] = pd.to_numeric(df["num_comments"], errors="coerce").fillna(0).astype(int)
    else:
        df["num_comments"] = 0

    if "subreddit" not in df.columns:
        df["subreddit"] = ""
    else:
        df["subreddit"] = df["subreddit"].fillna("").astype(str)

    if "stickied" in df.columns:
        df["stickied"] = df["stickied"].map(
            lambda v: (
                v
                if isinstance(v, bool)
                else (
                    False
                    if pd.isna(v)
                    else (
                        v != 0
                        if isinstance(v, (int, float))
                        else str(v).strip().lower() in {"1", "true", "yes", "y", "t"}
                    )
                )
            )
        )
    else:
        df["stickied"] = False

    if "rank" in df.columns:
        df["rank"] = pd.to_numeric(df["rank"], errors="coerce").fillna(0).astype(int)
    else:
        df["rank"] = 0

    for col in ("author", "permalink", "url", "link_flair_text", "created_utc", "sort", "run_id"):
        if col not in df.columns:
            df[col] = ""
        else:
            df[col] = df[col].fillna("").astype(str)

    dedup_cols = ["subreddit", "post_id", "snapshot_time"]
    df = df.sort_values(["subreddit", "post_id", "snapshot_time"]).drop_duplicates(
        subset=dedup_cols, keep="last"
    )
    return df.reset_index(drop=True)


def load_history(
    csv_path: Path,
    *,
    subreddit: str | None = None,
    include_stickied: bool = False,
) -> pd.DataFrame:
    """Load and clean snapshot history from CSV."""
    frame = pd.read_csv(csv_path)
    if frame.empty:
        raise ValueError(f"{csv_path} does not contain any rows.")

    df = _prepare_frame(frame)
    if subreddit:
        df = df[df["subreddit"].str.lower() == subreddit.strip().lower()]
    if not include_stickied and "stickied" in df.columns:
        non_stickied = df[~df["stickied"]]
        if not non_stickied.empty:
            df = non_stickied
    if df.empty:
        raise ValueError("No matching rows found after filtering.")
    return df.reset_index(drop=True)


def load_history_from_db(
    db_path: Path,
    *,
    run_id: str | None = None,
    subreddit: str | None = None,
    include_stickied: bool = False,
) -> pd.DataFrame:
    """Load and clean snapshot history from SQLite."""
    rows = load_snapshots_db(db_path, run_id=run_id, subreddit=subreddit)
    if not rows:
        raise ValueError(f"No snapshot rows found in {db_path}.")
    df = _prepare_frame(pd.DataFrame(rows))
    if not include_stickied:
        non_stickied = df[~df["stickied"]]
        if not non_stickied.empty:
            df = non_stickied
    return df.reset_index(drop=True)


def _interval_velocities(scores: pd.Series, timestamps: pd.Series | None = None) -> np.ndarray:
    """Compute per-interval score velocities (points/hour, or points/step if no timestamps)."""
    score_arr = scores.to_numpy(dtype=float)
    if len(score_arr) < 2:
        return np.array([], dtype=float)
    d_scores = np.diff(score_arr)
    if timestamps is None:
        return d_scores

    ts = pd.to_datetime(timestamps, utc=True)
    dt_hours = ts.diff().dt.total_seconds().iloc[1:].to_numpy(dtype=float) / 3600.0
    dt_hours = np.where(dt_hours > 1e-6, dt_hours, 1e-6)
    return d_scores / dt_hours


def _score_consistency(scores: pd.Series, timestamps: pd.Series | None = None) -> float:
    """Measure positive growth consistency in [0, 1]. Requires >= 3 snapshots and positive mean velocity."""
    if len(scores) < 3:
        return 0.0
    velocities = _interval_velocities(scores, timestamps)
    if len(velocities) < 2:
        return 0.0

    mean_vel = float(np.mean(velocities))
    if mean_vel <= 0.0:
        return 0.0

    std_vel = float(np.std(velocities, ddof=0))
    coefficient = std_vel / mean_vel
    return max(0.0, min(1.0, 1.0 / (1.0 + coefficient)))


def classify_pattern(scores: pd.Series, timestamps: pd.Series | None = None) -> str:
    """Classify a post's trajectory without dropping any interval transitions."""
    if len(scores) < 3:
        return "insufficient data"

    score_arr = scores.to_numpy(dtype=float)
    net_growth = score_arr[-1] - score_arr[0]
    if net_growth < 0:
        return "declining"
    if net_growth == 0 and np.all(np.diff(score_arr) == 0):
        return "stagnant"

    velocities = _interval_velocities(scores, timestamps)
    mid = len(velocities) // 2
    first_half_vel = float(np.mean(velocities[:mid]))
    second_half_vel = float(np.mean(velocities[mid:]))

    if first_half_vel > 0 and second_half_vel <= first_half_vel * 0.5:
        return "early peaker"
    if second_half_vel > 0 and second_half_vel > max(first_half_vel, 0.0) * 1.25:
        return "late accelerator"
    return "steady climber"


def _compute_trend_stats(scores: pd.Series, timestamps: pd.Series) -> tuple[float, int]:
    """Compute linear/quadratic R^2 trend confidence and projected +2h score."""
    y = scores.to_numpy(dtype=float)
    if len(y) < 3:
        return 0.0, int(y[-1])

    ts = pd.to_datetime(timestamps, utc=True)
    x = (ts - ts.iloc[0]).dt.total_seconds().to_numpy(dtype=float) / 3600.0
    if np.allclose(x, x[0]):
        return 0.0, int(y[-1])

    deg = 2 if len(y) >= 4 else 1
    coeffs = np.polyfit(x, y, deg=deg)
    y_hat = np.polyval(coeffs, x)
    ss_res = float(np.sum((y - y_hat) ** 2))
    ss_tot = float(np.sum((y - np.mean(y)) ** 2))
    r2 = max(0.0, min(1.0, 1.0 - (ss_res / ss_tot))) if ss_tot > 1e-9 else 1.0

    # Project +2h using damped linear slope to avoid runaway quadratic extrapolation
    lin_coeffs = np.polyfit(x, y, deg=1)
    projected = max(0, int(round(np.polyval(lin_coeffs, x[-1] + 2.0))))
    return round(r2, 4), projected


def analyse_history(frame: pd.DataFrame) -> pd.DataFrame:
    """Compute growth, velocity, acceleration, consistency, and engagement metrics per post."""
    rows: list[dict[str, object]] = []
    group_cols = ["subreddit", "post_id"] if frame["subreddit"].astype(bool).any() else ["post_id"]

    for _, group in frame.groupby(group_cols, sort=False):
        group = group.sort_values("snapshot_time").reset_index(drop=True)
        scores = group["score"].astype(int)
        timestamps = group["snapshot_time"]
        comments = group["num_comments"].astype(int)

        first_score = int(scores.iloc[0])
        last_score = int(scores.iloc[-1])
        peak_score = int(scores.max())
        absolute_growth = last_score - first_score
        percentage_growth_rate = (
            round((absolute_growth / first_score) * 100.0, 2) if first_score > 0 else None
        )

        elapsed_hours = max(
            (timestamps.iloc[-1] - timestamps.iloc[0]).total_seconds() / 3600.0,
            0.0,
        )
        velocity_pts_per_hr = (absolute_growth / elapsed_hours) if elapsed_hours > 1e-6 else 0.0

        velocities = _interval_velocities(scores, timestamps)
        acceleration = float(np.mean(np.diff(velocities))) if len(velocities) > 1 else 0.0
        consistency = _score_consistency(scores, timestamps)
        pattern = classify_pattern(scores, timestamps)
        trend_r2, projected_2h_score = _compute_trend_stats(scores, timestamps)

        comment_first = int(comments.iloc[0])
        comment_last = int(comments.iloc[-1])
        comment_growth = comment_last - comment_first
        comment_velocity = (comment_growth / elapsed_hours) if elapsed_hours > 1e-6 else 0.0
        comments_per_point = comment_last / max(last_score, 1)

        post_age_hours = 0.0
        created_raw = str(group["created_utc"].iloc[0]).strip()
        if created_raw:
            created_dt = pd.to_datetime(created_raw, utc=True, errors="coerce")
            if pd.notna(created_dt):
                post_age_hours = max((timestamps.iloc[0] - created_dt).total_seconds() / 3600.0, 0.0)

        rank_first = int(group["rank"].iloc[0])
        rank_last = int(group["rank"].iloc[-1])
        rank_change = (rank_first - rank_last) if (rank_first > 0 and rank_last > 0) else 0

        rows.append(
            {
                "post_id": str(group["post_id"].iloc[0]),
                "subreddit": str(group["subreddit"].iloc[0]),
                "title": str(group["title"].iloc[-1]),
                "author": str(group["author"].iloc[0]),
                "permalink": str(group["permalink"].iloc[0]),
                "stickied": bool(group["stickied"].iloc[0]),
                "snapshot_count": int(len(group)),
                "first_time": timestamps.iloc[0].isoformat(),
                "last_time": timestamps.iloc[-1].isoformat(),
                "elapsed_hours": round(elapsed_hours, 3),
                "post_age_hours": round(post_age_hours, 2),
                "first_score": first_score,
                "last_score": last_score,
                "peak_score": peak_score,
                "absolute_growth": absolute_growth,
                "percentage_growth_rate": percentage_growth_rate,
                "velocity_pts_per_hr": round(velocity_pts_per_hr, 2),
                "acceleration": round(acceleration, 4),
                "consistency": round(consistency, 4),
                "comment_first": comment_first,
                "comment_last": comment_last,
                "comment_growth": comment_growth,
                "comment_velocity_per_hr": round(comment_velocity, 2),
                "comments_per_point": round(comments_per_point, 3),
                "rank_first": rank_first,
                "rank_last": rank_last,
                "rank_change": rank_change,
                "trend_r2": trend_r2,
                "projected_2h_score": projected_2h_score,
                "pattern": pattern,
            }
        )

    result = pd.DataFrame(rows)
    if result.empty:
        raise ValueError("No analysable post groups found in the history file.")

    result = result.sort_values(
        ["absolute_growth", "consistency", "velocity_pts_per_hr", "percentage_growth_rate"],
        ascending=[False, False, False, False],
    ).reset_index(drop=True)
    return result


def build_report(frame: pd.DataFrame) -> str:
    """Format a human-readable growth analysis report with consistent tie-breaking."""
    if frame.empty:
        return "Reddit Post Growth Analysis\n===========================\n\nNo posts available to report.\n"

    fastest = frame.sort_values(
        ["absolute_growth", "consistency", "velocity_pts_per_hr"],
        ascending=[False, False, False],
    ).head(5)

    growing = frame[frame["absolute_growth"] > 0]
    consistency_pool = growing if not growing.empty else frame
    most_consistent = consistency_pool.sort_values(
        ["consistency", "absolute_growth"],
        ascending=[False, False],
    ).head(5)

    late_accelerators = frame[frame["pattern"] == "late accelerator"].head(5)
    early_peakers = frame[frame["pattern"] == "early peaker"].head(5)

    top_fastest = fastest.iloc[0]
    top_consistent = most_consistent.iloc[0]

    lines = [
        "Reddit Post Growth Analysis",
        "===========================",
        "",
        f"Tracked posts: {len(frame)}",
        f"Fastest growth post: {top_fastest['title']} (+{top_fastest['absolute_growth']} pts, {top_fastest['velocity_pts_per_hr']} pts/hr)",
        f"Most consistent growing post: {top_consistent['title']} (consistency={top_consistent['consistency']:.4f}, +{top_consistent['absolute_growth']} pts)",
        "",
        "Top 5 fastest growth posts:",
    ]

    for _, row in fastest.iterrows():
        rate_str = f"{row['percentage_growth_rate']}%" if pd.notna(row["percentage_growth_rate"]) else "N/A"
        lines.append(
            f"- {row['title']} | growth=+{row['absolute_growth']} | vel={row['velocity_pts_per_hr']} pts/hr "
            f"| rate={rate_str} | acc={row['acceleration']} | consistency={row['consistency']} "
            f"| comments=+{row['comment_growth']} | pattern={row['pattern']}"
        )

    lines.extend(["", "Top 5 most consistent growing posts:"])
    for _, row in most_consistent.iterrows():
        lines.append(
            f"- {row['title']} | consistency={row['consistency']} | growth=+{row['absolute_growth']} | pattern={row['pattern']}"
        )

    if not late_accelerators.empty:
        lines.extend(["", "Late accelerators:"])
        for _, row in late_accelerators.iterrows():
            lines.append(
                f"- {row['title']} | growth=+{row['absolute_growth']} | vel={row['velocity_pts_per_hr']} pts/hr | consistency={row['consistency']}"
            )

    if not early_peakers.empty:
        lines.extend(["", "Early peakers:"])
        for _, row in early_peakers.iterrows():
            lines.append(
                f"- {row['title']} | growth=+{row['absolute_growth']} | vel={row['velocity_pts_per_hr']} pts/hr | consistency={row['consistency']}"
            )

    return "\n".join(lines) + "\n"


def analyse_file(
    csv_path: Path,
    output_path: Path | None = None,
    *,
    subreddit: str | None = None,
    include_stickied: bool = False,
    json_output: Path | None = None,
    csv_output: Path | None = None,
) -> pd.DataFrame:
    """Run full analysis on a CSV file and write requested reports."""
    frame = load_history(csv_path, subreddit=subreddit, include_stickied=include_stickied)
    analysis = analyse_history(frame)
    report = build_report(analysis)

    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(report, encoding="utf-8")

    if json_output is not None:
        json_output.parent.mkdir(parents=True, exist_ok=True)
        json_output.write_text(
            json.dumps(analysis.to_dict(orient="records"), indent=2),
            encoding="utf-8",
        )

    if csv_output is not None:
        csv_output.parent.mkdir(parents=True, exist_ok=True)
        analysis.to_csv(csv_output, index=False)

    print(report)
    return analysis


def build_argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Analyse a Reddit growth history CSV.")
    parser.add_argument("--input", type=Path, default=Path("post_history.csv"))
    parser.add_argument("--output", type=Path, default=Path("growth_analysis.txt"))
    parser.add_argument("--subreddit", default=None, help="Filter analysis to a single subreddit.")
    parser.add_argument("--include-stickied", action="store_true", help="Include stickied/pinned posts.")
    parser.add_argument("--json-output", type=Path, default=None, help="Optional JSON summary output path.")
    parser.add_argument("--csv-output", type=Path, default=None, help="Optional CSV summary output path.")
    return parser


def main() -> None:
    args = build_argument_parser().parse_args()
    analyse_file(
        args.input,
        args.output,
        subreddit=args.subreddit,
        include_stickied=args.include_stickied,
        json_output=args.json_output,
        csv_output=args.csv_output,
    )


if __name__ == "__main__":
    main()
