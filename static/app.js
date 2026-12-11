const state = {
  runs: [],
  hasCsv: false,
  selectedSource: "db", // "db" or "csv"
  selectedRunId: "",
  selectedSubreddit: "",
  analysis: null,
  yMode: "score",
  logScale: false,
  usePostAge: false,
  isolatedPostId: null,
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

  updateLiveBanner();
}

function updateLiveBanner() {
  const running = state.runs.find((r) => r.status === "running");
  const pill = $("live-status");
  const progWrap = $("progress-wrap");
  const btnStop = $("btn-stop");

  if (running) {
    state.activeRunId = running.run_id;
    pill.textContent = `Polling (${running.subreddits})`;
    pill.className = "status-pill status-running";
    progWrap.classList.remove("hidden");
    btnStop.classList.remove("hidden");
    const pct = Math.round((running.snapshots_completed / Math.max(running.snapshots_total, 1)) * 100);
    $("progress-label").textContent = `Snapshot ${running.snapshots_completed} / ${running.snapshots_total}`;
    $("progress-error").textContent = running.last_error || "";
    $("progress-fill").style.width = `${pct}%`;

    if (!state.pollTimer) {
      state.pollTimer = setInterval(async () => {
        await fetchRuns();
        await fetchAnalysis();
      }, 4000);
    }
  } else {
    state.activeRunId = null;
    pill.textContent = "Idle";
    pill.className = "status-pill status-idle";
    progWrap.classList.add("hidden");
    btnStop.classList.add("hidden");
    if (state.pollTimer) {
      clearInterval(state.pollTimer);
      state.pollTimer = null;
    }
  }
}

async function fetchAnalysis() {
  if (state.runs.length === 0 && !state.hasCsv) {
    toggleDataViews(false);
    return;
  }

  const params = new URLSearchParams({ source: state.selectedSource });
  if (state.selectedSource === "db" && state.selectedRunId) {
    params.set("run_id", state.selectedRunId);
  }
  if (state.selectedSubreddit) {
    params.set("subreddit", state.selectedSubreddit);
  }

  const res = await fetch(`/api/analysis?${params.toString()}`);
  if (!res.ok) {
    toggleDataViews(false);
    return;
  }

  state.analysis = await res.json();
  populateSubredditFilter(state.analysis.subreddits || []);
  toggleDataViews(true);
  renderKPIs();
  renderMainChart();
  renderLeaderboard();
  updateExportLinks();
}

