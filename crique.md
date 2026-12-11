# Code & Architecture Critique (`crique.md`)

A critical review of the codebase, methodology, data model, and developer experience—paired with concrete solutions for each issue.

---

## 1. API & Data Collection (`tracker.py`)

### Critique: Fragile Reddit Public JSON Polling
- **Problem:** `DEFAULT_USER_AGENT = "reddit-growth-tracker/1.0"` is too generic for Reddit's anti-bot rules and is routinely throttled (`429`) or blocked (`403`). Furthermore, `fetch_posts()` has no retry/backoff mechanism, no `Session` connection pooling, and no logging/progress output during a 3-hour blocking run—the user sees a blank terminal for hours with no idea if polling is succeeding.
- **Solution:**
  - Use a `requests.Session()` with `urllib3.util.retry.Retry` (handling `429`, `500`, `502`, `503`, `504` with `respect_retry_after_header=True` and exponential backoff).
  - Format the default User-Agent per Reddit guidelines (e.g., `python:reddit-growth-tracker:v1.0 (by /u/anonymous_researcher)`), and warn if `--user-agent` is generic.
  - Add structured logging (`logging` module) printing each snapshot index, timestamp, post count fetched, and next scheduled poll time.

### Critique: Polling Drift & Blocking `time.sleep()`
- **Problem:** Sleeping `interval_seconds` after `fetch_posts()` causes cumulative time drift. Also, `time.sleep(1800)` blocks interrupt handling on Windows in some contexts and doesn't account for elapsed request time.
- **Solution:**
  - Compute target timestamps (`next_run = start_time + index * interval_seconds`) and sleep `max(0.0, next_run - time.monotonic())`.
  - Handle `KeyboardInterrupt` gracefully so partial runs flush cleanly and report how many snapshots were captured.

### Critique: Lossy & Misleading CSV Schema
- **Problem:**
  1. The column `created_utc` stores an ISO-8601 string instead of a UTC Unix timestamp, which contradicts its name.
  2. Important Reddit fields for growth analysis are discarded: `upvote_ratio`, `stickied`, `over_18`, `author`, `link_flair_text`, `is_self`, and `rank` (position in the `/hot` or `/new` listing).
  3. Appending to an existing `post_history.csv` by default mixes separate runs.
- **Solution:**
  - Rename or keep `created_utc` consistent (or store `created_at` ISO string), and capture `rank`, `upvote_ratio`, and `stickied` (so stickied mod posts can be excluded from growth rankings).
  - Add a `run_id` column (e.g., UUID or start timestamp) or default to timestamped output files / `--overwrite` flag so runs don't accidentally contaminate each other.

---

## 2. Growth Analysis & Statistics (`analyser.py`)

### Critique: Naive Pattern Classification (`classify_pattern`)
- **Problem:** Splitting `scores` at `len(scores) // 2` and comparing only two raw differences (`first_half_growth` vs `second_half_growth`) is mathematically unsound:
  - It drops the middle transition (as noted in `bug.md`).
  - It ignores **timestamps** (a post with 3 snapshots at `t=0, 30m, 180m` is treated identically to `t=0, 30m, 60m`).
  - It ignores **negative growth** and **flatlines**, and uses arbitrary magic thresholds (`0.5` and `1.25`) with no configurable parameters.
- **Solution:**
  - Compute **time-normalized velocities** (`dScore / dt_hours`) across intervals: `v_i = (score_{i+1} - score_i) / dt_hours_i`.
  - Compare average velocity in the first half of the **time window** vs. the second half (or fit a quadratic regression `score(t) = a*t^2 + b*t + c` where the sign and magnitude of `a` directly measure acceleration/deceleration).
  - Add explicit categories for `"declining"` (`absolute_growth < 0`) and `"stagnant"` (`absolute_growth == 0`).

### Critique: Flawed Consistency Metric (`_score_consistency`)
- **Problem:**
  - Using `1 / (1 + |std / mean|)` rewards posts with `snapshot_count == 1` (`1.0`), zero growth (`1.0`), and steady *negative* growth (`1.0`).
  - A post that gains `[+1, +1, +1]` scores `1.0`, while a viral post that gains `[+100, +150, +200]` scores lower (`0.71`), even though the latter is steadily accelerating.
