"""Poll Reddit's public JSON API and persist post snapshots to CSV and SQLite.

The tracker is configurable for multi-hour assignment runs, quick smoke tests,
or multi-subreddit background monitoring.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import logging
import math
from pathlib import Path
import sys
import threading
import time
from typing import Callable, Sequence
import uuid

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

_ROOT = Path(__file__).resolve().parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from storage import (  # noqa: E402
    RedditPost,
    insert_snapshot_rows_db,
    upsert_run,
    write_snapshot_rows,
)


DEFAULT_USER_AGENT = "python:reddit-growth-tracker:v2.0 (by /u/reddit_growth_tracker)"
logger = logging.getLogger("reddit_tracker")


def _safe_int(value: object, default: int = 0) -> int:
    if value is None:
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _safe_float(value: object, default: float = 0.0) -> float:
    if value is None:
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _safe_str(value: object, default: str = "") -> str:
    if value is None:
        return default
    return str(value)


def normalize_subreddit(subreddit: str) -> str:
    """Normalize a subreddit name by stripping whitespace and leading r/ prefixes."""
    cleaned = subreddit.strip().strip("/")
    if cleaned.lower().startswith("r/"):
        cleaned = cleaned[2:]
    cleaned = cleaned.strip("/")
    if not cleaned:
        raise ValueError("Subreddit name cannot be empty.")
    if any(ch.isspace() for ch in cleaned):
        raise ValueError(f"Invalid subreddit name: {subreddit!r}")
    return cleaned


def parse_subreddits(raw: str | Sequence[str]) -> list[str]:
    """Parse comma-separated or list subreddit inputs into unique normalized names."""
    items = [raw] if isinstance(raw, str) else list(raw)
    result: list[str] = []
    seen: set[str] = set()
    for item in items:
        for part in str(item).split(","):
            if not part.strip():
                continue
            name = normalize_subreddit(part)
            key = name.lower()
            if key not in seen:
                seen.add(key)
                result.append(name)
    if not result:
        raise ValueError("At least one valid subreddit must be provided.")
    return result


def build_session(user_agent: str = DEFAULT_USER_AGENT) -> requests.Session:
    """Create a requests Session with connection pooling and Reddit User-Agent."""
    session = requests.Session()
    session.headers.update({"User-Agent": user_agent})
    adapter = HTTPAdapter(max_retries=Retry(total=0))
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    return session


def _retry_delay(response: requests.Response | None, attempt: int) -> float:
    if response is not None:
        retry_after = response.headers.get("Retry-After")
        if retry_after:
            try:
                return max(0.5, min(float(retry_after), 60.0))
            except ValueError:
                pass
    return min(1.5 * (2 ** attempt), 30.0)


def fetch_posts(
    subreddit: str,
    *,
    sort: str = "hot",
    limit: int = 25,
    time_filter: str = "day",
    user_agent: str = DEFAULT_USER_AGENT,
    timeout: int = 20,
    session: requests.Session | None = None,
    max_retries: int = 3,
    stop_event: threading.Event | None = None,
) -> list[RedditPost]:
    """Fetch the current listing from Reddit's public JSON endpoint with interruptible retries."""
    clean_sub = normalize_subreddit(subreddit)
    if limit < 1 or limit > 100:
        raise ValueError("limit must be between 1 and 100.")

    url = f"https://www.reddit.com/r/{clean_sub}/{sort}.json"
    params: dict[str, object] = {"limit": limit}
    if sort in {"top", "controversial"}:
        params["t"] = time_filter

    own_session = session is None
    active_session = session or build_session(user_agent=user_agent)
    retryable_statuses = {429, 500, 502, 503, 504}
    payload: object = None

    try:
        for attempt in range(max_retries + 1):
            if stop_event is not None and stop_event.is_set():
                return []
            response: requests.Response | None = None
            try:
                response = active_session.get(
                    url,
                    headers={"User-Agent": user_agent},
                    params=params,
                    timeout=timeout,
                )
                if response.status_code in retryable_statuses and attempt < max_retries:
                    delay = _retry_delay(response, attempt)
                    logger.warning(
                        "HTTP %d from r/%s; retrying in %.1fs (attempt %d/%d)",
                        response.status_code,
                        clean_sub,
                        delay,
                        attempt + 1,
                        max_retries,
                    )
                    if stop_event is not None:
                        if stop_event.wait(timeout=delay):
                            return []
                    else:
                        time.sleep(delay)
                    continue
                response.raise_for_status()
                payload = response.json()
                break
            except requests.RequestException:
                if attempt >= max_retries:
                    raise
                delay = _retry_delay(response, attempt)
                if stop_event is not None:
                    if stop_event.wait(timeout=delay):
                        return []
                else:
                    time.sleep(delay)
    finally:
        if own_session:
            active_session.close()

    if not isinstance(payload, dict):
        raise ValueError(f"Unexpected Reddit payload type: {type(payload).__name__}")

    posts: list[RedditPost] = []
    children = (payload.get("data") or {}).get("children") or []
    for idx, child in enumerate(children, start=1):
        data = (child or {}).get("data") or {}
        post_id = _safe_str(data.get("id")).strip()
        if not post_id:
            continue
        posts.append(
            RedditPost(
                post_id=post_id,
                title=_safe_str(data.get("title")),
                score=_safe_int(data.get("score"), 0),
                num_comments=_safe_int(data.get("num_comments"), 0),
                created_utc=_safe_float(data.get("created_utc"), 0.0),
                permalink=_safe_str(data.get("permalink")),
                url=_safe_str(data.get("url")),
                rank=idx,
                upvote_ratio=_safe_float(data.get("upvote_ratio"), 0.0),
                stickied=bool(data.get("stickied", False)),
                author=_safe_str(data.get("author")),
                link_flair_text=_safe_str(data.get("link_flair_text")),
            )
        )

    return posts