function toggleDataViews(hasData) {
  $("empty-state").classList.toggle("hidden", hasData);
  $("kpi-strip").classList.toggle("hidden", !hasData);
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

function renderMainChart() {
  const { posts, trajectories } = state.analysis;
  const tc = themeColors();
  const topIds = new Set(posts.slice(0, 6).map((p) => p.post_id));

  $("btn-clear-isolate").classList.toggle("hidden", !state.isolatedPostId);

  const traces = [];
  let colorIdx = 0;

  posts.forEach((post) => {
    const pts = trajectories[post.post_id] || [];
    if (!pts.length) return;

    const isIsolated = state.isolatedPostId === post.post_id;
    const isHighlighted = state.isolatedPostId ? isIsolated : topIds.has(post.post_id);
    const color = isHighlighted ? PALETTE[colorIdx++ % PALETTE.length] : "#64748b";

    const xVals = pts.map((p) => (state.usePostAge ? p.post_age_hours : p.snapshot_time));
    const yVals = pts.map((p) => p[state.yMode]);

    traces.push({
      type: "scatter",
      mode: pts.length === 1 ? "markers" : "lines+markers",
      name: `r/${post.subreddit}: ${post.title.slice(0, 34)}`,
      x: xVals,
      y: yVals,
      line: { width: isHighlighted ? 2.8 : 1.1, color },
      marker: { size: isHighlighted ? 6 : 3, color },
      opacity: isHighlighted ? 0.96 : (state.isolatedPostId ? 0.12 : 0.25),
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

  const layout = {
    paper_bgcolor: tc.bg,
    plot_bgcolor: tc.bg,
    font: { color: tc.text, size: 12 },
    margin: { t: 18, r: 20, b: 50, l: 60 },
    hovermode: "closest",
    showlegend: true,
    legend: { orientation: "h", y: -0.22, font: { size: 11 } },
    xaxis: {
      title: state.usePostAge ? "Post Age (hours since creation)" : "Snapshot Time (UTC)",
      gridcolor: tc.grid,
    },
    yaxis: {
      title: yLabels[state.yMode],
      type: state.logScale && state.yMode !== "net_gain" && state.yMode !== "velocity" ? "log" : "linear",
      gridcolor: tc.grid,
    },
  };

  Plotly.newPlot("trajectory-chart", traces, layout, { responsive: true, displaylogo: false });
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
    .map(
      (r, idx) => `
      <tr data-post-id="${escapeHtml(r.post_id)}">
        <td>${idx + 1}</td>
        <td class="post-title-cell">
          <a class="post-title-link" href="${escapeHtml(r.permalink || '#')}" target="_blank" onclick="event.stopPropagation()">
            ${escapeHtml(r.title)}
          </a>
          <div class="post-meta">r/${escapeHtml(r.subreddit)} · u/${escapeHtml(r.author || 'unknown')} · ${r.snapshot_count} snaps</div>
        </td>
        <td><span class="${patternBadgeClass(r.pattern)}">${escapeHtml(r.pattern)}</span></td>
        <td class="num"><strong>${r.last_score}</strong></td>
        <td class="num">${r.absolute_growth >= 0 ? "+" : ""}${r.absolute_growth} <span class="muted">(${r.percentage_growth_rate}%)</span></td>
        <td class="num">${r.velocity_pts_per_hr} pts/h</td>
        <td class="num">${r.consistency.toFixed(3)}</td>
        <td class="num">${r.comment_last} <span class="muted">(+${r.comment_growth})</span></td>
        <td class="num">${r.post_age_hours}h</td>
      </tr>
    `
    )
    .join("");

  tbody.querySelectorAll("tr").forEach((tr) => {
    tr.addEventListener("click", () => openDrawer(tr.dataset.postId));
  });
}

function openDrawer(postId) {
  const post = state.analysis.posts.find((p) => p.post_id === postId);
  const pts = state.analysis.trajectories[postId] || [];
  if (!post) return;

  $("drawer-sub").textContent = `r/${post.subreddit}`;
  $("drawer-pattern").className = patternBadgeClass(post.pattern);
  $("drawer-pattern").textContent = post.pattern;
  $("drawer-title").textContent = post.title;
  $("drawer-link").href = post.permalink || "#";

  $("drawer-stats").innerHTML = `
    <div class="stat-box"><span>Score</span><strong>${post.first_score} → ${post.last_score}</strong></div>
    <div class="stat-box"><span>Velocity</span><strong>${post.velocity_pts_per_hr} pts/hr</strong></div>
    <div class="stat-box"><span>Consistency</span><strong>${post.consistency.toFixed(3)}</strong></div>
    <div class="stat-box"><span>Comments</span><strong>${post.comment_last} (+${post.comment_growth})</strong></div>
    <div class="stat-box"><span>Rank Change</span><strong>${post.rank_change >= 0 ? "+" : ""}${post.rank_change}</strong></div>
    <div class="stat-box"><span>Post Age</span><strong>${post.post_age_hours} hrs</strong></div>
  `;

  $("drawer-isolate").onclick = () => {
    state.isolatedPostId = postId;
    renderMainChart();
    closeDrawer();
  };

  const tc = themeColors();
  Plotly.newPlot(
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

async function seedDemo() {
  const res = await fetch("/api/demo", { method: "POST" });
  const data = await res.json();
  state.selectedSource = "db";
  state.selectedRunId = data.run_id;
  state.selectedSubreddit = "";
  state.isolatedPostId = null;
  await fetchRuns();
  await fetchAnalysis();
}

function bindEvents() {
  $("run-select").addEventListener("change", async (e) => {
    const [src, rid] = e.target.value.split(":");
    state.selectedSource = src;
    state.selectedRunId = rid || "";
    state.isolatedPostId = null;
    await fetchAnalysis();
  });

  $("subreddit-filter").addEventListener("change", async (e) => {
    state.selectedSubreddit = e.target.value;
    state.isolatedPostId = null;
    await fetchAnalysis();
  });

  $("btn-demo").addEventListener("click", seedDemo);
  $("btn-demo-empty").addEventListener("click", seedDemo);

  $("btn-theme").addEventListener("click", () => {
    const cur = document.documentElement.getAttribute("data-theme");
    document.documentElement.setAttribute("data-theme", cur === "dark" ? "light" : "dark");
    if (state.analysis) renderMainChart();
  });

  $("btn-export").addEventListener("click", (e) => {
    e.stopPropagation();
    $("export-menu").classList.toggle("hidden");
  });
  document.addEventListener("click", () => $("export-menu").classList.add("hidden"));

  $("launch-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const payload = {
      subreddits: $("inp-subs").value,
      sort: $("inp-sort").value,
      duration_hours: parseFloat($("inp-duration").value),
      interval_minutes: parseFloat($("inp-interval").value),
      limit: parseInt($("inp-limit").value, 10),
    };
    const res = await fetch("/api/runs/start", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (res.ok) {
      const data = await res.json();
      state.selectedSource = "db";
      state.selectedRunId = data.run_id;
      await fetchRuns();
      await fetchAnalysis();
    } else {
      const err = await res.json();
      alert(err.detail || "Failed to start tracking run.");
    }
  });

  $("btn-stop").addEventListener("click", async () => {
    if (!state.activeRunId) return;
    await fetch(`/api/runs/${state.activeRunId}/stop`, { method: "POST" });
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

  $("chk-log").addEventListener("change", (e) => {
    state.logScale = e.target.checked;
    renderMainChart();
  });

  $("chk-age").addEventListener("change", (e) => {
    state.usePostAge = e.target.checked;
    renderMainChart();
  });

  $("btn-clear-isolate").addEventListener("click", () => {
    state.isolatedPostId = null;
    renderMainChart();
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