- **Solution:**
  - Require a minimum number of snapshots (e.g., `snapshot_count >= 3`) and `absolute_growth > 0` to be eligible for "Most Consistent Growing Post".
  - Penalize negative deltas (`mean_delta <= 0` -> `0.0` consistency for growth ranking), or compute consistency via $R^2$ of linear/log-linear fit over time, which measures how smoothly a post grows along a trendline.

### Critique: Single-Metric Bias (Score Only, Ignoring Comments & Post Age)
- **Problem:** `tracker.py` collects `num_comments` and `created_utc`, yet `analyser.py` completely ignores both! A post that is 14 hours old when tracking starts behaves completely differently from a post that is 20 minutes old, and comment velocity is a strong leading indicator of score acceleration.
- **Solution:**
  - Compute `post_age_hours` at first snapshot (`first_time - created_utc`).
  - Compute `comment_growth`, `comment_velocity`, and `comments_per_point` ratio in `analyse_history()`.
  - Include these in `growth_analysis.txt` and use them to enrich pattern insights.

### Critique: Plain-Text Report Only (`growth_analysis.txt`)
- **Problem:** `build_report()` outputs an unstructured text blob that truncates to top 5 per category and cannot be easily consumed by downstream tools, spreadsheets, or a UI.
- **Solution:**
  - Export structured `analysis_summary.csv` and/or `analysis_summary.json` alongside the human-readable `growth_analysis.txt` (or Markdown report).

---

## 3. Visualisation (`visualiser.py`)

### Critique: Poor Visual Readability & Zero Interactivity
- **Problem:**
  - Plotting 25–100 raw score lines on one static PNG creates a "spaghetti chart" where low-score posts (`score: 5–50`) are crushed flat at the bottom if one viral post hits `score: 15,000`.
  - All highlighted lines share the same `#d1495b` color, there is no legend, and labels collide.
  - Only absolute score is plotted—no velocity (`points/hour`), no comment trajectory, and no normalized growth (`score - initial_score` or `% growth`) view.
- **Solution:**
  - Assign distinct colors from a qualitative palette (e.g., `tab10` / `Set2`) to highlighted posts and add a clean external legend.
  - Use a multi-panel figure (e.g., Panel A: Absolute Score Trajectories; Panel B: Net Score Gain `score - first_score` or Growth Velocity `points/hr`; Panel C: Score vs. Comment Growth scatter).
  - Add y-axis offset / label repulsion (e.g., `adjustText` or simple vertical spacing) so labels never overlap.

---

## 4. Packaging, Testing & Engineering Quality

### Critique: Zero Automated Tests
- **Problem:** There are no unit tests or integration tests (`tests/` directory does not exist). Bugs like the 3-snapshot `classify_pattern()` failure or `None` JSON fields would have been caught immediately by basic unit tests.
- **Solution:**
  - Add `pytest` tests covering:
    - `fetch_posts()` with mocked `requests` responses (including `null` fields, `429` retries, empty listings).
    - `write_snapshot_rows()` on non-existent, empty 0-byte, and existing CSVs.
    - `classify_pattern()`, `_score_consistency()`, and `analyse_history()` on edge cases (1, 2, 3, 4+ snapshots, negative deltas, gaps in snapshots, duplicate rows).
    - `plot_trajectories()` smoke test generating a PNG in `tmp_path`.

### Critique: No Package Structure or Shared Config
- **Problem:** Three flat scripts rely on implicit working-directory imports (`from analyser import ...`), duplicate `argparse` patterns, and lack a `pyproject.toml` or `src/` package layout.
- **Solution:**
  - Organize into a clean package (e.g., `src/reddit_tracker/` with `__init__.py`, `cli.py`, `collector.py`, `analyser.py`, `visualiser.py`) or add a unified CLI entrypoint (`python -m reddit_tracker track|analyse|visualise`).

### Critique: `requirements.txt` & `.gitignore` Gaps
- **Problem:** `requirements.txt` uses unpinned `>=` ranges, and `.gitignore` does not ignore `.env`, `.pytest_cache/`, or optional local scratch outputs.
- **Solution:** Separate runtime vs. dev dependencies (`pytest`, `ruff`, `mypy`) in `pyproject.toml` and expand `.gitignore` for standard Python tooling.
