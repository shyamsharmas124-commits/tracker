from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from storage import RedditPost, write_snapshot_rows
from tracker import compute_snapshot_count, fetch_posts, normalize_subreddit, parse_subreddits


def test_normalize_and_parse_subreddits():
    assert normalize_subreddit("r/technology") == "technology"
    assert normalize_subreddit(" /r/Programming/ ") == "Programming"
    assert parse_subreddits("r/technology, programming, technology") == ["technology", "programming"]
    with pytest.raises(ValueError):
        normalize_subreddit("   ")


def test_fetch_posts_handles_null_fields_and_missing_ids():
    mock_session = MagicMock()
    mock_response = MagicMock()
    mock_response.json.return_value = {
        "data": {
            "children": [
                {
                    "data": {
                        "id": "abc123",
                        "title": None,
                        "score": None,
                        "num_comments": None,
                        "created_utc": None,
                        "permalink": "/r/test/comments/abc123/",
                        "url": "https://example.com",
                        "stickied": True,
                    }
                },
                {"data": {"id": "", "title": "skip me"}},
            ]
        }
    }
    mock_session.get.return_value = mock_response

    posts = fetch_posts("r/test", limit=10, session=mock_session)
    assert len(posts) == 1
    assert posts[0].post_id == "abc123"
    assert posts[0].title == ""
    assert posts[0].score == 0
    assert posts[0].num_comments == 0
    assert posts[0].stickied is True


def test_fetch_posts_validates_limit():
    with pytest.raises(ValueError):
        fetch_posts("technology", limit=0)
    with pytest.raises(ValueError):
        fetch_posts("technology", limit=101)


def test_write_snapshot_rows_writes_header_on_empty_file(tmp_path: Path):
    csv_path = tmp_path / "empty.csv"
    csv_path.write_text("", encoding="utf-8")

    post = RedditPost(
        post_id="p1",
        title="Hello",
        score=42,
        num_comments=5,
        created_utc=1700000000.0,
        permalink="/r/tech/comments/p1/",
        url="https://example.com",
        rank=1,
    )
    ts = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
    count = write_snapshot_rows(csv_path, ts, [post], "technology", "hot", run_id="r1")
    assert count == 1
    lines = csv_path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    assert lines[0].startswith("run_id,snapshot_time,subreddit")


def test_fetch_posts_handles_null_data_object():
    mock_session = MagicMock()
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {"data": None}
    mock_session.get.return_value = mock_response

    assert fetch_posts("technology", session=mock_session) == []


def test_compute_snapshot_count_float_precision():
    assert compute_snapshot_count(0.3, 6.0) == 4
    assert compute_snapshot_count(3.0, 30.0) == 7
    assert compute_snapshot_count(0.0, 30.0) == 1
