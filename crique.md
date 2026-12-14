# Code & Architecture Critique (`crique.md`)

A critical review of the current architecture, data pipeline, analytics, frontend, and deployment—with concrete solutions.

---

## 1. Backend & Concurrency (`server.py`, `tracker.py`)

### Critique: Thread-Per-Run Model Has No Lifecycle Recovery or Pre-Registration
- **Problem:** `start_run()` launches a raw `threading.Thread` and returns before `upsert_run()` writes to SQLite. There is no startup reconciliation for stale `"running"` rows left behind by crashes/restarts, and no cap on concurrent active runs (a user could spam **Start Tracking** and launch 20 polling threads against Reddit, triggering an IP-wide `429` ban).
- **Solution:**
  - Call `upsert_run(..., status="running")` **synchronously** inside `start_run()` before starting the background thread so `/api/runs` immediately sees the run.
  - Add a FastAPI `lifespan` startup hook that marks any leftover `"running"` rows in SQLite as `"interrupted"` on boot.
  - Enforce a max concurrent runs limit (e.g., 1–2 active runs) and return `409 Conflict` if exceeded.

### Critique: Synchronous `urllib3` Retry Sleeps Ignore Cancellation
- **Problem:** Relying on `urllib3.Retry` for `429` `Retry-After` sleeps inside `session.get()` freezes the worker thread, making `stop_event` unresponsive during rate-limit backoffs.
- **Solution:** Implement an explicit retry loop around `session.get()` that checks `stop_event.wait(timeout=backoff_seconds)` between attempts so cancellation is instantaneous.

### Critique: Dual-Write (`CSV` + `SQLite`) Without a Single Source of Truth
- **Problem:** `poll_subreddit()` writes to both `post_history.csv` and `tracker.db`, while `server.py` exposes both `"db"` and `"csv"` sources. Over time, `post_history.csv` accumulates mixed runs without cleanup, while `tracker.db` is the structured store.
- **Solution:** Treat SQLite as the primary store for the web app and generate CSVs on-demand via `export_db_to_csv()` (keeping `--output post_history.csv` only for CLI users who explicitly want a standalone CSV).

---

## 2. Analytics & Math (`analyser.py`)

### Critique: `classify_pattern` Still Uses Binary Half-Split Thresholds
- **Problem:** Splitting `velocities` into `[:mid]` and `[mid:]` works for clean monotonic curves, but it is sensitive to single-interval noise (e.g., a brief Reddit vote-fuzzing dip right before `mid`) and cannot distinguish a post that *peaked and started decaying* from one that *slowed down slightly*.
- **Solution:** Fit a weighted linear trend on interval velocities (slope of velocity over time = acceleration) or a quadratic regression $s(t) = at^2 + bt + c$, using $R^2$ and normalized curvature $a$ to classify with a confidence score.

### Critique: `stickied` Parsing & Missing Data Robustness
- **Problem:** `.astype(bool)` on string `"False"` evaluates to `True`. Also, `percentage_growth_rate` invents a denominator of `1` when `first_score <= 0`.
- **Solution:**
  - Parse `stickied` explicitly (`map({"true": True, "1": True, "false": False, "0": False})` or `pd.to_numeric` + `bool`).
  - Return `None` (or `"N/A"` in UI) for `percentage_growth_rate` when `first_score <= 0` instead of a misleading `10000%` spike.

---

## 3. Frontend & State Management (`static/app.js`, `static/styles.css`)

### Critique: Full-Page Re-Render on Every 4-Second Poll
- **Problem:** `pollTimer` calls `fetchRuns()` + `fetchAnalysis()`, which rebuilds the entire Plotly chart (`Plotly.newPlot`) and re-renders the entire DOM table every 4 seconds. This resets the user's Plotly zoom/pan state, clears hover tooltips, and can feel jarring while reading the leaderboard.
- **Solution:**
  - Use `Plotly.react()` instead of `Plotly.newPlot()` and preserve `uirevision: "true"` in the Plotly layout so zoom/pan state is never lost on live updates.
  - Only re-fetch `/api/analysis` when `snapshots_completed` actually increments.

### Critique: Cluttered Chart Legend & Missing Visual Hierarchy
- **Problem:** Rendering 25+ dimmed traces in the Plotly legend creates visual noise, and there is no quick way to toggle **Top 5 / Top 10 / All** traces on the chart.
- **Solution:** Set `showlegend: isHighlighted` on traces, add a `"Top 5 / Top 10 / All"` trace selector, and show a subtle inline banner while a new run is fetching its very first snapshot instead of hiding the dashboard behind the empty state.

### Critique: Error Handling via `window.alert()`
- **Problem:** Form validation and API errors use `alert(...)`, which blocks the browser thread and formats FastAPI `422` error arrays as `[object Object]`.
- **Solution:** Add a non-blocking inline toast/banner component and parse FastAPI `detail` arrays into readable field messages.

---

## 4. Testing & Deployment (`tests/`, `render.yaml`)

### Critique: No Live-Polling Integration Tests & Ephemeral Render Storage
- **Problem:** `tests/test_server.py` only tests `/api/demo`, not `/api/runs/start` + `/api/runs/{id}/stop` or `export_csv` with `?subreddit=`. On Render Free, `tracker.db` is wiped on spin-down.
- **Solution:**
  - Add tests for `start_run` / `stop_run` (with mocked `fetch_posts`), zombie-run recovery, string `"False"` in `stickied`, and `subreddit`-filtered CSV export.
  - Support `DATABASE_URL` (PostgreSQL / Supabase / Neon) as an optional backend for cloud deployments, or document Render Persistent Disk setup clearly.
