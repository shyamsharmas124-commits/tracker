const state = {
  runs: [],
  hasCsv: false,
  selectedSource: "db",
  selectedRunId: "",
  selectedSubreddit: "",
  includeStickied: false,
  analysis: null,
  lastSnapshotsCompleted: -1,
  wasRunning: false,
  yMode: "score",
  topN: 6,
  hideBackground: false,
  logScale: false,
  usePostAge: false,
  selectedKeys: new Set(),
  traceKeys: [],
  traceBaseWidths: [],
  traceBaseOpacities: [],
  openDrawerKey: null,
  patternFilter: "",
  searchQuery: "",
  sortBy: "absolute_growth",
  sortDir: "desc",
  pollTimer: null,
  activeRunId: null,
};

const PALETTE = [
  "#e05a33", "#4d88b5", "#4ca771", "#d99b26",
  "#8e7cc3", "#c94f56", "#3d9991", "#b57c4d",
];

const $ = (id) => document.getElementById(id);

function escapeHtml(str) {
  return String(str ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function showToast(message, type = "info") {
  const container = $("toast-container");
  const el = document.createElement("div");
  el.className = `toast toast-${type}`;
  el.innerHTML = `<span>${escapeHtml(message)}</span>`;
  container.appendChild(el);
  setTimeout(() => el.remove(), 4200);
}

function extractApiError(errBody, fallback) {
  if (!errBody) return fallback;
  if (typeof errBody.detail === "string") return errBody.detail;
  if (Array.isArray(errBody.detail)) {
    return errBody.detail
      .map((d) => `${(d.loc || []).slice(-1)[0] || "field"}: ${d.msg}`)
      .join("; ");
  }
  return fallback;
}

function patternBadgeClass(pattern) {
  return "badge badge-" + String(pattern || "").replace(/\s+/g, "-");
}

function themeColors() {
  const isLight = document.documentElement.getAttribute("data-theme") === "light";
  return {
    bg: "rgba(0,0,0,0)",
    text: isLight ? "#1c1b18" : "#f2efe9",
    grid: isLight ? "#e5e0d5" : "#282723",
  };
}

function renderSparkline(pts, pattern) {
  if (!pts || pts.length < 2) return '<span class="muted">—</span>';
  const scores = pts.map((p) => p.score);
  const min = Math.min(...scores);
  const max = Math.max(...scores);
  const span = max - min || 1;
  const w = 58;
  const h = 20;
  const coords = scores
    .map((s, idx) => {
      const x = (idx / (scores.length - 1)) * (w - 4) + 2;
      const y = h - 2 - ((s - min) / span) * (h - 4);
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ");
  const stroke =
    pattern === "late accelerator" ? "#4ca771"
    : pattern === "early peaker" ? "#d99b26"
    : pattern === "declining" ? "#c94f56"
    : "#4d88b5";
  return `<svg class="sparkline" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}">
    <polyline fill="none" stroke="${stroke}" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" points="${coords}" />
  </svg>`;
}

async function fetchRuns() {
  const res = await fetch("/api/runs");
  const data = await res.json();
  state.runs = data.runs || [];
  state.hasCsv = Boolean(data.has_csv);

  const select = $("run-select");
  select.innerHTML = "";

  state.runs.forEach((run) => {
    const opt = document.createElement("option");
    opt.value = `db:${run.run_id}`;
    const dt = new Date(run.started_at).toLocaleString();
    opt.textContent = `${run.subreddits} (${run.sort}) · ${run.status} · ${dt}`;
    select.appendChild(opt);
  });

  if (state.hasCsv) {
    const opt = document.createElement("option");
    opt.value = "csv:";
    opt.textContent = "post_history.csv (local file)";
    select.appendChild(opt);
  }

  if (select.options.length === 0) {
    const opt = document.createElement("option");
    opt.value = "";
    opt.textContent = "No runs yet";
    select.appendChild(opt);
  }

  if (state.runs.length > 0 && !state.selectedRunId && state.selectedSource === "db") {
    state.selectedRunId = state.runs[0].run_id;
  } else if (state.runs.length === 0 && state.hasCsv) {
    state.selectedSource = "csv";
    state.selectedRunId = "";
  }

  const currentVal = `${state.selectedSource}:${state.selectedRunId}`;
  if ([...select.options].some((o) => o.value === currentVal)) {
    select.value = currentVal;
  }

  const canDelete = state.selectedSource === "db" && Boolean(state.selectedRunId);
  $("btn-delete-run").classList.toggle("hidden", !canDelete);

  return updateLiveBanner();
}

function updateLiveBanner() {
  const running = state.runs.find((r) => r.status === "running");
  const pill = $("live-status");
  const progWrap = $("progress-wrap");
  const btnStop = $("btn-stop");

  if (running) {
    state.wasRunning = true;
    state.activeRunId = running.run_id;
    pill.textContent = `Polling (${running.subreddits})`;
    pill.className = "status-pill status-running";
    progWrap.classList.remove("hidden");
    btnStop.classList.remove("hidden");
    const pct = Math.round((running.snapshots_completed / Math.max(running.snapshots_total, 1)) * 100);
    $("progress-label").textContent = `Snapshot ${running.snapshots_completed} / ${running.snapshots_total}`;
    $("progress-error").textContent = running.last_error || "";
    $("progress-fill").style.width = `${pct}%`;

    const shouldRefreshAnalysis =
      running.run_id === state.selectedRunId &&
      running.snapshots_completed > 0 &&
      running.snapshots_completed !== state.lastSnapshotsCompleted;

    if (!state.pollTimer) {
      state.pollTimer = setInterval(async () => {
        const refreshNeeded = await fetchRuns();
        if (refreshNeeded || !state.analysis) {
          await fetchAnalysis();
        }
      }, 4000);
    }
    return shouldRefreshAnalysis;
  }

  const justFinished = state.wasRunning;
  state.wasRunning = false;
  const finishedRun = state.runs.find((r) => r.run_id === state.activeRunId);
  state.activeRunId = null;

  pill.textContent = "Idle";
  pill.className = "status-pill status-idle";
  progWrap.classList.add("hidden");
  btnStop.classList.add("hidden");
  if (state.pollTimer) {
    clearInterval(state.pollTimer);
    state.pollTimer = null;
  }

  if (justFinished && finishedRun) {
    if (finishedRun.status === "completed") {
      showToast(`Tracking run completed (${finishedRun.snapshots_completed} snapshots).`, "success");
    } else if (finishedRun.status === "failed") {
      showToast(`Tracking run failed: ${finishedRun.last_error || "unknown error"}`, "error");
    } else {
      showToast(`Tracking run ${finishedRun.status}.`, "info");
    }
    return true;
  }
  return false;
}

async function fetchAnalysis() {
  const selectedRun = state.runs.find((r) => r.run_id === state.selectedRunId);
  const isWaitingFirstSnap =
    selectedRun && selectedRun.status === "running" && selectedRun.snapshots_completed === 0;

  if (state.runs.length === 0 && !state.hasCsv) {
    toggleDataViews(false, false);
    return;
  }

  const params = new URLSearchParams({
    source: state.selectedSource,
    include_stickied: String(state.includeStickied),
  });
  if (state.selectedSource === "db" && state.selectedRunId) {
    params.set("run_id", state.selectedRunId);
  }
  if (state.selectedSubreddit) {
    params.set("subreddit", state.selectedSubreddit);
  }

  const res = await fetch(`/api/analysis?${params.toString()}`);
  if (!res.ok) {
    toggleDataViews(false, Boolean(isWaitingFirstSnap));
    return;
  }

  state.analysis = await res.json();
  if (selectedRun) {
    state.lastSnapshotsCompleted = selectedRun.snapshots_completed;
  }
  populateSubredditFilter(state.analysis.subreddits || []);
  toggleDataViews(true, false);
  renderKPIs();
  renderBenchmarks();
  renderMainChart();
  renderLeaderboard();
  updateExportLinks();

  if (state.openDrawerKey) {
    openDrawer(state.openDrawerKey);
  }
}

function toggleDataViews(hasData, isPendingFirstSnap) {
  $("pending-banner").classList.toggle("hidden", !isPendingFirstSnap || hasData);
  $("empty-state").classList.toggle("hidden", hasData || isPendingFirstSnap);
  $("kpi-strip").classList.toggle("hidden", !hasData);
  $("benchmark-strip").classList.toggle("hidden", !hasData);
  $("chart-section").classList.toggle("hidden", !hasData);
  $("leaderboard-section").classList.toggle("hidden", !hasData);
}

function populateSubredditFilter(subs) {
  const select = $("subreddit-filter");
  const prev = state.selectedSubreddit;
  select.innerHTML = '<option value="">All Subreddits</option>';
  subs.forEach((sub) => {
    const opt = document.createElement("option");
    opt.value = sub;
    opt.textContent = `r/${sub}`;
    select.appendChild(opt);
  });
  if (subs.includes(prev)) {
    select.value = prev;
  } else {
    state.selectedSubreddit = "";
  }
}

function renderKPIs() {
  const k = state.analysis.kpis;
  $("kpi-total").textContent = k.total_posts;
  $("kpi-breakdown").textContent = `${k.steady_climbers} steady · ${k.early_peakers} early peakers`;
  $("kpi-fastest-val").textContent = `+${k.fastest_post.absolute_growth} pts`;
  $("kpi-fastest-title").textContent = k.fastest_post.title;
  $("kpi-vel-val").textContent = `${k.highest_velocity_post.velocity_pts_per_hr} pts/hr`;
  $("kpi-vel-title").textContent = k.highest_velocity_post.title;
  $("kpi-acc-count").textContent = k.late_accelerators;
  $("kpi-cons-val").textContent = k.most_consistent_post.consistency.toFixed(3);
  $("kpi-cons-title").textContent = k.most_consistent_post.title;
}

function renderBenchmarks() {
  const strip = $("benchmark-strip");
  const benchmarks = state.analysis.subreddit_benchmarks || [];
  if (benchmarks.length < 2) {
    strip.classList.add("hidden");
    strip.innerHTML = "";
    return;
  }
  strip.classList.remove("hidden");
  strip.innerHTML = benchmarks
    .map(
      (b) => `
      <div class="benchmark-card">
        <div class="benchmark-top">
          <span class="badge badge-sub">r/${escapeHtml(b.subreddit)}</span>
          <span class="muted">${b.post_count} posts · median ${b.median_velocity} pts/hr</span>
        </div>
        <div class="truncate"><strong>Top (+${b.top_growth}):</strong> ${escapeHtml(b.top_title)}</div>
      </div>
    `
    )
    .join("");
}

function renderMainChart() {
  const { posts, trajectories } = state.analysis;
  const tc = themeColors();
  const hasSelection = state.selectedKeys.size > 0;
  const topIds = new Set(posts.slice(0, state.topN).map((p) => p.post_key));

  $("btn-clear-isolate").classList.toggle("hidden", !hasSelection);

  const traces = [];
  state.traceKeys = [];
  state.traceBaseWidths = [];
  state.traceBaseOpacities = [];
  let colorIdx = 0;

  posts.forEach((post) => {
    const key = post.post_key;
    const pts = trajectories[key] || [];
    if (!pts.length) return;

    const isSelected = state.selectedKeys.has(key);
    const isHighlighted = hasSelection ? isSelected : topIds.has(key);

    if (state.hideBackground && !isHighlighted) return;

    const color = isHighlighted ? PALETTE[colorIdx++ % PALETTE.length] : "#7a766d";
    const width = isHighlighted ? 2.6 : 1.0;
    const opacity = isHighlighted ? 0.94 : (hasSelection ? 0.12 : 0.22);

    state.traceKeys.push(key);
    state.traceBaseWidths.push(width);
    state.traceBaseOpacities.push(opacity);

    const xVals = pts.map((p) => (state.usePostAge ? p.post_age_hours : p.snapshot_time));
    const yVals = pts.map((p) => p[state.yMode]);

    traces.push({
      type: "scatter",
      mode: pts.length === 1 ? "markers" : "lines+markers",
      name: `r/${post.subreddit}: ${post.title.slice(0, 34)}`,
      showlegend: isHighlighted,
      x: xVals,
      y: yVals,
      line: { width, color },
      marker: { size: isHighlighted ? 6 : 3, color },
      opacity,
      hovertemplate:
        `<b>${escapeHtml(post.title.slice(0, 55))}</b><br>` +
        `r/${escapeHtml(post.subreddit)} · ${escapeHtml(post.pattern)}<br>` +
        `Score: %{customdata[0]} (Gain: +%{customdata[1]})<br>` +
        `Velocity: %{customdata[2]} pts/hr · Comments: %{customdata[3]}<extra></extra>`,
      customdata: pts.map((p) => [p.score, p.net_gain, p.velocity, p.num_comments]),
    });
  });

  const yLabels = {
    score: "Reddit Score",
    net_gain: "Net Score Gain (+Δ)",
    velocity: "Velocity (pts / hr)",
    num_comments: "Comment Count",
  };

  const useLog = state.logScale && state.yMode !== "net_gain" && state.yMode !== "velocity";
  if (useLog && traces.length > 0) {
    const hasPositive = traces.some((t) => t.y.some((v) => v > 0));
    if (!hasPositive) {
      showToast("Log scale requires positive values; showing linear fallback.", "info");
    }
  }

  const hasAnyLegend = traces.some((t) => t.showlegend);
  const layout = {
    uirevision: "true",
    paper_bgcolor: tc.bg,
    plot_bgcolor: tc.bg,
    font: { color: tc.text, size: 12 },
    margin: { t: 18, r: 20, b: hasAnyLegend ? 50 : 35, l: 60 },
    hovermode: "closest",
    showlegend: hasAnyLegend,
    legend: { orientation: "h", y: -0.22, font: { size: 11 } },
    xaxis: {
      title: state.usePostAge ? "Post Age (hours since creation)" : "Snapshot Time (UTC)",
      gridcolor: tc.grid,
    },
    yaxis: {
      title: yLabels[state.yMode],
      type: useLog ? "log" : "linear",
      gridcolor: tc.grid,
    },
  };

  Plotly.react("trajectory-chart", traces, layout, { responsive: true, displaylogo: false });
}

function highlightTrace(hoveredKey) {
  if (!state.traceKeys.length) return;
  const widths = state.traceKeys.map((k, idx) =>
    hoveredKey && k === hoveredKey ? 3.8 : state.traceBaseWidths[idx]
  );
  const opacities = state.traceKeys.map((k, idx) => {
    if (!hoveredKey) return state.traceBaseOpacities[idx];
    return k === hoveredKey ? 1.0 : Math.min(state.traceBaseOpacities[idx], 0.14);
  });
  Plotly.restyle("trajectory-chart", { "line.width": widths, opacity: opacities });
}

function renderLeaderboard() {
  const tbody = $("leaderboard-body");
  let rows = [...state.analysis.posts];

  if (state.patternFilter) {
    rows = rows.filter((r) => r.pattern === state.patternFilter);
  }
  if (state.searchQuery) {
    const q = state.searchQuery.toLowerCase();
    rows = rows.filter(
      (r) => r.title.toLowerCase().includes(q) || (r.author || "").toLowerCase().includes(q)
    );
  }

  rows.sort((a, b) => {
    const va = a[state.sortBy] ?? 0;
    const vb = b[state.sortBy] ?? 0;
    if (typeof va === "string") {
      return state.sortDir === "asc" ? va.localeCompare(vb) : vb.localeCompare(va);
    }
    return state.sortDir === "asc" ? va - vb : vb - va;
  });

  tbody.innerHTML = rows
    .map((r, idx) => {
      const checked = state.selectedKeys.has(r.post_key) ? "checked" : "";
      const pts = state.analysis.trajectories[r.post_key] || [];
      const hotRank = r.rank_last > 0 ? `#${r.rank_last}` : "—";
      const rankDeltaHtml =
        r.rank_change > 0
          ? `<span class="rank-delta rank-up">▲${r.rank_change}</span>`
          : r.rank_change < 0
          ? `<span class="rank-delta rank-down">▼${Math.abs(r.rank_change)}</span>`
          : "";
      const pctText = r.percentage_growth_rate !== null && r.percentage_growth_rate !== undefined
        ? `${r.percentage_growth_rate}%`
        : "N/A";

      return `
      <tr data-post-key="${escapeHtml(r.post_key)}">
        <td class="col-check" onclick="event.stopPropagation()">
          <input type="checkbox" class="row-check" data-post-key="${escapeHtml(r.post_key)}" ${checked} />
        </td>
        <td class="muted">${idx + 1}</td>
        <td>${hotRank}${rankDeltaHtml}</td>
        <td class="post-title-cell">
          <a class="post-title-link" href="${escapeHtml(r.permalink || '#')}" target="_blank" onclick="event.stopPropagation()">
            ${escapeHtml(r.title)}
          </a>
          <div class="post-meta">r/${escapeHtml(r.subreddit)} · u/${escapeHtml(r.author || 'unknown')} · ${r.snapshot_count} snaps</div>
        </td>
        <td>${renderSparkline(pts, r.pattern)}</td>
        <td><span class="${patternBadgeClass(r.pattern)}">${escapeHtml(r.pattern)}</span></td>
        <td class="num"><strong>${r.last_score}</strong></td>
        <td class="num">${r.absolute_growth >= 0 ? "+" : ""}${r.absolute_growth} <span class="muted">(${pctText})</span></td>
        <td class="num">${r.velocity_pts_per_hr} pts/h</td>
        <td class="num">${r.consistency.toFixed(3)}</td>
        <td class="num">${r.comment_last} <span class="muted">(+${r.comment_growth})</span></td>
        <td class="num">${r.post_age_hours}h</td>
      </tr>
    `;
    })
    .join("");

  tbody.querySelectorAll(".row-check").forEach((chk) => {
    chk.addEventListener("change", (e) => {
      const key = e.target.dataset.postKey;
      if (e.target.checked) state.selectedKeys.add(key);
      else state.selectedKeys.delete(key);
      renderMainChart();
    });
  });

  tbody.querySelectorAll("tr").forEach((tr) => {
    tr.addEventListener("click", () => openDrawer(tr.dataset.postKey));
    tr.addEventListener("mouseenter", () => highlightTrace(tr.dataset.postKey));
    tr.addEventListener("mouseleave", () => highlightTrace(null));
  });
}

function openDrawer(postKey) {
  const post = state.analysis.posts.find((p) => p.post_key === postKey);
  const pts = state.analysis.trajectories[postKey] || [];
  if (!post) return;

  state.openDrawerKey = postKey;
  $("drawer-sub").textContent = `r/${post.subreddit}`;
  $("drawer-pattern").className = patternBadgeClass(post.pattern);
  $("drawer-pattern").textContent = post.pattern;
  $("drawer-title").textContent = post.title;
  $("drawer-link").href = post.permalink || "#";

  $("drawer-stats").innerHTML = `
    <div class="stat-box"><span>Score</span><strong>${post.first_score} → ${post.last_score}</strong></div>
    <div class="stat-box"><span>Velocity</span><strong>${post.velocity_pts_per_hr} pts/hr</strong></div>
    <div class="stat-box"><span>Consistency</span><strong>${post.consistency.toFixed(3)}</strong></div>
    <div class="stat-box"><span>Trend R²</span><strong>${(post.trend_r2 ?? 0).toFixed(2)}</strong></div>
    <div class="stat-box"><span>Projected +2h</span><strong>${post.projected_2h_score ?? post.last_score}</strong></div>
    <div class="stat-box"><span>Comments</span><strong>${post.comment_last} (+${post.comment_growth})</strong></div>
  `;

  $("drawer-isolate").onclick = () => {
    state.selectedKeys = new Set([postKey]);
    renderMainChart();
    renderLeaderboard();
    closeDrawer();
  };

  const tc = themeColors();
  Plotly.react(
    "drawer-chart",
    [
      {
        type: "scatter",
        mode: "lines+markers",
        name: "Score",
        x: pts.map((p) => p.snapshot_time),
        y: pts.map((p) => p.score),
        line: { color: "#e05a33", width: 2.5 },
      },
      {
        type: "scatter",
        mode: "lines+markers",
        name: "Comments",
        yaxis: "y2",
        x: pts.map((p) => p.snapshot_time),
        y: pts.map((p) => p.num_comments),
        line: { color: "#4d88b5", width: 2, dash: "dot" },
      },
    ],
    {
      uirevision: "true",
      paper_bgcolor: tc.bg,
      plot_bgcolor: tc.bg,
      font: { color: tc.text, size: 11 },
      margin: { t: 15, r: 45, b: 35, l: 45 },
      xaxis: { gridcolor: tc.grid },
      yaxis: { title: "Score", gridcolor: tc.grid },
      yaxis2: { title: "Comments", overlaying: "y", side: "right" },
      legend: { orientation: "h", y: -0.25 },
    },
    { responsive: true, displaylogo: false }
  );

  $("drawer-table-body").innerHTML = pts
    .map(
      (p) => `
      <tr>
        <td>${new Date(p.snapshot_time).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</td>
        <td class="num">${p.score}</td>
        <td class="num">+${p.net_gain}</td>
        <td class="num">${p.velocity}</td>
        <td class="num">${p.num_comments}</td>
      </tr>
    `
    )
    .join("");

  $("drawer-backdrop").classList.remove("hidden");
  $("detail-drawer").classList.remove("hidden");
}

function closeDrawer() {
  state.openDrawerKey = null;
  $("drawer-backdrop").classList.add("hidden");
  $("detail-drawer").classList.add("hidden");
}

function updateExportLinks() {
  const params = new URLSearchParams({ source: state.selectedSource });
  if (state.selectedSource === "db" && state.selectedRunId) params.set("run_id", state.selectedRunId);
  if (state.selectedSubreddit) params.set("subreddit", state.selectedSubreddit);
  const qs = params.toString();
  $("exp-csv").href = `/api/export/csv?${qs}`;
  $("exp-json").href = `/api/export/json?${qs}`;
  $("exp-report").href = `/api/export/report?${qs}`;
}

async function seedDemo(btn) {
  if (btn) btn.disabled = true;
  try {
    const res = await fetch("/api/demo", { method: "POST" });
    if (!res.ok) {
      showToast("Failed to seed demo dataset.", "error");
      return;
    }
    const data = await res.json();
    state.selectedSource = "db";
    state.selectedRunId = data.run_id;
    state.selectedSubreddit = "";
    state.selectedKeys.clear();
    state.lastSnapshotsCompleted = -1;
    await fetchRuns();
    await fetchAnalysis();
    showToast("Loaded 3-hour demo dataset.", "success");
  } finally {
    if (btn) btn.disabled = false;
  }
}

function bindEvents() {
  $("run-select").addEventListener("change", async (e) => {
    if (!e.target.value) return;
    const [src, rid] = e.target.value.split(":");
    state.selectedSource = src;
    state.selectedRunId = rid || "";
    state.selectedKeys.clear();
    state.lastSnapshotsCompleted = -1;
    await fetchRuns();
    await fetchAnalysis();
  });

  $("btn-delete-run").addEventListener("click", async () => {
    if (!state.selectedRunId || state.selectedSource !== "db") return;
    const res = await fetch(`/api/runs/${state.selectedRunId}`, { method: "DELETE" });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      showToast(extractApiError(err, "Could not delete run."), "error");
      return;
    }
    showToast("Deleted run.", "success");
    state.selectedRunId = "";
    state.analysis = null;
    await fetchRuns();
    await fetchAnalysis();
  });

  $("subreddit-filter").addEventListener("change", async (e) => {
    state.selectedSubreddit = e.target.value;
    state.selectedKeys.clear();
    await fetchAnalysis();
  });

  $("btn-demo").addEventListener("click", () => seedDemo($("btn-demo")));
  $("btn-demo-empty").addEventListener("click", () => seedDemo($("btn-demo-empty")));

  $("btn-theme").addEventListener("click", () => {
    const cur = document.documentElement.getAttribute("data-theme");
    document.documentElement.setAttribute("data-theme", cur === "dark" ? "light" : "dark");
    if (state.analysis) renderMainChart();
    if (state.openDrawerKey) openDrawer(state.openDrawerKey);
  });

  $("btn-export").addEventListener("click", (e) => {
    e.stopPropagation();
    $("export-menu").classList.toggle("hidden");
  });
  document.addEventListener("click", () => $("export-menu").classList.add("hidden"));

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && state.openDrawerKey) {
      closeDrawer();
    } else if (e.key === "/" && document.activeElement.tagName !== "INPUT") {
      e.preventDefault();
      $("search-input")?.focus();
    }
  });

  $("launch-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const duration = parseFloat($("inp-duration").value);
    const interval = parseFloat($("inp-interval").value);
    const limit = parseInt($("inp-limit").value, 10);
    if (Number.isNaN(duration) || Number.isNaN(interval) || Number.isNaN(limit)) {
      showToast("Please enter valid numeric values for duration, interval, and limit.", "error");
      return;
    }

    const btn = $("btn-start");
    btn.disabled = true;
    try {
      const res = await fetch("/api/runs/start", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          subreddits: $("inp-subs").value,
          sort: $("inp-sort").value,
          duration_hours: duration,
          interval_minutes: interval,
          limit,
        }),
      });
      if (res.ok) {
        const data = await res.json();
        state.selectedSource = "db";
        state.selectedRunId = data.run_id;
        state.selectedKeys.clear();
        state.lastSnapshotsCompleted = -1;
        state.analysis = null;
        await fetchRuns();
        await fetchAnalysis();
        showToast(`Started tracking ${data.subreddits.map((s) => `r/${s}`).join(", ")}.`, "success");
      } else {
        const err = await res.json().catch(() => ({}));
        showToast(extractApiError(err, "Failed to start tracking run."), "error");
      }
    } finally {
      btn.disabled = false;
    }
  });

  $("btn-stop").addEventListener("click", async () => {
    if (!state.activeRunId) return;
    await fetch(`/api/runs/${state.activeRunId}/stop`, { method: "POST" });
    showToast("Stopping active run…", "info");
    await fetchRuns();
  });

  $("y-mode-pills").querySelectorAll(".pill").forEach((btn) => {
    btn.addEventListener("click", () => {
      $("y-mode-pills").querySelectorAll(".pill").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.yMode = btn.dataset.ymode;
      renderMainChart();
    });
  });

  $("trace-count-pills").querySelectorAll(".pill").forEach((btn) => {
    btn.addEventListener("click", () => {
      $("trace-count-pills").querySelectorAll(".pill").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.topN = parseInt(btn.dataset.topn, 10);
      renderMainChart();
    });
  });

  $("chk-hide-bg").addEventListener("change", (e) => {
    state.hideBackground = e.target.checked;
    renderMainChart();
  });

  $("chk-log").addEventListener("change", (e) => {
    state.logScale = e.target.checked;
    renderMainChart();
  });

  $("chk-age").addEventListener("change", (e) => {
    state.usePostAge = e.target.checked;
    renderMainChart();
  });

  $("chk-stickied").addEventListener("change", async (e) => {
    state.includeStickied = e.target.checked;
    await fetchAnalysis();
  });

  $("btn-clear-isolate").addEventListener("click", () => {
    state.selectedKeys.clear();
    renderMainChart();
    renderLeaderboard();
  });

  $("pattern-pills").querySelectorAll(".pill").forEach((btn) => {
    btn.addEventListener("click", () => {
      $("pattern-pills").querySelectorAll(".pill").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.patternFilter = btn.dataset.pattern;
      renderLeaderboard();
    });
  });

  $("search-input").addEventListener("input", (e) => {
    state.searchQuery = e.target.value;
    renderLeaderboard();
  });

  $("leaderboard-table").querySelectorAll("th[data-sort]").forEach((th) => {
    th.addEventListener("click", () => {
      const col = th.dataset.sort;
      if (!col) return;
      if (state.sortBy === col) {
        state.sortDir = state.sortDir === "desc" ? "asc" : "desc";
      } else {
        state.sortBy = col;
        state.sortDir = "desc";
      }
      renderLeaderboard();
    });
  });

  $("btn-close-drawer").addEventListener("click", closeDrawer);
  $("drawer-backdrop").addEventListener("click", closeDrawer);
}

(async function init() {
  bindEvents();
  await fetchRuns();
  await fetchAnalysis();
})();