def compute_snapshot_count(duration_hours: float, interval_minutes: float) -> int:
    """Compute total snapshots without IEEE-754 floor-division drift."""
    total_seconds = max(duration_hours, 0.0) * 3600.0
    interval_seconds = max(interval_minutes, 0.05) * 60.0
    return max(1, int(math.floor((total_seconds / interval_seconds) + 1e-6)) + 1)


def poll_subreddit(
    subreddit: str | Sequence[str],
    *,
    duration_hours: float = 3.0,
    interval_minutes: float = 30.0,
    limit: int = 25,
    sort: str = "hot",
    time_filter: str = "day",
    output_csv: Path | None = Path("post_history.csv"),
    db_path: Path | None = Path("tracker.db"),
    user_agent: str = DEFAULT_USER_AGENT,
    overwrite_csv: bool = False,
    run_id: str | None = None,
    stop_event: threading.Event | None = None,
    on_snapshot: Callable[[dict[str, object]], None] | None = None,
) -> str:
    """Poll one or more subreddits repeatedly and persist each snapshot.

    Returns the run_id for the completed (or stopped) run.
    """
    subreddits = parse_subreddits(subreddit)
    if duration_hours < 0:
        raise ValueError("duration_hours must be >= 0.")
    if interval_minutes <= 0:
        raise ValueError("interval_minutes must be > 0.")
    if limit < 1 or limit > 100:
        raise ValueError("limit must be between 1 and 100.")

    if interval_minutes < 0.05:
        logger.warning(
            "interval_minutes=%.3f is very aggressive and may trigger Reddit 429 rate limits; clamping to 0.05 (3s).",
            interval_minutes,
        )
        interval_minutes = 0.05

    interval_seconds = interval_minutes * 60.0
    snapshot_count = compute_snapshot_count(duration_hours, interval_minutes)
    active_run_id = run_id or f"run-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:6]}"
    started_at = datetime.now(timezone.utc)

    if overwrite_csv and output_csv is not None and output_csv.exists():
        output_csv.unlink()

    if db_path is not None:
        upsert_run(
            db_path,
            run_id=active_run_id,
            subreddits=subreddits,
            sort=sort,
            started_at=started_at,
            status="running",
            duration_hours=duration_hours,
            interval_minutes=interval_minutes,
            limit_count=limit,
            snapshots_completed=0,
            snapshots_total=snapshot_count,
        )

    session = build_session(user_agent=user_agent)
    start_monotonic = time.monotonic()
    completed = 0
    last_error = ""
    final_status = "completed"

    try:
        for index in range(snapshot_count):
            if stop_event is not None and stop_event.is_set():
                final_status = "stopped"
                break

            snapshot_time = datetime.now(timezone.utc)
            total_posts_this_tick = 0

            for sub in subreddits:
                try:
                    posts = fetch_posts(
                        sub,
                        sort=sort,
                        limit=limit,
                        time_filter=time_filter,
                        user_agent=user_agent,
                        session=session,
                        stop_event=stop_event,
                    )
                    if not posts:
                        logger.warning("Snapshot %d/%d: r/%s returned 0 posts.", index + 1, snapshot_count, sub)
                    if output_csv is not None:
                        write_snapshot_rows(
                            output_csv,
                            snapshot_time,
                            posts,
                            sub,
                            sort,
                            run_id=active_run_id,
                        )
                    if db_path is not None:
                        insert_snapshot_rows_db(
                            db_path,
                            snapshot_time,
                            posts,
                            sub,
                            sort,
                            run_id=active_run_id,
                        )
                    total_posts_this_tick += len(posts)
                    logger.info(
                        "Snapshot %d/%d: r/%s (%s) -> %d posts saved",
                        index + 1,
                        snapshot_count,
                        sub,
                        sort,
                        len(posts),
                    )
                except requests.RequestException as exc:
                    last_error = f"r/{sub}: {exc}"
                    logger.error("Snapshot %d/%d failed for r/%s: %s", index + 1, snapshot_count, sub, exc)

            completed = index + 1
            if db_path is not None:
                upsert_run(
                    db_path,
                    run_id=active_run_id,
                    subreddits=subreddits,
                    sort=sort,
                    started_at=started_at,
                    status="running" if completed < snapshot_count else "completed",
                    duration_hours=duration_hours,
                    interval_minutes=interval_minutes,
                    limit_count=limit,
                    snapshots_completed=completed,
                    snapshots_total=snapshot_count,
                    last_error=last_error,
                )

            if on_snapshot is not None:
                on_snapshot(
                    {
                        "run_id": active_run_id,
                        "snapshot_index": completed,
                        "snapshots_total": snapshot_count,
                        "snapshot_time": snapshot_time.isoformat(),
                        "posts_saved": total_posts_this_tick,
                        "last_error": last_error,
                    }
                )

            if index < snapshot_count - 1:
                next_target = start_monotonic + (index + 1) * interval_seconds
                sleep_for = max(0.0, next_target - time.monotonic())
                if stop_event is not None:
                    if stop_event.wait(timeout=sleep_for):
                        final_status = "stopped"
                        break
                elif sleep_for > 0:
                    time.sleep(sleep_for)
    except KeyboardInterrupt:
        final_status = "stopped"
        logger.info("Polling interrupted by user after %d/%d snapshots.", completed, snapshot_count)
    except Exception as exc:
        final_status = "failed"
        last_error = str(exc)
        logger.exception("Polling failed unexpectedly: %s", exc)
        raise
    finally:
        session.close()
        if db_path is not None:
            upsert_run(
                db_path,
                run_id=active_run_id,
                subreddits=subreddits,
                sort=sort,
                started_at=started_at,
                status=final_status,
                duration_hours=duration_hours,
                interval_minutes=interval_minutes,
                limit_count=limit,
                snapshots_completed=completed,
                snapshots_total=snapshot_count,
                last_error=last_error,
            )

    return active_run_id


