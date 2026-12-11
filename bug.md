# Bug Audit Report

Deep audit of `tracker.py`, `analyser.py`, `visualiser.py`, and `README.md`.

---

## Critical / High-Severity Bugs

### 1. Broken Half-Splitting & Skipped Data Point in `classify_pattern()`
- **Location:** `analyser.py` (lines 35–47)
- **Code:**
  ```python
  midpoint = len(scores) // 2
  first_half_growth = float(scores.iloc[midpoint - 1] - scores.iloc[0]) if midpoint > 0 else 0.0
  second_half_growth = float(scores.iloc[-1] - scores.iloc[midpoint])
  ```
- **Bug:**
  1. **Skipped transition:** `first_half_growth` ends at `midpoint - 1` and `second_half_growth` starts at `midpoint`. The growth between `scores.iloc[midpoint - 1]` and `scores.iloc[midpoint]` is completely dropped.
  2. **3-snapshot failure:** When `len(scores) == 3`, `midpoint = 1`, so `first_half_growth = scores.iloc[0] - scores.iloc[0] = 0.0` *always*. Any 3-snapshot post with `second_half_growth > 0` is classified as `"late accelerator"`, even if it jumped +1000 in the first interval and +1 in the second (e.g., `[10, 1010, 1011]`).
  3. **Negative growth misclassification:** If `first_half_growth < 0` (e.g., `-10`) and `second_half_growth == 0`, `0 > (-10) * 1.25` evaluates to `True`, misclassifying a declining-then-flat post as `"late accelerator"`.

### 2. No HTTP Error Handling, Retries, or Rate-Limit Backoff in `tracker.py`
- **Location:** `tracker.py` (lines 51–52, 139–145)
- **Bug:** `fetch_posts()` calls `requests.get()` and `response.raise_for_status()` with no `try/except`, no retry logic, and no `HTTP 429` (`Retry-After`) handling. A single transient network error, timeout, or Reddit rate-limit response at any point during a 3-hour run crashes the entire process and aborts remaining snapshots.

### 3. `None` Values in Reddit JSON Payload Cause `TypeError` Crash
- **Location:** `tracker.py` (lines 60–66)
- **Code:**
  ```python
  score=int(data.get("score", 0)),
  num_comments=int(data.get("num_comments", 0)),
  created_utc=float(data.get("created_utc", 0.0)),
  ```
- **Bug:** `dict.get(key, default)` only returns `default` when `key` is absent, not when the key is present with value `null` (`None`). If Reddit returns `"score": null` or `"num_comments": null`, `int(None)` raises `TypeError` and crashes the poll. Similarly, `str(data.get("title", ""))` produces the literal string `"None"` if `"title": null`.

### 4. Empty CSV File Skips Header Creation and Corrupts Data
- **Location:** `tracker.py` (lines 83–100)
- **Bug:** `file_exists = csv_path.exists()` only checks path existence, not whether the file is non-empty (`csv_path.stat().st_size > 0`). If an empty 0-byte `post_history.csv` exists (e.g., from an interrupted run or pre-created file), `writer.writeheader()` is skipped, creating a headerless CSV that crashes `analyser.py` with `KeyError`.

---

## Medium-Severity Bugs

### 5. Declining Posts and 1-Snapshot Posts Win "Most Consistent Post"
- **Location:** `analyser.py` (lines 21–32, 104)
- **Bug:**
  1. `_score_consistency()` returns `1.0` when `deltas.empty` (i.e., posts with only 1 snapshot) and when `mean_delta == 0 and std_delta == 0` (flat 0-growth posts).
  2. `coefficient = abs(std_delta / mean_delta)` takes `abs()`, so a post that steadily *loses* 10 points every interval (`deltas = [-10, -10, -10]`) gets `consistency = 1.0`.
  3. `build_report()` sorts by `consistency` alone (`frame.sort_values('consistency', ascending=False).iloc[0]`), so a 1-snapshot post or a flat/declining post beats genuinely consistent growing posts.

### 6. Time-Unaware Metrics When Posts Drop Out and Reappear
- **Location:** `analyser.py` (lines 54–62)
- **Bug:** `deltas = scores.diff().dropna()` and `acceleration = deltas.diff().dropna().mean()` treat every consecutive row for a `post_id` as equally spaced in time. If a post falls out of the top 25 `/hot` listing for 2 hours and then reappears, a 2-hour delta is compared directly against 30-minute deltas, distorting `acceleration`, `consistency`, and `pattern`.

### 7. Duplicate `(post_id, snapshot_time)` Rows Not Deduplicated
- **Location:** `analyser.py` (lines 17, 53–54)
- **Bug:** If `post_history.csv` contains duplicate rows for the same `post_id` and `snapshot_time` (e.g., from overlapping runs or Reddit listing quirks), `analyse_history()` counts them as separate snapshots, inflating `snapshot_count` and skewing `deltas` (`0` delta) and `consistency`.

