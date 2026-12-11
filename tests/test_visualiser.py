from __future__ import annotations

from pathlib import Path

from visualiser import plot_trajectories


def test_plot_trajectories_creates_nested_png(tmp_path: Path):
    csv_path = tmp_path / "hist.csv"
    csv_path.write_text(
        "\n".join(
            [
                "snapshot_time,subreddit,sort,post_id,title,score,num_comments",
                "2026-01-01T10:00:00+00:00,tech,hot,p1,Post One,10,1",
                "2026-01-01T11:00:00+00:00,tech,hot,p1,Post One,110,15",
                "2026-01-01T12:00:00+00:00,tech,hot,p1,Post One,310,45",
                "2026-01-01T10:00:00+00:00,tech,hot,p2,Single Snapshot Post,55,4",
            ]
        ),
        encoding="utf-8",
    )
    out_png = tmp_path / "charts" / "traj.png"
    result = plot_trajectories(csv_path, out_png)
    assert result == out_png
    assert out_png.exists()
    assert out_png.stat().st_size > 1000
