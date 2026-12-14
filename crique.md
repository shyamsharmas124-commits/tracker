# Code & Architecture Critique (`crique.md`)

A critical review of the current implementation (`8b0a223`) with concrete solutions.

---

## 1. Frontend Performance & State Architecture (`static/app.js`)

### Critique: Rebuilding All Plotly Traces on Hover & Poll
- **Problem:** Calling `renderMainChart()` on `mouseenter`/`mouseleave` of every table row rebuilds all Plotly trace arrays and runs `Plotly.react()` repeatedly. Similarly, `openDrawer()` isn't synced with theme changes or live poll updates.
- **Solution:**
  - Use `Plotly.restyle("trajectory-chart", { "line.width": [...], "opacity": [...] })` or a 60ms `requestAnimationFrame`/debounce for hover highlighting so hovering rows is instant and zero-allocation.
  - Track `state.openDrawerKey` so theme toggles and live polls automatically refresh the open drawer chart too.

### Critique: Polling Completion State Machine Gap
- **Problem:** `updateLiveBanner()` returns `shouldRefreshAnalysis` only while `running` is truthy, missing the transition from `running -> completed` (or `stopped`/`failed`) between ticks.
- **Solution:** Track `state.wasRunning` in `state`; whenever `wasRunning && !running`, always trigger one final `fetchAnalysis()` and show a completion toast (`"Tracking run completed"` or `"Run stopped"`).

---

## 2. Backend & Collector Robustness (`tracker.py`, `server.py`)

### Critique: `payload.get("data", {})` Assumption & Float Division Drift
- **Problem:** `payload.get("data", {})` fails when `"data"` is explicitly `null`, and `total_seconds // interval_seconds` is vulnerable to IEEE-754 float precision drift.
- **Solution:**
  - Use `(payload.get("data") or {}).get("children") or []` in `fetch_posts()`.
  - Extract a shared `compute_snapshot_count(duration_hours, interval_minutes)` helper using `math.floor((total_seconds / interval_seconds) + 1e-6) + 1` and use it in both `tracker.py` and `server.py` so UI progress totals and worker totals never disagree.

### Critique: Duplicated `subreddit` / `csv` Export Logic
- **Problem:** `export_csv()` has two separate code paths (`source == "csv"` vs `source == "db"`), producing different column schemas when `?subreddit=` is passed.
- **Solution:** Normalize both paths to output `CSV_FIELDNAMES` consistently, or stream directly from `pd.read_csv` filtered by `subreddit`.

---

## 3. Analytics & CLI (`analyser.py`, `visualiser.py`)

### Critique: `build_report()` Lacks Empty-Guard & Trend Confidence
- **Problem:** `build_report()` assumes at least 1 row exists and doesn't report statistical confidence ($R^2$) for its pattern classification.
- **Solution:**
  - Add an early return `"No posts available to report.\n"` when `frame.empty`.
  - Compute linear/quadratic $R^2$ trend fit in `analyse_history()` so users can tell whether `"late accelerator"` is a clean curve or noisy 3-point data.

---

## 4. Testing Coverage (`tests/`)

### Critique: Missing Tests for Null `"data"`, Float `snapshot_count`, and Live `start/stop` API
- **Problem:** `tests/test_tracker.py` doesn't test `"data": null` or interruptible `429` retry cancellation, and `tests/test_server.py` doesn't test `POST /api/runs/start` + `POST /api/runs/{id}/stop` end-to-end.
- **Solution:** Add mocked tests for `"data": null`, `stop_event` cancellation during `429` backoff, `compute_snapshot_count` edge cases, and `start_run` / `stop_run` / `409` concurrency limit.
