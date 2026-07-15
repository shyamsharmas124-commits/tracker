# Merge Checklist

## Complete the run

1. Pick the subreddit you want to track and note it in the README and PR description.
2. Run the tracker for the full 3-hour window with 30-minute polling.
3. Keep the resulting `post_history.csv` in the repo so it can be committed.

## Generate outputs

1. Run `analyser.py` to create `growth_analysis.txt`.
2. Run `visualiser.py` to create `score_trajectories.png`.
3. Review the report and chart so you can describe the fastest growers, the most consistent posts, and any early peakers or late accelerators.

## Prepare the PR

1. Update `README.md` with the subreddit you tracked and the findings from your real run.
2. Commit `tracker.py`, `analyser.py`, `visualiser.py`, `post_history.csv`, `growth_analysis.txt`, and `score_trajectories.png`.
3. Push the feature branch and open the PR into `main`.
4. Add the PR summary: subreddit tracked, growth patterns observed, and known limitations.
5. Record the 2 to 3 minute demo video, upload it with public access enabled, and submit the PR link plus video link.

## Optional cleanup

1. If you want a shorter local test mode, keep using the existing `--duration-hours` and `--interval-minutes` flags.
2. If the analysis rules need to better match the rubric, refine the pattern thresholds before the final run.