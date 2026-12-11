from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

import server


def test_server_demo_analysis_and_exports(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(server, "DEFAULT_DB_PATH", tmp_path / "tracker.db")
    monkeypatch.setattr(server, "DEFAULT_CSV_PATH", tmp_path / "post_history.csv")

    client = TestClient(server.app)

    assert client.get("/api/health").status_code == 200
    assert client.get("/").status_code == 200

    demo_res = client.post("/api/demo")
    assert demo_res.status_code == 200
    run_id = demo_res.json()["run_id"]

    runs_res = client.get("/api/runs")
    assert runs_res.status_code == 200
    assert any(r["run_id"] == run_id for r in runs_res.json()["runs"])

    analysis_res = client.get(f"/api/analysis?run_id={run_id}")
    assert analysis_res.status_code == 200
    payload = analysis_res.json()
    assert payload["kpis"]["total_posts"] == 10  # 11 demo posts minus 1 stickied
    assert len(payload["trajectories"]) == 10

    assert client.get(f"/api/export/csv?run_id={run_id}").status_code == 200
    assert client.get(f"/api/export/json?run_id={run_id}").status_code == 200
    assert client.get(f"/api/export/report?run_id={run_id}").status_code == 200
