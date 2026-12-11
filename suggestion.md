# Feature, Frontend & UI/UX Suggestions (`suggestion.md`)

Ideas to elevate the project from a basic 3-script CLI assignment into a polished, interactive Reddit analytics product.

---

## 1. New Backend & Analytics Features

### Multi-Subreddit & Multi-Sort Tracking
- Track multiple subreddits concurrently in a single run (e.g., `--subreddits technology programming artificial`) and compare cross-subreddit velocity.
- Support tracking `/new` + `/rising` + `/hot` simultaneously to catch posts *before* they hit `/hot` (true early-peaker vs. viral-breakout detection).

### Richer Engagement & Virality Signals
- **Comment Velocity & Ratio:** Track `num_comments` growth rate alongside `score` growth rate. High comment-to-score velocity often signals controversial or breakout discussions before upvotes catch up.
- **Post Age Normalization:** Plot and compare trajectories aligned by **post age** (hours since `created_utc`) rather than wall-clock time, so you can see the typical lifecycle curve of a subreddit.
- **Rank Trajectory Tracking:** Record each post's position (`1..25`) in `/hot` or `/rising` to visualize rank climbs vs. rank decay.
- **Stickied / AutoModerator Filtering:** Automatically flag or exclude pinned mod threads (`stickied=True`) so they don't pollute top-growth leaderboards.

### Storage & Reliability Upgrades
- **SQLite Storage Option (alongside CSV export):** Store snapshots in a local SQLite database (`tracker.db`) for safe concurrent reads/writes (essential if a live UI reads data while `tracker.py` is polling), with one-click CSV/JSON export.
- **Resumable Runs & Daemon Mode:** Allow resuming an interrupted run (`--resume`) and running cleanly in the background with structured logs.
- **Webhook / Desktop Alerts:** Trigger a Discord/Slack webhook or local notification when a tracked post crosses a velocity threshold (e.g., `> 200 pts/hr` or `"late accelerator"` detected).

### Smarter Pattern Detection
- **Quadratic / Exponential Curve Fitting:** Classify posts using fitted growth curvature (accelerating, decelerating/peaking, linear/steady, declining, stagnant) with a confidence score ($R^2$).
- **Peak Prediction:** Estimate time-to-peak or projected score at +6h based on current deceleration rate.

---

## 2. Frontend & UI/UX Architecture

Currently, the project has **no interactive UI**—users must run 3 separate CLI commands, wait blindly for 3 hours, read a plain `.txt` file, and open a static `.png`.

### Recommended Stack Options
1. **Fastest & Cleanest for Data Apps (Python-native):** **Streamlit** or **Dash** + **Plotly** (zero context-switching from Python/pandas, interactive charts out of the box).
2. **Modern Production Web App:** **FastAPI** backend (serving REST + SSE/WebSocket live updates from SQLite) + **React / Vite / Tailwind CSS** (with **Recharts** or **ECharts / Plotly.js**).

---

## 3. UI/UX Design & Screens

### A. Live Mission Control (Tracker Dashboard)
- **Run Launcher Panel:** Form to enter subreddit(s), sort (`hot` / `rising` / `new`), poll interval, duration, and limit—with a **Start / Pause / Stop** button instead of terminal flags.
- **Live Polling Status Bar:** Countdown timer to next poll, last HTTP status (`200 OK` / rate-limit warning), total snapshots captured, and live progress bar (`Snapshot 4 of 7`).
- **Live Activity Feed:** Real-time cards showing newly discovered posts, biggest rank jumpers, and breakout alerts since the last snapshot.

### B. Interactive Trajectory Explorer (Replaces Static PNG)
- **Interactive Multi-Line Chart (Plotly / ECharts):**
  - **Hover tooltips:** Show full post title, exact score, comment count, post age, and velocity at every snapshot.
  - **Toggleable Y-Axis Modes:** Switch seamlessly between:
    1. *Absolute Score*
    2. *Net Gain (`score - initial_score`)*
    3. *Velocity (`points / hour`)*
    4. *Comment Count*
    5. *Log Scale* (solves small posts being crushed by one viral post).
  - **Toggleable X-Axis Modes:** *Wall-Clock Time* vs. *Post Age (hours since creation)*.
  - **Click-to-Isolate & Search:** Click any post in the leaderboard or legend to highlight/isolate its curve, or filter by pattern badge (`Early Peaker`, `Late Accelerator`, `Steady Climber`, `Declining`).

### C. Post Leaderboard & Deep-Dive Drawer
- **Sortable, Filterable Data Table:**
  - Columns: Rank, Title (clickable link to Reddit thread), Pattern Badge (color-coded pill), Current Score, Net Growth (`+Δ`), Growth Rate (`%`), Velocity (`pts/hr`), Acceleration, Consistency, Comments (`+Δ`), Post Age.
  - Quick filter chips: `All`, `Late Accelerators`, `Early Peakers`, `Steady Climbers`, `Fastest Growing`.
- **Post Detail Side Drawer:** Clicking a row opens a slide-over panel with that post's individual score + comment dual-axis chart, interval-by-interval delta breakdown, and direct link to the Reddit post.

### D. Summary KPI Cards & Export Center
- **Top KPI Strip:**
  - Total Posts Tracked
  - Fastest Climber (`+X pts`, velocity)
  - Highest Velocity (`pts/hr`)
  - Breakout / Late Accelerators Count
  - Most Consistent Growing Post
- **One-Click Exports:** Download `post_history.csv`, `growth_analysis.json`, Markdown summary report, or high-res PNG/SVG chart directly from the UI.

### E. UX Polish & Visual Design Details
- **Dark / Light Theme:** Default to a clean, high-contrast dark analytics theme (slate/zinc surfaces, Reddit-orange `#FF4500` primary accent, emerald for accelerators, amber for early peakers, indigo for steady climbers).
- **Empty & Error States:** Friendly onboarding state when no CSV/DB exists yet (with a "Load Sample Dataset" or "Run 2-Minute Demo" button), and clear inline banners if Reddit rate-limits a request.
- **Historical Run Switcher:** Dropdown to switch between past tracked runs/subreddits or compare two runs side-by-side.
