from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from fastapi.testclient import TestClient

import server
from storage import mark_stale_runs_interrupted, upsert_run


def test_server_demo_analysis_and_exports(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(server, "DEFAULT_DB_PATH", tmp_path / "tracker.db")
    monkeypatch.setattr(server, "DEFAULT_CSV_PATH", tmp_path / "post_history.csv")

    client = TestClient(server.app)

    assert client.get("/api/health").status_code == 200
    assert client.get("/").status_code == 200

    demo_1 = client.post("/api/demo")
    demo_2 = client.post("/api/demo")
    assert demo_1.status_code == 200
    assert demo_2.status_code == 200
    assert demo_1.json()["run_id"] != demo_2.json()["run_id"]
    run_id = demo_1.json()["run_id"]

    runs_res = client.get("/api/runs")
    assert runs_res.status_code == 200
    assert any(r["run_id"] == run_id for r in runs_res.json()["runs"])

    analysis_res = client.get(f"/api/analysis?run_id={run_id}")
    assert analysis_res.status_code == 200
    payload = analysis_res.json()
    assert payload["kpis"]["total_posts"] == 10  # 11 demo posts minus 1 stickied
    assert len(payload["trajectories"]) == 10
    assert "post_key" in payload["posts"][0]

    # Filtered CSV export should only include requested subreddit
    csv_res = client.get(f"/api/export/csv?run_id={run_id}&subreddit=programming")
    assert csv_res.status_code == 200
    assert "technology" not in csv_res.text

    assert client.get(f"/api/export/json?run_id={run_id}").status_code == 200
    assert client.get(f"/api/export/report?run_id={run_id}").status_code == 200

    # Delete run endpoint
    del_res = client.delete(f"/api/runs/{run_id}")
    assert del_res.status_code == 200
    assert del_res.json()["deleted"] is True


def test_stale_running_runs_marked_interrupted(tmp_path: Path):
    db_path = tmp_path / "stale.db"
    upsert_run(
        db_path,
        run_id="stale-1",
        subreddits=["technology"],
        sort="hot",
        started_at=datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc),
        status="running",
        duration_hours=1.0,
        interval_minutes=10.0,
        limit_count=10,
    )
    updated = mark_stale_runs_interrupted(db_path)
    assert updated == 1
