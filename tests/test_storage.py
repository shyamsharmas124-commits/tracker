from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from storage import (
    RedditPost,
    export_db_to_csv,
    insert_snapshot_rows_db,
    list_runs,
    load_snapshots_db,
    upsert_run,
)


def test_sqlite_roundtrip_and_csv_export(tmp_path: Path):
    db_path = tmp_path / "test.db"
    now = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
    upsert_run(
        db_path,
        run_id="run-1",
        subreddits=["technology"],
        sort="hot",
        started_at=now,
        status="completed",
        duration_hours=1.0,
        interval_minutes=30.0,
        limit_count=10,
        snapshots_completed=1,
        snapshots_total=1,
    )
    runs = list_runs(db_path)
    assert len(runs) == 1
    assert runs[0]["run_id"] == "run-1"

    post = RedditPost(
        post_id="x1",
        title="SQLite test",
        score=99,
        num_comments=12,
        created_utc=1700000000.0,
        permalink="/r/technology/comments/x1/",
        url="https://example.com",
        rank=1,
    )
    inserted = insert_snapshot_rows_db(db_path, now, [post], "technology", "hot", run_id="run-1")
    assert inserted == 1

    rows = load_snapshots_db(db_path, run_id="run-1")
    assert len(rows) == 1
    assert rows[0]["score"] == 99

    out_csv = tmp_path / "exported.csv"
    exported = export_db_to_csv(db_path, out_csv, run_id="run-1")
    assert exported == 1
    assert out_csv.exists()