### 8. `README.md` Smoke Test Clamped Silently & Fires 61 Requests
- **Location:** `README.md` (line 36), `tracker.py` (lines 134–135)
- **Bug:** `README.md` instructs `python tracker.py technology --duration-hours 0.1 --interval-minutes 0.05 --limit 10`. However, `tracker.py` silently clamps `interval_minutes` to `max(interval_minutes, 0.1)` (6 seconds instead of 3 seconds), resulting in `int(360 // 6) + 1 = 61` requests over 6 minutes—which is very likely to trigger Reddit rate limits for a "quick smoke test".

### 9. Inconsistent Sorting Between `analyse_history()` and `build_report()`
- **Location:** `analyser.py` (lines 85–88, 93, 103)
- **Bug:** `build_report()` prints `frame.iloc[0]` as `"Fastest growth post"` (relying on `analyse_history()`'s multi-column sort `["absolute_growth", "consistency", "percentage_growth_rate"]`), while `fastest = frame.sort_values("absolute_growth", ascending=False).head(5)` sorts only by `absolute_growth`. On ties, `fastest.iloc[0]` and `frame.iloc[0]` can disagree.

### 10. Missing Parent Directory Creation in `analyser.py` and `visualiser.py`
- **Location:** `analyser.py` (line 139), `visualiser.py` (line 50)
- **Bug:** `tracker.py` calls `csv_path.parent.mkdir(parents=True, exist_ok=True)`, but `analyser.py` (`output_path.write_text(...)`) and `visualiser.py` (`fig.savefig(output_path, ...)`) do not. Passing `--output out/report.txt` or `--output out/chart.png` crashes with `FileNotFoundError` if `out/` does not exist.

### 11. All Highlighted Trajectories Share One Color with No Legend
- **Location:** `visualiser.py` (lines 31–43)
- **Bug:** Every highlighted post (up to 8 lines) is plotted with `color="#d1495b"` and no legend. When lines cross, it is impossible to distinguish which trajectory belongs to which post.

### 12. Overlapping Text Labels in `visualiser.py`
- **Location:** `visualiser.py` (lines 36–43)
- **Bug:** `ax.text(group["snapshot_time"].iloc[-1], group["score"].iloc[-1], ...)` places labels at exact final coordinates with no offset or collision avoidance. Posts with similar final scores or posts that dropped off early produce overlapping, unreadable labels.

---

## Low-Severity Bugs & Edge Cases

### 13. Single-Snapshot Non-Highlighted Posts Are Invisible in Chart
- **Location:** `visualiser.py` (lines 27–35)
- **Bug:** `ax.plot()` with 1 data point renders nothing (no marker, no line). Non-highlighted posts with `snapshot_count == 1` silently vanish from the plot.

### 14. `visualiser.py` Fails When Run Outside `tracker/` Directory
- **Location:** `visualiser.py` (line 10)
- **Bug:** `from analyser import analyse_history, load_history` fails with `ModuleNotFoundError` if executed from a parent directory (e.g., `python tracker/visualiser.py`) because `tracker/` is not a Python package and has no `__init__.py`.

### 15. Unvalidated CLI Inputs in `tracker.py`
- **Location:** `tracker.py` (lines 45, 133–135, 154–162)
- **Bug:**
  - Passing `r/technology` instead of `technology` builds `https://www.reddit.com/r/r/technology/hot.json` and fails.
  - `--limit <= 0` or `--limit > 100` is not validated (Reddit caps listings at 100).
  - Negative `--duration-hours` silently runs 1 snapshot instead of raising an error.

### 16. Polling Interval Drift
- **Location:** `tracker.py` (lines 137–149)
- **Bug:** `time.sleep(interval_seconds)` sleeps after each HTTP request + CSV write completes rather than compensating for request latency, causing timestamps to drift later on every iteration.

### 17. Multi-Subreddit / Multi-Sort CSV Mixing
- **Location:** `tracker.py` (lines 97–117), `analyser.py` (lines 11–18, 53)
- **Bug:** Running `tracker.py` on different subreddits or sort modes with the default `post_history.csv` appends mixed data into one file. `analyser.py` ignores `subreddit` and `sort` columns and merges everything into one report.

### 18. Unhandled `NaN` / Non-Numeric Score Values in `analyser.py`
- **Location:** `analyser.py` (line 54)
- **Bug:** `group["score"].astype(int)` raises an unhandled `ValueError` / `IntCastingNaNError` if any CSV row has a blank or malformed `score`.
