"""SQLite and CSV persistence layer for Reddit post snapshots."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
from typing import Iterable


CSV_FIELDNAMES = [
    "run_id",
    "snapshot_time",
    "subreddit",
    "sort",
    "rank",
    "post_id",
    "title",
    "author",
    "score",
    "upvote_ratio",
    "num_comments",
    "stickied",
    "link_flair_text",
    "created_utc",
    "permalink",
    "url",
]


@dataclass(frozen=True)
class RedditPost:
    post_id: str
    title: str
    score: int
    num_comments: int
    created_utc: float
    permalink: str
    url: str
    rank: int = 0
    upvote_ratio: float = 0.0
    stickied: bool = False
    author: str = ""
    link_flair_text: str = ""


def _format_created_utc(created_utc: float) -> str:
    if not created_utc:
        return ""
    return datetime.fromtimestamp(created_utc, tz=timezone.utc).isoformat()


def write_snapshot_rows(
    csv_path: Path,
    snapshot_time: datetime,
    posts: Iterable[RedditPost],
    subreddit: str,
    sort: str,
    *,
    run_id: str = "",
) -> int:
    """Append a single snapshot to the tracking CSV. Returns number of rows written."""
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    needs_header = not csv_path.exists() or csv_path.stat().st_size == 0

    rows_written = 0
    with csv_path.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDNAMES)
        if needs_header:
            writer.writeheader()
        for post in posts:
            writer.writerow(
                {
                    "run_id": run_id,
                    "snapshot_time": snapshot_time.isoformat(),
                    "subreddit": subreddit,
                    "sort": sort,
                    "rank": post.rank,
                    "post_id": post.post_id,
                    "title": post.title,
                    "author": post.author,
                    "score": post.score,
                    "upvote_ratio": post.upvote_ratio,
                    "num_comments": post.num_comments,
                    "stickied": int(post.stickied),
                    "link_flair_text": post.link_flair_text,
                    "created_utc": _format_created_utc(post.created_utc),
                    "permalink": (
                        post.permalink
                        if post.permalink.startswith("http")
                        else (f"https://www.reddit.com{post.permalink}" if post.permalink else "")
                    ),
                    "url": post.url,
                }
            )
            rows_written += 1
    return rows_written


def init_db(db_path: Path) -> None:
    """Initialise the SQLite database schema if it does not exist."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_path) as conn:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS runs (
                run_id TEXT PRIMARY KEY,
                subreddits TEXT NOT NULL,
                sort TEXT NOT NULL,
                started_at TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'running',
                duration_hours REAL NOT NULL,
                interval_minutes REAL NOT NULL,
                limit_count INTEGER NOT NULL,
                snapshots_completed INTEGER NOT NULL DEFAULT 0,
                snapshots_total INTEGER NOT NULL DEFAULT 1,
                last_error TEXT DEFAULT ''
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id TEXT NOT NULL,
                snapshot_time TEXT NOT NULL,
                subreddit TEXT NOT NULL,
                sort TEXT NOT NULL,
                rank INTEGER NOT NULL DEFAULT 0,
                post_id TEXT NOT NULL,
                title TEXT NOT NULL,
                author TEXT NOT NULL DEFAULT '',
                score INTEGER NOT NULL,
                upvote_ratio REAL NOT NULL DEFAULT 0.0,
                num_comments INTEGER NOT NULL,
                stickied INTEGER NOT NULL DEFAULT 0,
                link_flair_text TEXT NOT NULL DEFAULT '',
                created_utc TEXT NOT NULL DEFAULT '',
                permalink TEXT NOT NULL DEFAULT '',
                url TEXT NOT NULL DEFAULT '',
                UNIQUE(run_id, snapshot_time, subreddit, sort, post_id)
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_snapshots_run_post ON snapshots(run_id, post_id, snapshot_time)"
        )
        conn.commit()