def build_argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Poll Reddit and persist post snapshots.")
    parser.add_argument(
        "subreddit",
        help="Subreddit(s) to track (without r/ prefix, comma-separated for multiple).",
    )
    parser.add_argument("--duration-hours", type=float, default=3.0)
    parser.add_argument("--interval-minutes", type=float, default=30.0)
    parser.add_argument("--limit", type=int, default=25)
    parser.add_argument("--sort", choices=["hot", "new", "top", "controversial", "rising"], default="hot")
    parser.add_argument("--time-filter", choices=["hour", "day", "week", "month", "year", "all"], default="day")
    parser.add_argument("--output", type=Path, default=Path("post_history.csv"))
    parser.add_argument("--db", type=Path, default=Path("tracker.db"))
    parser.add_argument("--no-db", action="store_true", help="Disable SQLite persistence.")
    parser.add_argument("--overwrite", action="store_true", help="Overwrite output CSV before polling.")
    parser.add_argument("--user-agent", default=DEFAULT_USER_AGENT)
    return parser


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%H:%M:%S",
    )
    args = build_argument_parser().parse_args()
    run_id = poll_subreddit(
        args.subreddit,
        duration_hours=args.duration_hours,
        interval_minutes=args.interval_minutes,
        limit=args.limit,
        sort=args.sort,
        time_filter=args.time_filter,
        output_csv=args.output,
        db_path=None if args.no_db else args.db,
        user_agent=args.user_agent,
        overwrite_csv=args.overwrite,
    )
    logger.info("Finished run %s", run_id)


if __name__ == "__main__":
    main()
