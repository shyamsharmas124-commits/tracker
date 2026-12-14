"""FastAPI server & background run manager for the Reddit Growth Tracker dashboard."""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
import io
import json
import math
from pathlib import Path
import random
import sys
import threading
import uuid

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
import numpy as np
from pydantic import BaseModel, Field

_ROOT = Path(__file__).resolve().parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from analyser import (  # noqa: E402
    analyse_history,
    build_report,
    load_history,
    load_history_from_db,
)
from storage import (  # noqa: E402
    RedditPost,
    delete_run,
    export_db_to_csv,
    init_db,
    insert_snapshot_rows_db,
    list_runs,
    mark_stale_runs_interrupted,
    upsert_run,
)
from tracker import compute_snapshot_count, parse_subreddits, poll_subreddit  # noqa: E402


DEFAULT_DB_PATH = _ROOT / "tracker.db"
DEFAULT_CSV_PATH = _ROOT / "post_history.csv"
STATIC_DIR = _ROOT / "static"
MAX_CONCURRENT_RUNS = 2


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db(DEFAULT_DB_PATH)
    mark_stale_runs_interrupted(DEFAULT_DB_PATH)
    yield


app = FastAPI(title="Reddit Post Growth Tracker", version="2.1.0", lifespan=lifespan)

if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

_active_runs_lock = threading.Lock()
_active_runs: dict[str, dict[str, object]] = {}


class StartRunRequest(BaseModel):
    subreddits: str = Field(..., min_length=1, description="Comma-separated subreddit names")
    sort: str = Field(default="hot", pattern="^(hot|new|top|controversial|rising)$")
    duration_hours: float = Field(default=0.1, ge=0.0, le=72.0)
    interval_minutes: float = Field(default=0.5, gt=0.0, le=180.0)
    limit: int = Field(default=25, ge=1, le=100)
    time_filter: str = Field(default="day", pattern="^(hour|day|week|month|year|all)$")


