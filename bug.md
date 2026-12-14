# Bug Audit Report (Post-Upgrade Pass)

Deep audit of the current codebase (`server.py`, `tracker.py`, `storage.py`, `analyser.py`, `visualiser.py`, `static/app.js`).

---

## High-Severity Bugs

### 1. Live Polling Misses the Final Completed Snapshot in `app.js`
- **Location:** `static/app.js` (lines 147–190)
- **Bug:** `updateLiveBanner()` only returns `true` (`shouldRefreshAnalysis`) when a run is still `"running"`. If a run finishes between two 4-second poll ticks (e.g., a 1-snapshot run or the final snapshot of any run), `fetchRuns()` sees `status === "completed"`, `updateLiveBanner()` clears `pollTimer` and returns `false`, and `if (refreshNeeded || !state.analysis)` **skips `fetchAnalysis()`**. The UI stays stuck on stale data or the `"Fetching initial snapshot…"` banner.

### 2. `"data": null` in Reddit JSON Crashes `fetch_posts()` with `AttributeError`
- **Location:** `tracker.py` (line 191)
- **Code:**
  ```python
  children = payload.get("data", {}).get("children", []) or []
  ```
- **Bug:** If Reddit returns `{"data": null}` (e.g., during partial API degradation or restricted listings), `payload.get("data", {})` returns `None` instead of `{}`, and `.get("children")` raises `AttributeError: 'NoneType' object has no attribute 'get'`, crashing the entire polling run.

### 3. Leaderboard Hover Triggers Full Plotly Chart Re-Render on Every Mouse Move
- **Location:** `static/app.js` (lines 416–426)
- **Bug:** `mouseenter` and `mouseleave` on every `<tr>` call `renderMainChart()` (`Plotly.react(...)`) synchronously. Moving the cursor across the leaderboard triggers dozens of full chart re-renders per second, causing UI lag and jitter.

---

## Medium-Severity Bugs

### 4. IEEE-754 Floating-Point Off-by-One in `snapshot_count`
- **Location:** `tracker.py` (lines 216–218), `server.py` (line 135)
- **Code:**
  ```python
  snapshot_count = max(1, int(total_seconds // interval_seconds) + 1)
  ```
- **Bug:** Floating-point floor division (`total_seconds // interval_seconds`) can undercount by 1 when `duration_hours * 3600.0` or `interval_minutes * 60.0` has binary representation drift (e.g., `0.3` hours / `0.1` hours). Using `int(round(total_seconds / interval_seconds, 6) // 1) + 1` or `math.floor(total_seconds / interval_seconds + 1e-6) + 1` prevents off-by-one snapshot counts.

### 5. `export_csv` Schema Mismatch Between `source=db` and `source=csv` with `?subreddit=`
- **Location:** `server.py` (lines 422–431)
- **Bug:** When `source=csv` and `?subreddit=` is provided, `export_csv()` loads via `_load_frame()` (which outputs `analyser.py`'s transformed DataFrame with `True`/`False` booleans and extra/reordered columns) instead of raw `CSV_FIELDNAMES` (`0`/`1` stickied, original column order), unlike `source=db`.

### 6. Theme Toggle Does Not Re-Style Open Deep-Dive Drawer Chart
- **Location:** `static/app.js` (lines 496–500)
- **Bug:** Clicking the theme toggle (`#btn-theme`) re-renders `trajectory-chart`, but if `#detail-drawer` is currently open, `#drawer-chart` keeps the old theme's text and grid colors until reopened.

### 7. `build_report()` Crashes with `IndexError` on Empty DataFrame
- **Location:** `analyser.py` (lines 293–296)
- **Bug:** `fastest.iloc[0]` and `most_consistent.iloc[0]` raise `IndexError` if `build_report()` is called directly with an empty DataFrame.

---

## Low-Severity Bugs & Edge Cases

### 8. Confusing `#` Column Header vs. `rank_last` Value
- **Location:** `static/index.html` (line 199), `static/app.js` (line 371)
- **Bug:** The `#` column sorts by `rank_last` (the Reddit listing rank) while the table defaults to sorting by `absolute_growth`, so the `#` column displays out-of-order numbers (`14, 3, 22...`) without clarifying that it means `Reddit Rank`.

### 9. `showlegend: true` Still Shows Empty Legend Box When `Hide Background` + No Selection
- **Location:** `static/app.js` (lines 240–270)
- **Bug:** If all visible traces have `showlegend: false` (e.g. when `topN` is 0 or no traces match), Plotly reserves empty bottom margin space.

### 10. `drawer-chart` Missing `uirevision`
- **Location:** `static/app.js` (lines 457–485)
- **Bug:** Reopening or updating the drawer resets zoom state because `uirevision` is not set on `drawer-chart`.
