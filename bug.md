# Bug Audit Report (Current Codebase)

Deep audit of `server.py`, `tracker.py`, `storage.py`, `analyser.py`, `visualiser.py`, `static/app.js`, and `render.yaml`.

---

## High-Severity Bugs

### 1. Race Condition on `POST /api/runs/start` & Empty State Flash
- **Location:** `server.py` (lines 118–150), `static/app.js` (lines 354–356)
- **Bug:** `start_run()` spawns a daemon thread (`thread.start()`) and returns `{"run_id": ..., "status": "running"}` immediately—**before** `poll_subreddit()` executes `upsert_run(..., status="running")` or fetches snapshot #1.
- The frontend immediately calls `fetchRuns()` and `fetchAnalysis()`. If the worker hasn't written the `runs` row yet, `fetchRuns()` never sees `status === "running"` and **never starts the 4-second `pollTimer`**. Meanwhile `fetchAnalysis()` gets a `404` and hides the dashboard behind `"No Snapshot Data Yet"`.

### 2. Zombie `"running"` Runs After Server Restart
- **Location:** `server.py` (lines 42–44, 153–163), `storage.py` (lines 95–112)
- **Bug:** `_active_runs` is stored only in process memory. If the server restarts or crashes while a run is `"running"` in SQLite, `_active_runs` is empty on restart. The UI keeps showing `Polling (...)` forever and `POST /api/runs/{run_id}/stop` returns `404 Run is not currently active.` with no way to clear or stop the zombie run.

### 3. `POST /api/demo` `run_id` Collision Within the Same Second
- **Location:** `server.py` (line 168)
- **Bug:** `run_id = f"demo-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"` has only 1-second resolution (no UUID suffix). Clicking **Load Demo Data** twice within 1 second (or in rapid tests) collides on `run_id`, causing `INSERT OR IGNORE` to drop rows or overwrite run metadata.

### 4. Unhandled Exception in `poll_subreddit` Marks Failed Runs as `"completed"`
- **Location:** `tracker.py` (lines 244, 246–340)
- **Bug:** `final_status = "completed"` is initialized before `try:`. If an unexpected exception (e.g., `sqlite3.OperationalError`, `PermissionError` on CSV, or `ValueError`) occurs inside the loop, `finally:` writes `status=final_status` (`"completed"`) instead of `"failed"`, masking crashes.

### 5. `stickied` String `"False"` Evaluates to `True` in `_prepare_frame()`
- **Location:** `analyser.py` (lines 49–50)
- **Bug:** `df["stickied"] = df["stickied"].fillna(0).astype(bool)` converts any non-empty string—including `"False"` or `"false"` or `"0"`—to `True`! If a CSV contains `"False"` as text, every single post is treated as stickied and filtered out.

---

## Medium-Severity Bugs

### 6. `GET /api/export/csv` Ignores `subreddit` Filter
- **Location:** `server.py` (lines 355–380), `static/app.js` (lines 410–418)
- **Bug:** `app.js` sends `?source=...&run_id=...&subreddit=...` to `/api/export/csv`, `/api/export/json`, and `/api/export/report`. However, `export_csv()` does not accept or apply `subreddit`, so exporting CSV when filtered to one subreddit silently exports all subreddits.

### 7. `urllib3` `Retry` Blocks `stop_event` During `429` Backoff
- **Location:** `tracker.py` (lines 80–94, 326–331)
- **Bug:** `urllib3.util.retry.Retry` with `respect_retry_after_header=True` sleeps synchronously inside `session.get()`. If Reddit returns `429` with `Retry-After: 120`, clicking **Stop Run** or pressing `Ctrl+C` cannot interrupt the 120-second sleep.

### 8. Main Plotly Chart Renders All 25+ Posts in Horizontal Legend
- **Location:** `static/app.js` (lines 217–233, 248–249)
- **Bug:** `showlegend: true` is set on the layout while every trace (including 20+ dimmed background posts) has a `name` and no `showlegend: false`. The legend balloons to multiple rows below the chart, cluttering the UI.

### 9. `launch-form` Sends `null` on Blank Numeric Inputs & Alerts `[object Object]`
- **Location:** `static/app.js` (lines 453–478)
- **Bug:** If a numeric input is cleared, `parseFloat("")` returns `NaN`, which `JSON.stringify` serializes as `null`. FastAPI returns HTTP `422` with `detail` as an array of validation objects, and `alert(err.detail || ...)` displays `[object Object]`.

### 10. `percentage_growth_rate` Misleading When `first_score <= 0`
- **Location:** `analyser.py` (lines 149–151)
- **Bug:** `percentage_growth_rate = (absolute_growth / first_score) * 100.0 if first_score > 0 else float(absolute_growth * 100.0)` treats `first_score == 0` identically to `1` and produces distorted percentages for downvoted posts (`first_score < 0`).

### 11. `visualiser.py` Label Repulsion Can Push Labels Outside Plot Bounds
- **Location:** `visualiser.py` (lines 107–125)
- **Bug:** Vertical collision avoidance checks `placed_y` globally without checking horizontal (`last_x`) proximity, and always pushes `adj_y` upward (`prev_y + min_gap`), which can push labels above the top axis limit when multiple top posts end near the maximum score.

---

## Low-Severity Bugs & Edge Cases

### 12. No Double-Click Guard on `Load Demo Data` / `Start Tracking`
- **Location:** `static/app.js` (lines 420–428, 453–478)
- **Bug:** Neither button is disabled while the `fetch()` request is in-flight, allowing duplicate demo runs or duplicate tracking threads on rapid clicks.

### 13. `trajectories` Keyed Only by `post_id` in `server.py`
- **Location:** `server.py` (lines 274–308)
- **Bug:** `analyse_history()` groups by `["subreddit", "post_id"]`, whereas `get_analysis()` keys `trajectories` only by `post_id`. Non-unique synthetic IDs across subreddits would overwrite each other's trajectory.

### 14. `visualiser.py` Uses `ax_abs.legend()` Without `bbox_to_anchor`
- **Location:** `visualiser.py` (line 130)
- **Bug:** `loc="upper left"` inside the plot area can cover early-snapshot data lines when multiple highlighted posts start high.

### 15. `render.yaml` Free Plan Wipes `tracker.db` on Spin-Down
- **Location:** `render.yaml` (lines 1–11)
- **Bug:** Render's `plan: free` uses an ephemeral filesystem; any `tracker.db` / `post_history.csv` data is lost whenever the container spins down after 15 minutes of inactivity or redeploys.
