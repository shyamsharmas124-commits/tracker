# Feature, Frontend & UI/UX Suggestions (`suggestion.md`)

High-impact next features and UI/UX refinements for the dashboard and analytics engine.

---

## 1. Frontend & UI/UX Refinements

### Instant, Smooth Interactivity
- **Zero-Lag Row Hover (`Plotly.restyle`):** Highlighting a post's curve on row hover using `Plotly.restyle` instead of `Plotly.react` makes hovering across 25+ rows feel instantaneous.
- **Completion & Error Toasts:** Automatically notify the user with a toast when a background run finishes, stops, or encounters a Reddit `429` rate limit.
- **Keyboard Shortcuts:** Add `Esc` to close the deep-dive drawer, `/` to focus the leaderboard search box, and `R` to refresh.

### Better Table & Chart Clarity
- **Clear `Hot Rank` Column & `Row #`:** Separate the table's sorted row index (`1, 2, 3…`) from the Reddit `Hot Rank` (`#14 ▲2`) so sorting by growth doesn't make the first column look scrambled.
- **Log-Scale Guard:** Automatically filter or warn when `Log Scale` is toggled on datasets containing `score <= 0`.
- **Subreddit Benchmark Bar:** When multiple subreddits are tracked in one run (e.g. `technology, programming`), show a compact side-by-side summary strip comparing each subreddit's median velocity and top post.

---

## 2. New Analytics & Backend Features

### Server-Sent Events (SSE) Live Stream
- Replace the 4-second `setInterval` polling loop with an SSE endpoint (`GET /api/runs/{run_id}/events`) so snapshots push to the browser the millisecond they are saved.

### Trend Confidence ($R^2$) & Projected Score
- Compute a quadratic/linear regression $R^2$ score per post and display a **Trend Confidence** badge + projected `+2h` score in the deep-dive drawer.

### Breakout Alerts & Webhooks
- Allow configuring an optional velocity threshold (e.g., `> 200 pts/hr`) or Discord/Slack webhook URL in Mission Control to get alerted when a post breaks out.

### Cloud Persistence for Render
- Add optional `DATABASE_URL` (PostgreSQL) support in `storage.py` so deployments on Render Free retain run history across container spin-downs.
