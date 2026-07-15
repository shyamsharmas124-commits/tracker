"""Analyse a Reddit snapshot CSV and generate a growth report."""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd


def load_history(csv_path: Path) -> pd.DataFrame:
    frame = pd.read_csv(csv_path)
    if frame.empty:
        raise ValueError(f"{csv_path} does not contain any rows.")

    frame["snapshot_time"] = pd.to_datetime(frame["snapshot_time"], utc=True)
    frame = frame.sort_values(["post_id", "snapshot_time"])
    return frame


def _score_consistency(scores: pd.Series) -> float:
    deltas = scores.diff().dropna()
    if deltas.empty:
        return 1.0

    mean_delta = float(deltas.mean())
    std_delta = float(deltas.std(ddof=0)) if len(deltas) > 1 else 0.0
    if mean_delta == 0.0 and std_delta == 0.0:
        return 1.0

    coefficient = abs(std_delta / mean_delta) if mean_delta else float("inf")
    return max(0.0, 1.0 / (1.0 + coefficient))


def classify_pattern(scores: pd.Series) -> str:
    if len(scores) < 3:
        return "insufficient data"

    midpoint = len(scores) // 2
    first_half_growth = float(scores.iloc[midpoint - 1] - scores.iloc[0]) if midpoint > 0 else 0.0
    second_half_growth = float(scores.iloc[-1] - scores.iloc[midpoint])

    if first_half_growth > 0 and second_half_growth <= first_half_growth * 0.5:
        return "early peaker"
    if second_half_growth > first_half_growth * 1.25:
        return "late accelerator"
    return "steady climber"


def analyse_history(frame: pd.DataFrame) -> pd.DataFrame:
    rows: list[dict[str, object]] = []

    for post_id, group in frame.groupby("post_id", sort=False):
        scores = group["score"].astype(int).reset_index(drop=True)
        first_score = int(scores.iloc[0])
        last_score = int(scores.iloc[-1])
        absolute_growth = last_score - first_score
        percentage_growth_rate = (absolute_growth / max(first_score, 1)) * 100.0
        deltas = scores.diff().dropna()
        acceleration = float(deltas.diff().dropna().mean()) if len(deltas) > 1 else 0.0
        consistency = _score_consistency(scores)
        pattern = classify_pattern(scores)

        rows.append(
            {
                "post_id": post_id,
                "title": str(group["title"].iloc[0]),
                "snapshot_count": int(len(group)),
                "first_time": group["snapshot_time"].iloc[0].isoformat(),
                "last_time": group["snapshot_time"].iloc[-1].isoformat(),
                "first_score": first_score,
                "last_score": last_score,
                "absolute_growth": absolute_growth,
                "percentage_growth_rate": round(percentage_growth_rate, 2),
                "acceleration": round(acceleration, 4),
                "consistency": round(consistency, 4),
                "pattern": pattern,
            }
        )

    result = pd.DataFrame(rows)
    if result.empty:
        raise ValueError("No analysable post groups found in the history file.")

    result = result.sort_values(
        ["absolute_growth", "consistency", "percentage_growth_rate"],
        ascending=[False, False, False],
    ).reset_index(drop=True)
    return result


def build_report(frame: pd.DataFrame) -> str:
    fastest = frame.sort_values("absolute_growth", ascending=False).head(5)
    most_consistent = frame.sort_values("consistency", ascending=False).head(5)
    late_accelerators = frame[frame["pattern"] == "late accelerator"].head(5)
    early_peakers = frame[frame["pattern"] == "early peaker"].head(5)

    lines = [
        "Reddit Post Growth Analysis",
        "===========================",
        "",
        f"Tracked posts: {len(frame)}",
        f"Fastest growth post: {frame.iloc[0]['title']} ({frame.iloc[0]['absolute_growth']} points)",
        f"Most consistent post: {frame.sort_values('consistency', ascending=False).iloc[0]['title']} ({frame.sort_values('consistency', ascending=False).iloc[0]['consistency']:.4f})",
        "",
        "Top 5 fastest growth posts:",
    ]

    for _, row in fastest.iterrows():
        lines.append(
            f"- {row['title']} | growth={row['absolute_growth']} | rate={row['percentage_growth_rate']}% | acc={row['acceleration']} | consistency={row['consistency']} | pattern={row['pattern']}"
        )

    lines.extend(["", "Top 5 most consistent posts:"])
    for _, row in most_consistent.iterrows():
        lines.append(
            f"- {row['title']} | consistency={row['consistency']} | growth={row['absolute_growth']} | pattern={row['pattern']}"
        )

    if not late_accelerators.empty:
        lines.extend(["", "Late accelerators:"])
        for _, row in late_accelerators.iterrows():
            lines.append(f"- {row['title']} | growth={row['absolute_growth']} | consistency={row['consistency']}")

    if not early_peakers.empty:
        lines.extend(["", "Early peakers:"])
        for _, row in early_peakers.iterrows():
            lines.append(f"- {row['title']} | growth={row['absolute_growth']} | consistency={row['consistency']}")

    return "\n".join(lines) + "\n"


def analyse_file(csv_path: Path, output_path: Path | None = None) -> pd.DataFrame:
    frame = load_history(csv_path)
    analysis = analyse_history(frame)
    report = build_report(analysis)

    if output_path is not None:
        output_path.write_text(report, encoding="utf-8")

    print(report)
    return analysis


def build_argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Analyse a Reddit growth history CSV.")
    parser.add_argument("--input", type=Path, default=Path("post_history.csv"))
    parser.add_argument("--output", type=Path, default=Path("growth_analysis.txt"))
    return parser


def main() -> None:
    args = build_argument_parser().parse_args()
    analyse_file(args.input, args.output)


if __name__ == "__main__":
    main()