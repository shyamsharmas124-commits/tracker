# Reddit Post Growth Tracker

This project tracks a subreddit over time, stores snapshots in CSV, analyses score growth, and renders a trajectory chart.

## GitHub Merge Workflow

Use this project on a feature branch such as `feat/growth-tracker`, then open a pull request into `main`.
Before merging, make sure the repository includes the three Python modules plus the generated deliverables from your completed run.

## Files

- `tracker.py` polls Reddit's public JSON API and appends snapshots to `post_history.csv`.
- `analyser.py` computes growth metrics and writes `growth_analysis.txt`.
- `visualiser.py` renders `score_trajectories.png`.

## Setup

1. Create and activate a Python 3.10+ environment.
2. Install dependencies:

```bash
pip install -r requirements.txt
```

## Run the tracker

Run a full assignment capture for 3 hours at 30-minute intervals:

```bash
python tracker.py technology --duration-hours 3 --interval-minutes 30 --limit 25
```

For a quick smoke test, use a shorter run:

```bash
python tracker.py technology --duration-hours 0.1 --interval-minutes 0.05 --limit 10
```

## Analyse and visualise

After the CSV is populated:

```bash
python analyser.py --input post_history.csv --output growth_analysis.txt
python visualiser.py --input post_history.csv --output score_trajectories.png
```

## What to report in your submission

- Which subreddit you tracked.
- Which posts behaved like early peakers versus late accelerators.
- Any limitations, such as Reddit rate limits or short tracking windows.
- Your actual findings after a completed run.

## Notes

The tracker uses Reddit's public JSON endpoint and does not require an API token.
You can override the default user-agent with `--user-agent` if you want to identify your own run.
Commit these deliverables after your completed run: `post_history.csv`, `growth_analysis.txt`, and `score_trajectories.png`.