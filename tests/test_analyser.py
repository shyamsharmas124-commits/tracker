from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from analyser import (
    _score_consistency,
    analyse_file,
    analyse_history,
    build_report,
    classify_pattern,
    load_history,
)


def test_classify_pattern_three_snapshot_early_peaker():
    scores = pd.Series([10, 1010, 1011])
    assert classify_pattern(scores) == "early peaker"


def test_classify_pattern_variants():
    assert classify_pattern(pd.Series([10, 20])) == "insufficient data"
    assert classify_pattern(pd.Series([10, 20, 120, 500])) == "late accelerator"
    assert classify_pattern(pd.Series([10, 110, 210, 310])) == "steady climber"
    assert classify_pattern(pd.Series([100, 80, 50])) == "declining"
    assert classify_pattern(pd.Series([50, 50, 50])) == "stagnant"


def test_consistency_rejects_single_flat_and_declining():
    assert _score_consistency(pd.Series([100])) == 0.0
    assert _score_consistency(pd.Series([50, 50, 50])) == 0.0
    assert _score_consistency(pd.Series([100, 90, 80])) == 0.0
    assert _score_consistency(pd.Series([10, 20, 30, 40])) == pytest.approx(1.0)


def test_analyse_history_dedup_and_time_normalization(tmp_path: Path):
    csv_path = tmp_path / "hist.csv"
    csv_path.write_text(
        "\n".join(
            [
                "snapshot_time,subreddit,sort,post_id,title,score,num_comments,created_utc,permalink,url,stickied,rank",
                "2026-01-01T10:00:00+00:00,tech,hot,p1,Fast,10,2,2026-01-01T09:00:00+00:00,/r/tech/p1,https://e.com,0,2",
                "2026-01-01T10:00:00+00:00,tech,hot,p1,Fast,10,2,2026-01-01T09:00:00+00:00,/r/tech/p1,https://e.com,0,2",
                "2026-01-01T11:00:00+00:00,tech,hot,p1,Fast,110,12,2026-01-01T09:00:00+00:00,/r/tech/p1,https://e.com,0,1",
                "2026-01-01T12:00:00+00:00,tech,hot,p1,Fast,210,22,2026-01-01T09:00:00+00:00,/r/tech/p1,https://e.com,0,1",
                "2026-01-01T10:00:00+00:00,tech,hot,p2,Sticky,500,50,2026-01-01T08:00:00+00:00,/r/tech/p2,https://e.com,1,1",
            ]
        ),
        encoding="utf-8",
    )

    frame = load_history(csv_path)
    assert len(frame) == 3  # stickied excluded, duplicate dropped
    analysis = analyse_history(frame)
    assert len(analysis) == 1
    row = analysis.iloc[0]
    assert row["absolute_growth"] == 200
    assert row["velocity_pts_per_hr"] == 100.0
    assert row["comment_growth"] == 20
    assert row["rank_change"] == 1
    assert row["pattern"] == "steady climber"

    out_txt = tmp_path / "nested" / "report.txt"
    out_json = tmp_path / "nested" / "report.json"
    analyse_file(csv_path, out_txt, json_output=out_json)
    assert out_txt.exists()
    assert out_json.exists()
    report = build_report(analysis)
    assert "Fast (+200 pts, 100.0 pts/hr)" in report


def test_stickied_string_false_and_zero_first_score(tmp_path: Path):
    csv_path = tmp_path / "edge.csv"
    csv_path.write_text(
        "\n".join(
            [
                "snapshot_time,subreddit,sort,post_id,title,score,num_comments,stickied",
                "2026-01-01T10:00:00+00:00,tech,hot,p1,ZeroStart,0,1,False",
                "2026-01-01T11:00:00+00:00,tech,hot,p1,ZeroStart,50,5,false",
                "2026-01-01T12:00:00+00:00,tech,hot,p1,ZeroStart,100,9,0",
            ]
        ),
        encoding="utf-8",
    )
    frame = load_history(csv_path)
    assert len(frame) == 3
    analysis = analyse_history(frame)
    assert pd.isna(analysis.iloc[0]["percentage_growth_rate"])
    assert analysis.iloc[0]["trend_r2"] == pytest.approx(1.0)
    assert analysis.iloc[0]["projected_2h_score"] == 200


def test_build_report_empty_dataframe():
    report = build_report(pd.DataFrame())
    assert "No posts available to report." in report
