"""Poll Reddit's public JSON API and persist post snapshots to CSV.

The tracker is intentionally configurable so the same code can be used for the
full 3-hour assignment run or for shorter local smoke tests.
"""

from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
import time
from typing import Iterable

import requests


DEFAULT_USER_AGENT = "reddit-growth-tracker/1.0"


@dataclass(frozen=True)
class RedditPost:
    post_id: str
    title: str
    score: int
    num_comments: int
    created_utc: float
    permalink: str
    url: str


def fetch_posts(
    subreddit: str,
    *,
    sort: str = "hot",
    limit: int = 25,
    time_filter: str = "day",
    user_agent: str = DEFAULT_USER_AGENT,
    timeout: int = 20,
) -> list[RedditPost]:
    """Fetch the current listing from Reddit's public JSON endpoint."""

    url = f"https://www.reddit.com/r/{subreddit}/{sort}.json"
    headers = {"User-Agent": user_agent}
    params = {"limit": limit}
    if sort in {"top", "controversial"}:
        params["t"] = time_filter

    response = requests.get(url, headers=headers, params=params, timeout=timeout)
    response.raise_for_status()
    payload = response.json()

    posts: list[RedditPost] = []
    for child in payload.get("data", {}).get("children", []):
        data = child.get("data", {})
        posts.append(
            RedditPost(
                post_id=str(data.get("id", "")),
                title=str(data.get("title", "")),
                score=int(data.get("score", 0)),
                num_comments=int(data.get("num_comments", 0)),
                created_utc=float(data.get("created_utc", 0.0)),
                permalink=str(data.get("permalink", "")),
                url=str(data.get("url", "")),
            )
        )

    return [post for post in posts if post.post_id]


def write_snapshot_rows(
    csv_path: Path,
    snapshot_time: datetime,
    posts: Iterable[RedditPost],
    subreddit: str,
    sort: str,
) -> None:
    """Append a single snapshot to the tracking CSV."""

    csv_path.parent.mkdir(parents=True, exist_ok=True)
    file_exists = csv_path.exists()
    fieldnames = [
        "snapshot_time",
        "subreddit",
        "sort",
        "post_id",
        "title",
        "score",
        "num_comments",
        "created_utc",
        "permalink",
        "url",
    ]

    with csv_path.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        if not file_exists:
            writer.writeheader()
        for post in posts:
            writer.writerow(
                {
                    "snapshot_time": snapshot_time.isoformat(),
                    "subreddit": subreddit,
                    "sort": sort,
                    "post_id": post.post_id,
                    "title": post.title,
                    "score": post.score,
                    "num_comments": post.num_comments,
                    "created_utc": datetime.fromtimestamp(post.created_utc, tz=timezone.utc).isoformat()
                    if post.created_utc
                    else "",
                    "permalink": f"https://www.reddit.com{post.permalink}" if post.permalink else "",
                    "url": post.url,
                }
            )


def poll_subreddit(
    subreddit: str,
    *,
    duration_hours: float = 3.0,
    interval_minutes: float = 30.0,
    limit: int = 25,
    sort: str = "hot",
    time_filter: str = "day",
    output_csv: Path = Path("post_history.csv"),
    user_agent: str = DEFAULT_USER_AGENT,
) -> None:
    """Poll Reddit repeatedly and append each snapshot to the history CSV."""

    total_seconds = max(duration_hours, 0.0) * 3600.0
    interval_seconds = max(interval_minutes, 0.1) * 60.0
    snapshot_count = max(1, int(total_seconds // interval_seconds) + 1)

    for index in range(snapshot_count):
        snapshot_time = datetime.now(timezone.utc)
        posts = fetch_posts(
            subreddit,
            sort=sort,
            limit=limit,
            time_filter=time_filter,
            user_agent=user_agent,
        )
        write_snapshot_rows(output_csv, snapshot_time, posts, subreddit, sort)

        if index < snapshot_count - 1:
            time.sleep(interval_seconds)


def build_argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Poll Reddit and persist post snapshots.")
    parser.add_argument("subreddit", help="Subreddit to track, without the r/ prefix.")
    parser.add_argument("--duration-hours", type=float, default=3.0)
    parser.add_argument("--interval-minutes", type=float, default=30.0)
    parser.add_argument("--limit", type=int, default=25)
    parser.add_argument("--sort", choices=["hot", "new", "top", "controversial"], default="hot")
    parser.add_argument("--time-filter", choices=["hour", "day", "week", "month", "year", "all"], default="day")
    parser.add_argument("--output", type=Path, default=Path("post_history.csv"))
    parser.add_argument("--user-agent", default=DEFAULT_USER_AGENT)
    return parser


def main() -> None:
    args = build_argument_parser().parse_args()
    poll_subreddit(
        args.subreddit,
        duration_hours=args.duration_hours,
        interval_minutes=args.interval_minutes,
        limit=args.limit,
        sort=args.sort,
        time_filter=args.time_filter,
        output_csv=args.output,
        user_agent=args.user_agent,
    )


if __name__ == "__main__":
    main()