def _load_frame(
    *,
    run_id: str | None = None,
    source: str = "db",
    subreddit: str | None = None,
    include_stickied: bool = False,
    db_path: Path | None = None,
    csv_path: Path | None = None,
):
    active_db = db_path if db_path is not None else DEFAULT_DB_PATH
    active_csv = csv_path if csv_path is not None else DEFAULT_CSV_PATH

    if source == "csv":
        if not active_csv.exists():
            raise HTTPException(status_code=404, detail="post_history.csv not found.")
        return load_history(active_csv, subreddit=subreddit, include_stickied=include_stickied)

    if not active_db.exists():
        raise HTTPException(status_code=404, detail="No database found yet. Start a run or load demo data.")
    try:
        return load_history_from_db(
            active_db,
            run_id=run_id,
            subreddit=subreddit,
            include_stickied=include_stickied,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/", response_class=HTMLResponse)
def index() -> FileResponse:
    index_file = STATIC_DIR / "index.html"
    if not index_file.exists():
        raise HTTPException(status_code=404, detail="Frontend assets not found.")
    return FileResponse(index_file)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/runs")
def get_runs() -> dict[str, object]:
    init_db(DEFAULT_DB_PATH)
    runs = list_runs(DEFAULT_DB_PATH)
    has_csv = DEFAULT_CSV_PATH.exists() and DEFAULT_CSV_PATH.stat().st_size > 0
    return {
        "runs": runs,
        "has_csv": has_csv,
    }


@app.post("/api/runs/start")
def start_run(payload: StartRunRequest) -> dict[str, object]:
    try:
        subs = parse_subreddits(payload.subreddits)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    with _active_runs_lock:
        if len(_active_runs) >= MAX_CONCURRENT_RUNS:
            raise HTTPException(
                status_code=409,
                detail=f"Maximum of {MAX_CONCURRENT_RUNS} concurrent tracking runs reached. Stop an active run first.",
            )

        run_id = f"run-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:6]}"
        stop_event = threading.Event()
        interval_min = max(payload.interval_minutes, 0.05)
        snapshot_total = compute_snapshot_count(payload.duration_hours, interval_min)

        # Register in SQLite synchronously before starting thread so /api/runs sees it immediately
        upsert_run(
            DEFAULT_DB_PATH,
            run_id=run_id,
            subreddits=subs,
            sort=payload.sort,
            started_at=datetime.now(timezone.utc),
            status="running",
            duration_hours=payload.duration_hours,
            interval_minutes=interval_min,
            limit_count=payload.limit,
            snapshots_completed=0,
            snapshots_total=snapshot_total,
        )

        def _worker() -> None:
            try:
                poll_subreddit(
                    subs,
                    duration_hours=payload.duration_hours,
                    interval_minutes=payload.interval_minutes,
                    limit=payload.limit,
                    sort=payload.sort,
                    time_filter=payload.time_filter,
                    output_csv=DEFAULT_CSV_PATH,
                    db_path=DEFAULT_DB_PATH,
                    run_id=run_id,
                    stop_event=stop_event,
                )
            except Exception:
                pass
            finally:
                with _active_runs_lock:
                    _active_runs.pop(run_id, None)

        thread = threading.Thread(target=_worker, daemon=True, name=f"tracker-{run_id}")
        _active_runs[run_id] = {"thread": thread, "stop_event": stop_event}
        thread.start()

    return {"run_id": run_id, "subreddits": subs, "status": "running"}


@app.post("/api/runs/{run_id}/stop")
def stop_run(run_id: str) -> dict[str, str]:
    with _active_runs_lock:
        entry = _active_runs.get(run_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="Run is not currently active.")
    stop_event = entry["stop_event"]
    assert isinstance(stop_event, threading.Event)
    stop_event.set()
    return {"run_id": run_id, "status": "stopping"}


@app.delete("/api/runs/{run_id}")
def remove_run(run_id: str) -> dict[str, object]:
    with _active_runs_lock:
        if run_id in _active_runs:
            raise HTTPException(status_code=409, detail="Stop the active run before deleting it.")
    deleted = delete_run(DEFAULT_DB_PATH, run_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Run not found.")
    return {"run_id": run_id, "deleted": True}


@app.post("/api/demo")
def create_demo_run() -> dict[str, object]:
    """Seed a realistic 3-hour multi-post demo dataset into SQLite."""
    run_id = f"demo-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:6]}"
    start_time = datetime.now(timezone.utc) - timedelta(hours=3)
    rng = random.Random(42)

    templates = [
        ("t1", "technology", "Open-weight reasoning model hits state-of-the-art on local hardware", "late_acc", 45, 18),
        ("t2", "technology", "EU passes right-to-repair battery mandate for 2027 devices", "early_peak", 320, 95),
        ("t3", "technology", "Deep dive: How fiber-optic submarine cables survive deep-sea quakes", "steady", 110, 22),
        ("t4", "technology", "Why solid-state EV batteries keep slipping past production targets", "late_acc", 28, 14),
        ("t5", "technology", "Major cloud provider outage disrupts payments across Europe", "early_peak", 580, 210),
        ("t6", "technology", "NASA tests laser optical relay at 200 Mbps from deep space", "steady", 85, 19),
        ("t7", "programming", "Why SQLite in WAL mode handles 50k writes/sec on a single node", "late_acc", 35, 12),
        ("t8", "programming", "Post-mortem: A 1-line regex change caused 40% CPU spike", "steady", 140, 40),
        ("t9", "programming", "Unpopular opinion: Most microservices should be modular monoliths", "early_peak", 210, 165),
        ("t10", "programming", "Old legacy framework release notes (archived thread)", "declining", 95, 8),
        ("t11", "technology", "Weekly Tech Discussion Megathread (Stickied)", "stagnant", 42, 30),
    ]

    upsert_run(
        DEFAULT_DB_PATH,
        run_id=run_id,
        subreddits=["technology", "programming"],
        sort="hot",
        started_at=start_time,
        status="completed",
        duration_hours=3.0,
        interval_minutes=30.0,
        limit_count=25,
        snapshots_completed=7,
        snapshots_total=7,
    )

    for step in range(7):
        snap_time = start_time + timedelta(minutes=30 * step)
        progress = step / 6.0
        by_sub: dict[str, list[RedditPost]] = {"technology": [], "programming": []}

        for idx, (pid, sub, title, kind, base_score, base_comments) in enumerate(templates, start=1):
            if kind == "late_acc":
                score = int(base_score + 1800 * (progress ** 2.6) + rng.randint(0, 25))
                comments = int(base_comments + 320 * (progress ** 2.3))
            elif kind == "early_peak":
                score = int(base_score + 950 * math.sqrt(progress) - 80 * (progress ** 2))
                comments = int(base_comments + 240 * math.sqrt(progress))
            elif kind == "steady":
                score = int(base_score + 680 * progress + rng.randint(-5, 15))
                comments = int(base_comments + 140 * progress)
            elif kind == "declining":
                score = max(1, int(base_score - 12 * step))
                comments = base_comments + (1 if step == 1 else 0)
            else:
                score = base_score
                comments = base_comments

            created_ts = (start_time - timedelta(minutes=25 + idx * 18)).timestamp()
            by_sub[sub].append(
                RedditPost(
                    post_id=pid,
                    title=title,
                    score=score,
                    num_comments=comments,
                    created_utc=created_ts,
                    permalink=f"/r/{sub}/comments/{pid}/",
                    url=f"https://www.reddit.com/r/{sub}/comments/{pid}/",
                    rank=idx,
                    upvote_ratio=round(0.84 + rng.uniform(-0.06, 0.12), 2),
                    stickied=(pid == "t11"),
                    author=f"demo_user_{idx}",
                    link_flair_text="Discussion" if sub == "programming" else "News",
                )
            )

        for sub, posts in by_sub.items():
            posts_sorted = sorted(posts, key=lambda p: p.score, reverse=True)
            ranked = [
                RedditPost(
                    post_id=p.post_id,
                    title=p.title,
                    score=p.score,
                    num_comments=p.num_comments,
                    created_utc=p.created_utc,
                    permalink=p.permalink,
                    url=p.url,
                    rank=r_idx,
                    upvote_ratio=p.upvote_ratio,
                    stickied=p.stickied,
                    author=p.author,
                    link_flair_text=p.link_flair_text,
                )
                for r_idx, p in enumerate(posts_sorted, start=1)
            ]
            insert_snapshot_rows_db(
                DEFAULT_DB_PATH,
                snap_time,
                ranked,
                sub,
                "hot",
                run_id=run_id,
            )

    return {"run_id": run_id, "status": "completed", "snapshots": 7}


@app.get("/api/analysis")
def get_analysis(
    run_id: str | None = Query(default=None),
    source: str = Query(default="db", pattern="^(db|csv)$"),
    subreddit: str | None = Query(default=None),
    include_stickied: bool = Query(default=False),
) -> dict[str, object]:
    frame = _load_frame(
        run_id=run_id,
        source=source,
        subreddit=subreddit,
        include_stickied=include_stickied,
    )
    analysis = analyse_history(frame)

    trajectories: dict[str, list[dict[str, object]]] = {}
    group_cols = ["subreddit", "post_id"] if frame["subreddit"].astype(bool).any() else ["post_id"]
    for _, group in frame.groupby(group_cols, sort=False):
        group = group.sort_values("snapshot_time")
        sub_name = str(group["subreddit"].iloc[0])
        pid = str(group["post_id"].iloc[0])
        post_key = f"{sub_name}:{pid}"
        first_score = int(group["score"].iloc[0])
        created_raw = str(group["created_utc"].iloc[0]).strip()
        created_dt = None
        if created_raw:
            import pandas as pd
            parsed = pd.to_datetime(created_raw, utc=True, errors="coerce")
            if pd.notna(parsed):
                created_dt = parsed

        pts: list[dict[str, object]] = []
        prev_score = first_score
        prev_time = group["snapshot_time"].iloc[0]
        for idx, (_, row) in enumerate(group.iterrows()):
            ts = row["snapshot_time"]
            sc = int(row["score"])
            dt_hr = max((ts - prev_time).total_seconds() / 3600.0, 1e-6)
            vel = ((sc - prev_score) / dt_hr) if idx > 0 else 0.0
            age_hr = max((ts - created_dt).total_seconds() / 3600.0, 0.0) if created_dt is not None else 0.0
            pts.append(
                {
                    "snapshot_time": ts.isoformat(),
                    "score": sc,
                    "net_gain": sc - first_score,
                    "velocity": round(vel, 2),
                    "num_comments": int(row["num_comments"]),
                    "rank": int(row["rank"]),
                    "post_age_hours": round(age_hr, 2),
                }
            )
            prev_score = sc
            prev_time = ts
        trajectories[post_key] = pts

    subreddits = sorted({str(s) for s in frame["subreddit"].unique() if str(s)})
    clean_analysis = analysis.replace({np.nan: None})
    records = clean_analysis.to_dict(orient="records")
    for rec in records:
        rec["post_key"] = f"{rec.get('subreddit', '')}:{rec['post_id']}"

    growing = analysis[analysis["absolute_growth"] > 0]
    consistent_pool = growing if not growing.empty else analysis
    top_consistent = consistent_pool.sort_values(
        ["consistency", "absolute_growth"], ascending=[False, False]
    ).iloc[0]
    top_velocity = analysis.sort_values("velocity_pts_per_hr", ascending=False).iloc[0]

    kpis = {
        "total_posts": int(len(analysis)),
        "late_accelerators": int((analysis["pattern"] == "late accelerator").sum()),
        "early_peakers": int((analysis["pattern"] == "early peaker").sum()),
        "steady_climbers": int((analysis["pattern"] == "steady climber").sum()),
        "fastest_post": {
            "title": str(analysis.iloc[0]["title"]),
            "absolute_growth": int(analysis.iloc[0]["absolute_growth"]),
            "velocity_pts_per_hr": float(analysis.iloc[0]["velocity_pts_per_hr"]),
        },
        "highest_velocity_post": {
            "title": str(top_velocity["title"]),
            "velocity_pts_per_hr": float(top_velocity["velocity_pts_per_hr"]),
        },
        "most_consistent_post": {
            "title": str(top_consistent["title"]),
            "consistency": float(top_consistent["consistency"]),
            "absolute_growth": int(top_consistent["absolute_growth"]),
        },
    }

    subreddit_benchmarks = []
    if len(subreddits) > 1:
        for sub_name, sub_group in analysis.groupby("subreddit", sort=False):
            top_row = sub_group.sort_values("absolute_growth", ascending=False).iloc[0]
            subreddit_benchmarks.append(
                {
                    "subreddit": str(sub_name),
                    "post_count": int(len(sub_group)),
                    "median_velocity": round(float(sub_group["velocity_pts_per_hr"].median()), 2),
                    "avg_growth": round(float(sub_group["absolute_growth"].mean()), 1),
                    "top_title": str(top_row["title"]),
                    "top_growth": int(top_row["absolute_growth"]),
                }
            )

    return {
        "kpis": kpis,
        "subreddits": subreddits,
        "subreddit_benchmarks": subreddit_benchmarks,
        "posts": records,
        "trajectories": trajectories,
    }


@app.get("/api/export/csv")
def export_csv(
    run_id: str | None = Query(default=None),
    source: str = Query(default="db", pattern="^(db|csv)$"),
    subreddit: str | None = Query(default=None),
):
    import csv
    from storage import CSV_FIELDNAMES, load_snapshots_db

    if source == "csv":
        if not DEFAULT_CSV_PATH.exists():
            raise HTTPException(status_code=404, detail="post_history.csv not found.")
        if not subreddit:
            return FileResponse(DEFAULT_CSV_PATH, filename="post_history.csv", media_type="text/csv")
        with DEFAULT_CSV_PATH.open("r", newline="", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            filtered = [r for r in reader if r.get("subreddit", "").strip().lower() == subreddit.strip().lower()]
        if not filtered:
            raise HTTPException(status_code=404, detail=f"No CSV rows found for r/{subreddit}.")
        tmp_io = io.StringIO()
        writer = csv.DictWriter(tmp_io, fieldnames=CSV_FIELDNAMES)
        writer.writeheader()
        for row in filtered:
            writer.writerow({field: row.get(field, "") for field in CSV_FIELDNAMES})
        tmp_io.seek(0)
        return StreamingResponse(
            iter([tmp_io.getvalue()]),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{subreddit}.csv"'},
        )

    tmp_io = io.StringIO()
    rows = load_snapshots_db(DEFAULT_DB_PATH, run_id=run_id, subreddit=subreddit)
    if not rows:
        raise HTTPException(status_code=404, detail="No rows found to export.")
    writer = csv.DictWriter(tmp_io, fieldnames=CSV_FIELDNAMES)
    writer.writeheader()
    for row in rows:
        writer.writerow({field: row.get(field, "") for field in CSV_FIELDNAMES})
    tmp_io.seek(0)
    filename = f"{run_id or 'snapshots'}{f'-{subreddit}' if subreddit else ''}.csv"
    return StreamingResponse(
        iter([tmp_io.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get("/api/export/json")
def export_json(
    run_id: str | None = Query(default=None),
    source: str = Query(default="db", pattern="^(db|csv)$"),
    subreddit: str | None = Query(default=None),
) -> JSONResponse:
    frame = _load_frame(run_id=run_id, source=source, subreddit=subreddit)
    analysis = analyse_history(frame).replace({np.nan: None})
    return JSONResponse(
        content=analysis.to_dict(orient="records"),
        headers={"Content-Disposition": 'attachment; filename="growth_analysis.json"'},
    )


@app.get("/api/export/report")
def export_report(
    run_id: str | None = Query(default=None),
    source: str = Query(default="db", pattern="^(db|csv)$"),
    subreddit: str | None = Query(default=None),
) -> PlainTextResponse:
    frame = _load_frame(run_id=run_id, source=source, subreddit=subreddit)
    analysis = analyse_history(frame)
    report = build_report(analysis)
    return PlainTextResponse(
        content=report,
        headers={"Content-Disposition": 'attachment; filename="growth_analysis.txt"'},
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("server:app", host="127.0.0.1", port=8000, reload=False)
