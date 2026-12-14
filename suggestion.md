# Feature, Frontend & UI/UX Suggestions (`suggestion.md`)

Ideas to make the dashboard feel even sharper, more reliable, and genuinely useful for real Reddit research.

---

## 1. Frontend & UI/UX Upgrades

### Real-Time Updates Without Losing Context
- **SSE / WebSocket Live Stream:** Replace 4-second polling with Server-Sent Events (`GET /api/runs/{run_id}/stream`) so new snapshots appear instantly as they land, without flickering or resetting chart zoom (`Plotly.react` + `uirevision`).
- **Pending First-Snapshot Banner:** When a run is started, show a live `"Fetching initial snapshot from r/..."` progress banner instead of flashing the `"No Snapshot Data Yet"` empty state.
- **Inline Toast Notifications:** Replace browser `alert()` dialogs with dismissible toast notifications for errors, completed runs, and copied/exported files.

### Better Trajectory Explorer Controls
- **Top-N & Pattern Visibility Toggles:** Add quick pills (`Top 5`, `Top 10`, `All`) and a toggle to hide background gray lines completely when inspecting highlighted curves.
- **Clean Legend & Hover Highlighting:** Show only highlighted posts in the legend, and highlight a row's curve on the chart when hovering over its row in the leaderboard.
- **Compare Two Posts Side-by-Side:** Allow selecting 2–3 posts via checkboxes in the leaderboard to compare their trajectories and velocity curves directly.

### Richer Leaderboard & Deep-Dive Drawer
- **Sparklines in Table Rows:** Render a tiny inline SVG sparkline (`24x60px`) in each leaderboard row so you can scan trajectory shapes at a glance without opening every post.
- **Rank Movement Indicators:** Show green `▲ +4` / red `▼ -2` badges next to each post's current `/hot` rank.
- **Include Stickied Toggle:** Add a subtle checkbox in the leaderboard toolbar (`Show Stickied/Mod Posts`) wired to `include_stickied=true`.
- **Run Management:** Add a **Delete Run** button (`DELETE /api/runs/{run_id}`) and **Rename Run** label so users can clean up old smoke tests and demo runs.

---

## 2. New Backend & Analytics Features

### Multi-Run & Cross-Subreddit Comparison
- **Subreddit Benchmark View:** When tracking `technology,programming,artificial`, add a summary card/chart comparing median velocity, comment-to-score ratio, and average post age across subreddits.
- **Run-over-Run Comparison:** Compare two historical runs (e.g., weekday morning vs. weekend evening on `r/technology`).

### Smarter Virality & Peak Signals
- **Breakout Velocity Alerts:** Detect when a post crosses a configurable threshold (e.g., `> 150 pts/hr` or switches to `late accelerator`) and surface a **Breakout Feed** panel (plus optional Discord/Slack webhook).
- **Rising-to-Hot Pipeline Tracking:** Poll `/rising` and `/hot` together in one run and flag posts that graduated from `/rising` into `/hot` top 10.
- **Quadratic Curve Fit & Projected Score:** Add a projected `+2h` score estimate and $R^2$ trend confidence score in the deep-dive drawer.

### Cloud & Persistence Readiness
- **Optional PostgreSQL / Turso Backend:** Support `DATABASE_URL` via environment variable so deploying to Render Free doesn't lose data on container spin-down.
- **Auto-Pause / Resume:** Allow pausing a long run and resuming it later without creating a separate `run_id`.