def upsert_run(
    db_path: Path,
    *,
    run_id: str,
    subreddits: list[str],
    sort: str,
    started_at: datetime,
    status: str,
    duration_hours: float,
    interval_minutes: float,
    limit_count: int,
    snapshots_completed: int = 0,
    snapshots_total: int = 1,
    last_error: str = "",
) -> None:
    """Create or update a tracking run record."""
    init_db(db_path)
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO runs (
                run_id, subreddits, sort, started_at, status,
                duration_hours, interval_minutes, limit_count,
                snapshots_completed, snapshots_total, last_error
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(run_id) DO UPDATE SET
                status = excluded.status,
                snapshots_completed = excluded.snapshots_completed,
                snapshots_total = excluded.snapshots_total,
                last_error = excluded.last_error
            """,
            (
                run_id,
                ",".join(subreddits),
                sort,
                started_at.isoformat(),
                status,
                duration_hours,
                interval_minutes,
                limit_count,
                snapshots_completed,
                snapshots_total,
                last_error,
            ),
        )
        conn.commit()


def insert_snapshot_rows_db(
    db_path: Path,
    snapshot_time: datetime,
    posts: Iterable[RedditPost],
    subreddit: str,
    sort: str,
    *,
    run_id: str,
) -> int:
    """Insert a batch of snapshot rows into SQLite."""
    init_db(db_path)
    records = [
        (
            run_id,
            snapshot_time.isoformat(),
            subreddit,
            sort,
            post.rank,
            post.post_id,
            post.title,
            post.author,
            post.score,
            post.upvote_ratio,
            post.num_comments,
            int(post.stickied),
            post.link_flair_text,
            _format_created_utc(post.created_utc),
            (
                post.permalink
                if post.permalink.startswith("http")
                else (f"https://www.reddit.com{post.permalink}" if post.permalink else "")
            ),
            post.url,
        )
        for post in posts
    ]
    if not records:
        return 0
    with sqlite3.connect(db_path) as conn:
        conn.executemany(
            """
            INSERT OR IGNORE INTO snapshots (
                run_id, snapshot_time, subreddit, sort, rank, post_id, title,
                author, score, upvote_ratio, num_comments, stickied,
                link_flair_text, created_utc, permalink, url
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            records,
        )
        conn.commit()
    return len(records)


def list_runs(db_path: Path) -> list[dict[str, object]]:
    """Return all recorded tracking runs, newest first."""
    if not db_path.exists():
        return []
    init_db(db_path)
    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT * FROM runs ORDER BY started_at DESC"
        ).fetchall()
    return [dict(row) for row in rows]


def mark_stale_runs_interrupted(db_path: Path) -> int:
    """Mark any leftover 'running' runs as 'interrupted' on server startup."""
    if not db_path.exists():
        return 0
    init_db(db_path)
    with sqlite3.connect(db_path) as conn:
        cursor = conn.execute(
            "UPDATE runs SET status = 'interrupted', last_error = 'Server restarted while run was active' "
            "WHERE status = 'running'"
        )
        conn.commit()
        return int(cursor.rowcount)


def delete_run(db_path: Path, run_id: str) -> bool:
    """Delete a run and all its snapshots from SQLite."""
    if not db_path.exists():
        return False
    init_db(db_path)
    with sqlite3.connect(db_path) as conn:
        conn.execute("DELETE FROM snapshots WHERE run_id = ?", (run_id,))
        cursor = conn.execute("DELETE FROM runs WHERE run_id = ?", (run_id,))
        conn.commit()
        return cursor.rowcount > 0


def load_snapshots_db(
    db_path: Path,
    *,
    run_id: str | None = None,
    subreddit: str | None = None,
) -> list[dict[str, object]]:
    """Load snapshot rows from SQLite as a list of dicts."""
    if not db_path.exists():
        return []
    init_db(db_path)
    query = "SELECT * FROM snapshots WHERE 1=1"
    params: list[object] = []
    if run_id:
        query += " AND run_id = ?"
        params.append(run_id)
    if subreddit:
        query += " AND subreddit = ?"
        params.append(subreddit)
    query += " ORDER BY snapshot_time ASC, rank ASC"
    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(query, params).fetchall()
    return [dict(row) for row in rows]


def export_db_to_csv(db_path: Path, csv_path: Path, *, run_id: str | None = None) -> int:
    """Export snapshots from SQLite into a CSV file."""
    rows = load_snapshots_db(db_path, run_id=run_id)
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDNAMES)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in CSV_FIELDNAMES})
    return len(rows)
