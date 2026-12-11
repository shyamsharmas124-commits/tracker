# Reddit Post Growth Tracker

A full-stack Reddit analytics toolkit that polls subreddit listings over time, persists snapshots to **SQLite** and **CSV**, computes time-normalized growth and engagement metrics, renders multi-panel trajectory charts, and serves an interactive **Mission Control** web dashboard.

---

## Features

- **Resilient Data Collector (`tracker.py`):**
  - Polls Reddit's public JSON API with `requests.Session` retry logic (`HTTP 429` + `Retry-After` & `5xx` exponential backoff).
  - Supports multi-subreddit (`technology,programming`) and multi-sort (`hot`, `rising`, `new`, `top`, `controversial`) tracking.
  - Drift-free interval scheduling, safe `null`-field parsing, structured logging, and graceful `KeyboardInterrupt` handling.
- **Dual Persistence (`storage.py`):**
  - Stores runs and snapshots concurrently in **SQLite (WAL mode)** and **CSV**, capturing `rank`, `score`, `num_comments`, `upvote_ratio`, `stickied`, `author`, and `link_flair_text`.
- **Time-Normalized Analytics (`analyser.py`):**
  - Computes velocity (`pts/hr`), acceleration (`pts/hr²`), positive-growth consistency, comment velocity, post age, and rank change.
  - Classifies trajectories into `late accelerator`, `early peaker`, `steady climber`, `declining`, `stagnant`, or `insufficient data`.
  - Exports human-readable `.txt` reports alongside structured `.json` and `.csv` summaries.
- **Multi-Panel Visualiser (`visualiser.py`):**
  - Generates a 3-panel `matplotlib` PNG (`Absolute Score`, `Net Score Gain`, and `Score vs. Comment Growth`) with a distinct color palette, legend, and label collision avoidance.
- **Interactive Web Dashboard (`server.py` + `static/`):**
  - **Live Mission Control:** Launch and stop background tracking runs from the browser with live snapshot progress.
  - **Trajectory Explorer (Plotly):** Toggle between `Absolute Score`, `Net Gain (+Δ)`, `Velocity (pts/hr)`, `Comments`, `Log Scale`, and `Post Age (hrs)`.
  - **Leaderboard & Deep-Dive Drawer:** Searchable, sortable post table with pattern badges and a slide-over drawer for dual-axis Score + Comments inspection.
  - **Demo Mode & Exports:** One-click 3-hour demo dataset seeder and CSV / JSON / `.txt` report downloads, with Dark and Light themes.

---

## Project Structure

```text
tracker/
├── tracker.py          # Reddit JSON API poller & CLI
├── storage.py          # SQLite (WAL) & CSV persistence layer
├── analyser.py         # Growth, velocity, consistency & pattern engine
├── visualiser.py       # 3-panel matplotlib chart generator
├── server.py           # FastAPI backend & background run manager
├── static/
│   ├── index.html      # Dashboard UI
│   ├── styles.css      # Warm-neutral / split-complementary theme
│   └── app.js          # Interactive Plotly charts & state management
├── tests/              # Pytest unit & API integration suite
├── requirements.txt    # Python dependencies
├── bug.md              # Initial codebase bug audit
├── crique.md           # Architecture & methodology critique
└── suggestion.md       # Feature & UI/UX roadmap
```

---

## Setup

1. Create and activate a Python 3.10+ environment.
2. Install dependencies:

```bash
pip install -r requirements.txt
```

---

## Launch the Interactive Dashboard

```bash
python server.py
```

Open `http://127.0.0.1:8000` in your browser. Click **Load Demo Data** to explore a 3-hour multi-subreddit dataset immediately, or start a live tracking run from the Mission Control panel.

---

## CLI Usage

### 1. Poll a Subreddit
Run a 3-hour capture at 30-minute intervals:

```bash
python tracker.py technology --duration-hours 3 --interval-minutes 30 --limit 25
```

Track multiple subreddits simultaneously:

```bash
python tracker.py technology,programming --duration-hours 1 --interval-minutes 10 --limit 25
```

Quick smoke test (2 minutes, 30-second intervals):

```bash
python tracker.py technology --duration-hours 0.033 --interval-minutes 0.5 --limit 10
```

### 2. Analyse & Visualise
Generate the text report, JSON summary, and 3-panel chart:

```bash
python analyser.py --input post_history.csv --output growth_analysis.txt --json-output growth_analysis.json
python visualiser.py --input post_history.csv --output score_trajectories.png
```

---

## Running Tests

```bash
pytest -v
```
