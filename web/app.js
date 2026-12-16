"use strict";

const $ = id => document.getElementById(id);
const statuses = new Map(Object.entries({
  pending: "Pending", running: "Running", waiting: "Waiting",
  done: "Complete", failed: "Failed", skipped: "Skipped", partial: "Partial"
}));
const closed = item => ["done", "skipped"].includes(item.status);
const issues = item => ["failed", "partial", "waiting", "skipped"].includes(item.status);
const stateOf = item => statuses.has(item.status) ? item.status : "pending";
const percent = item => Math.min(100, Math.max(0, Math.round(Number(item.progress) || 0)));
const stringTime = (s, options) => {
  const date = new Date(s);
  return s && Number.isFinite(+date) ? date.toLocaleString(undefined, options) : "";
};
const stamp = s => stringTime(s, {month: "short", day: "numeric", hour: "numeric", minute: "2-digit"});
const clock = s => stringTime(s, {hour: "numeric", minute: "2-digit", second: "2-digit"});
const join = parts => parts.filter(Boolean).join("  ·  ");

let selected = new URLSearchParams(location.search).get("run") || "";
let run = null, stages = [], jobs = [], events = [];
let issueIndex = 0, eventLimit = 10, issuesOnly = false;
let activeRequest = null, timer = null, signature = "", historySignature = "";
let timings = [], lastPolled;
const expanded = new Map();

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text != null) node.textContent = String(text);
  return node;
}

function icon(name) {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  const use = document.createElementNS(ns, "use");
  use.setAttribute("href", "#" + name);
  svg.append(use);
  svg.setAttribute("aria-hidden", "true");
  svg.setAttribute("class", "icon");
  return svg;
}

function button(label, className, action) {
  const b = element("button", className, label);
  b.type = "button";
  b.addEventListener("click", action);
  return b;
}

function statusMark(item, number) {
  const state = stateOf(item);
  const mark = element("span", "mark " + state);
  mark.setAttribute("aria-hidden", "true");
  if (state === "pending") mark.textContent = number || "";
  else mark.append(icon(state === "done" ? "check" : state === "partial" ? "failed" : state));
  return mark;
}

function sourceLink(url, label = "Source") {
  try {
    const parsed = new URL(url);
    if (!["https:", "http:"].includes(parsed.protocol) || parsed.username || parsed.password) return;
    const link = element("a", "", label);
    link.href = parsed.href;
    link.title = parsed.href;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    link.append(icon("open"));
    return link;
  } catch { return; }
}

function duration(seconds) {
  if (!Number.isFinite(seconds)) return "";
  const n = Math.max(0, Math.round(seconds));
  if (n < 60) return n + "s";
  if (n < 3600) return Math.floor(n / 60) + "m " + n % 60 + "s";
  return Math.floor(n / 3600) + "h " + Math.floor(n / 60) % 60 + "m";
}

// A paused or blocked run has remaining work but no reliable finish time.
function timing(item, now) {
  const end = item.finished || run.finished;
  const active = item.status === "running";
  const elapsed = item.started && (active || end) && duration(((end ? Date.parse(end) : now) - Date.parse(item.started)) / 1000);
  const estimate = "eta" in item ? item.eta : item.estimate;
  let remaining = "";
  if (!closed(item) && !item.finished) {
    if (!Number.isFinite(estimate)) remaining = "ETA unknown";
    else if (item.status === "running" && run.status === "running" && !isStale(now)) {
      remaining = estimate > 0 ? "ETA " + duration(estimate) : "Estimating…";
    } else remaining = "~" + duration(estimate) + " of work";
  }
  return join([elapsed && (elapsed === "0s" ? "<1s" : elapsed) + " elapsed", remaining]);
}

function addTime(node, item) {
  timings.push({node, item});
  node.title = join([
    item.started && "Started " + stamp(item.started),
    item.finished && "Ended " + stamp(item.finished),
    !closed(item) && "Estimates exclude pauses"
  ]);
}

function isStale(now) {
  return run && run.status === "running" &&
    now - Date.parse(run.updated || run.started) > 300000;
}

function tick() {
  if (!run) return;
  const now = Date.now();
  $("stale").hidden = !isStale(now);
  if (!$("stale").hidden) {
    $("stale").textContent = "No progress update since " + stamp(run.updated || run.started) +
      ". Check the active workers before relying on the time estimate.";
  }
  for (const {node, item} of timings) {
    const text = timing(item, now);
    if (node.textContent !== text) node.textContent = text;
    node.hidden = !text;
  }
}

function renderOverview() {
  $("label").textContent = run.label || run.id || "Research run";
  document.title = $("label").textContent + " · Roblox Research Desk";
  const state = stateOf(run);
  $("status").className = "state " + state;
  $("status").textContent = statuses.get(state);
  $("timestamps").textContent = join([
    run.started && "Started " + stamp(run.started),
    run.finished ? "Finished " + stamp(run.finished) : run.updated && "Updated " + clock(run.updated)
  ]);
  const outcome = $("review-outcome");
  const subject = jobs.find(job => job.task.id === "subject")?.task;
  outcome.hidden = true;
  if (run.withdrawn) {
    outcome.textContent = "Recommendation withdrawn. Read the corrected report. Completed tasks below preserve the original review.";
    outcome.hidden = false;
  } else if (run.roblox_lock) {
    const d = run.roblox_lock.selection;
    outcome.textContent = "Roblox ranking frozen · " + (d.selected ||
      (d.leaders.length ? "Tie · " + d.leaders.join(" · ") : "No rising-chart mentions")) +
      " · Social checks can only add evidence";
    outcome.hidden = false;
  }
  renderRanks(subject);
  $("report-link").hidden = !run.report;
  if (run.report) $("report-link").href = "/report?run=" + encodeURIComponent(run.id);
  $("run-id").textContent = join([run.id && "Run ID " + run.id, "Local time", "Estimates exclude pauses"]);
  $("percentage").textContent = percent(run) + "%";
  $("overall-bar").value = percent(run);
  const settled = jobs.filter(j => j.task.status === "done").length;
  const count = element("span", "", settled + " of " + jobs.length + " tasks");
  count.title = "Counts finished tasks. Evidence is reported separately.";
  const time = element("span");
  addTime(time, run);
  $("timing").replaceChildren(count, time);
  $("metrics").replaceChildren();
  for (const [key, label] of [["charts", "Charts"], ["games", "Screened"], ["covered", "3/3 reviews"], ["transcripts", "Transcripts"]]) {
    const col = element("div");
    const value = run.metrics?.[key];
    const total = key === "covered" ? run.metrics?.references : key === "transcripts" ? run.metrics?.target : null;
    col.append(element("dt", "", label), element("dd", "", Number.isFinite(value) ? value.toLocaleString() + (total ? "/" + total : "") : "—"));
    $("metrics").append(col);
  }
}

// Finishing a check and establishing evidence are separate outcomes.
const evidenceLabels = new Map([
  ["trend.formats", "Format search"], ["format", "Format on Roblox"],
  ["subject", "Topic evidence"], ["fit", "Gameplay choice"]
]);
const usesCulture = () => ["manual-culture-v6", "manual-culture-v7", "manual-culture-v8", "manual-culture-v9", "manual-culture-v10", "manual-culture-v11", "manual-culture-v12"].includes(run?.workflow);
const requiresSubject = () => run?.workflow === "viral-subject-v5" || usesCulture();
const cultureLabels = new Map([
  ["trend.scan", "Roblox discovery"], ["trend.search", "Game references"], ["trend.activity", "Player history"],
  ["trend.topics", "Social check"], ["subject", "Subject ranking"],
  ["format", "Marketing format"], ["report", "Outcome"]
]);
const subjectLabels = new Map([
  ["trend.formats", "Format search"], ["format", "Format on Roblox"],
  ["subject", "Subject review"], ["report", "Outcome"]
]);
const choices = new Map([["tool", "Tools"], ["routing", "Routing"], ["counter", "Counter"]]);

function verdict(task) {
  if (task.status !== "done") return null;
  if (task.id === "subject") return ranked(task) ? "Ranked" : "Archived";
  if (task.id === "format") return task.receipt?.compared ? "Compared" : "Recorded";
  if (task.id === "fit") return choices.get(task.note);
  return null;
}

function renderEvidence() {
  const group = $("evidence");
  // Use the recorded tasks and order. Earlier runs may have no format search.
  const labels = usesCulture() ? cultureLabels :
    (requiresSubject() ? subjectLabels : evidenceLabels);
  const checks = jobs.filter(job => labels.has(job.task.id));
  group.hidden = !checks.length;
  group.replaceChildren(...checks.map(job => {
    const {task} = job;
    let result = verdict(task);
    let tone = stateOf(task);
    if (task.id === "report") {
      if (run.withdrawn || run.decision === "hold") {
        result = run.withdrawn ? "Withdrawn" : "No recommendation";
        tone = "partial";
      } else if (task.status === "done") {
        result = "Brief ready";
      }
    }
    const link = button(null, "evidence-link", ranked(task) ? showRanks : () => jumpTo(job));
    link.id = "evidence-" + job.key;
    link.title = ranked(task) ? "Open subject rankings" : "Show task · " + task.title;
    link.append(element("span", "", result === "Archived" ? "Subject review" : labels.get(task.id)),
      element("span", "state " + tone, result || statuses.get(stateOf(task))));
    return link;
  }));
}

function formatDetails(receipt) {
  const info = element("div", "format-details");
  if (receipt.name) info.append(element("strong", "", receipt.name));
  const count = n => Number.isInteger(n) && n >= 0 ? n.toLocaleString() : "unknown";
  info.append(element("p", "", "Format creators · " + count(receipt.creators_7d) +
    " in the last 7 days · " + count(receipt.creators_prev_7d) + " in the previous 7 days"));
  const matched = count(receipt.creator_count) + " independent Roblox " +
    (receipt.creator_count === 1 ? "creator" : "creators");
  const lift = receipt.compared > 0
    ? count(receipt.above_baseline) + " of " + count(receipt.compared) +
      (receipt.compared === 1 ? " clip" : " clips") + " above creator baseline"
    : "No comparable clips";
  info.append(element("p", "", join([matched, lift])));
  return info;
}

const ranked = task => task?.status === "done" && task.note === "ranked" &&
  task.receipt?.basis === "relative" && Array.isArray(task.receipt.ranking);
const numberLabel = n => Number.isFinite(n) ? n.toLocaleString() : "—";
const chartPlace = n => Number.isInteger(n) ? "#" + n : "—";
let rankSignature = "";

function showRanks() {
  const panel = $("subject-ranking");
  panel.focus({preventScroll: true});
  panel.scrollIntoView({block: "start"});
}

function subjectCell(row) {
  const cell = element("th", "subject-cell");
  cell.scope = "row";
  cell.append(element("strong", "", row.term));
  if (row.kind) cell.append(element("span", "secondary", row.kind));
  const links = element("div", "info");
  for (const url of new Set([...(row.links || []), ...(row.social_links || []), ...(row.indirect || [])])) {
    const label = row.indirect?.includes(url) ? "Indirect " : row.social_links?.includes(url) ? "Post " : "Source ";
    const link = sourceLink(url, label + (links.childElementCount + 1));
    if (link) links.append(link);
  }
  if (row.note || links.childElementCount || Number.isInteger(row.inclusive)) {
    const details = element("details");
    details.append(element("summary", "", row.note ? "Evidence" : "Sources"));
    if (row.note) details.append(element("p", "secondary", row.note));
    if (Number.isInteger(row.inclusive))
      details.append(element("p", "secondary", "Including uncertain accounts · " + row.inclusive));
    if (row.weekly_gap) details.append(element("p", "secondary", row.weekly_gap));
    if (links.childElementCount) details.append(links);
    cell.append(details);
  }
  return cell;
}

function weeklyCounts(row) {
  const pair = row.weekly;
  return Array.isArray(pair) && pair.length === 2 && pair.every(Number.isFinite)
    ? pair.map(numberLabel).join(" → ") : "—";
}

function weeklyPeriod(weeks) {
  const format = new Intl.DateTimeFormat(undefined, {timeZone: "UTC", month: "short", day: "numeric"});
  const ranges = (weeks || []).map(value => {
    const start = new Date(value + "T00:00:00Z");
    if (!Number.isFinite(+start)) return "";
    const end = new Date(start);
    end.setUTCDate(end.getUTCDate() + 6);
    return format.formatRange(start, end);
  });
  return ranges.length === 2 && ranges.every(Boolean) ? ranges.join(" → ") + " UTC" : "two consecutive weeks";
}

function rankTable(rows, view) {
  const matched = view.matched;
  const table = element("table");
  table.setAttribute("aria-label", view.label + " ranking");
  const head = element("thead");
  const line = element("tr");
  const columns = matched
    ? ["Rank", "Subject", view.column, "Players", "Excl. largest", "Initial dates only", "Accounts", "TikTok", "Reels", "Shorts", "Weekly TikTok posts"]
    : ["Rank", "Subject", view.column, "Players", "Top Trending", "Up and Coming", "Top Earning", "Weekly TikTok posts"];
  for (const title of columns) {
    const cell = element("th", "", title);
    cell.scope = "col";
    line.append(cell);
  }
  head.append(line);
  const body = element("tbody");
  const largest = rows.reduce((max, row) => Math.max(max, row.owners || 0), 0);
  for (const row of rows) {
    const tr = element("tr");
    const owners = element("td", "owner-count", numberLabel(row.owners));
    if (!view.delta && largest && Number.isFinite(row.owners)) {
      const bar = element("progress");
      bar.setAttribute("aria-hidden", "true");
      bar.max = largest;
      bar.value = row.owners;
      owners.append(bar);
    }
    tr.append(element("td", "", chartPlace(row.rank)), subjectCell(row), owners,
      element("td", "", numberLabel(row.players)));
    const fields = matched
      ? [numberLabel(row.without_largest), numberLabel(row.initial_dates_only), numberLabel(row.accounts),
        numberLabel(row.social?.tiktok), numberLabel(row.social?.instagram), numberLabel(row.social?.youtube)]
      : [row.trending, row.upcoming, row.earnings].map(chartPlace);
    for (const value of fields) tr.append(element("td", "", value));
    tr.append(element("td", "weekly-posts", weeklyCounts(row)));
    Array.from(tr.children).forEach((cell, i) => cell.setAttribute("data-column", columns[i]));
    body.append(tr);
  }
  table.append(head, body);
  return table;
}

function renderRanks(task) {
  const panel = $("subject-ranking");
  const receipt = ranked(task) ? task.receipt : null;
  const next = JSON.stringify([run.id, run.withdrawn, receipt]);
  if (rankSignature === next) return;
  rankSignature = next;
  panel.hidden = !receipt;
  panel.replaceChildren();
  if (!receipt) return;
  const heading = element("div", "panel-heading");
  const title = element("h2", "", "Subject rankings");
  title.id = "rank-title";
  heading.append(title);
  const search = element("input");
  search.type = "search";
  search.placeholder = "Find a subject";
  search.setAttribute("aria-label", "Filter the selected ranking by subject or category");
  const count = element("span", "secondary");
  count.setAttribute("role", "status");
  heading.append(count, search);
  panel.append(heading);
  if (run.withdrawn) panel.append(element("p", "rank-summary", "Archived data. The original recommendation was withdrawn. See the corrected report for the audit."));
  else if (receipt.summary) panel.append(element("p", "rank-summary", receipt.summary));

  const reorder = (field, value) => receipt.ranking
    .map(row => ({...row, rank: row[field], owners: row[value]}))
    .sort((a,b) => (a.rank ?? Infinity) - (b.rank ?? Infinity) || a.term.localeCompare(b.term));
  const views = [
    {label: "Rising charts", column: "Rising chart owners", rows: receipt.ranking, unit: "rising chart owner",
      explanation: "Each distinct owner counts once across Top Trending and Up and Coming. Chart columns show best positions. Players are concurrent. A single snapshot cannot establish growth."},
    {label: "Matched searches", column: "Listing owners", matched: true, rows: receipt.comparison || [], unit: "listing owner",
      explanation: "Distinct owners of relevant Roblox listings across quoted and unquoted searches, including inactive games. Players are concurrent, shown with and without the largest game. Account counts are validation only. Initial dates exclude dates recovered from additional queries. Known repeats count once."},
    {label: "All charts", column: "Chart owners", rows: reorder("all_rank", "all_owners"), unit: "owner",
      explanation: "Distinct owners across every chart in the scan. Player totals cover entire games, including games with incidental references."},
  ];
  const switches = element("div", "rank-switches");
  switches.setAttribute("role", "group");
  switches.setAttribute("aria-label", "Choose a ranking");
  const description = element("p", "secondary rank-description");
  const period = element("p", "secondary rank-period");
  period.append(element("strong", "", "Weekly TikTok posts · " + weeklyPeriod(receipt.weeks)),
    " · Matching videos in Virlo’s library. A dash means unavailable.");
  const scroller = element("div", "rank-scroll");
  scroller.tabIndex = 0;
  const empty = element("p", "placeholder");
  panel.append(switches, description, period, scroller, empty);

  let current, table;
  function filterRows() {
    const term = search.value.trim().toLowerCase();
    let visible = 0;
    const lines = table.tBodies[0].rows;
    current.rows.forEach((row, i) => {
      lines[i].hidden = ![row.term, row.kind].some(s => s?.toLowerCase().includes(term));
      if (!lines[i].hidden) visible++;
    });
    count.textContent = visible + " of " + current.rows.length;
    empty.hidden = visible > 0;
    empty.textContent = current.rows.length ? "No match in this ranking." : "No comparable data in this run.";
    scroller.hidden = !visible;
    scroller.scrollTop = 0;
  }
  function select(view) {
    current = view;
    for (const entry of views) entry.control.setAttribute("aria-pressed", String(entry === view));
    description.textContent = view.explanation + " Equal counts share a rank.";
    scroller.classList.toggle("matched", !!view.matched);
    table = rankTable(view.rows, view);
    scroller.replaceChildren(table);
    filterRows();
  }
  for (const view of views) {
    const b = view.control = button(null, "rank-switch", () => select(view));
    b.append(element("span", "", join([view.label, view.rows.length + (view.rows.length === 1 ? " subject" : " subjects")])));
    const first = view.rows[0];
    if (first && first.rank != null) {
      const leaders = view.rows.filter(row => row.rank === first.rank);
      const tie = leaders.length > 1;
      b.append(element("strong", "", leaders.map(row => row.term).join(" · ")),
        element("span", "", join([tie ? "Tied for first" : "First", numberLabel(first.owners) + " " + view.unit + (first.owners === 1 ? "" : "s") + (tie ? " each" : "")])));
    } else b.append(element("strong", "", "No data"));
    switches.append(b);
  }
  search.addEventListener("input", filterRows);
  select(views.find(view => view.rows.length) || views[0]);
}

function jumpTo(job) {
  setOpen(job.stageIndex, true);
  const row = $(job.key);
  row.focus({preventScroll: true});
  row.scrollIntoView({block: "center"});
}

function renderIssues() {
  const blocked = jobs.filter(j => issues(j.task));
  const banner = $("diagnostics");
  banner.hidden = !blocked.length;
  if (!blocked.length) return;
  issueIndex %= blocked.length;
  const summary = ["failed", "waiting", "partial", "skipped"].map(status => {
    const n = blocked.filter(j => j.task.status === status).length;
    return n && n + " " + status;
  });
  const jump = button(blocked.length === 1 ? "Review task" : "Next issue", "text-button", () => {
    jumpTo(blocked[issueIndex]);
    issueIndex = (issueIndex + 1) % blocked.length;
  });
  jump.id = "jump-issue";
  banner.replaceChildren(icon("alert"), element("strong", "", join(summary)), jump);
}

function renderTask(job) {
  const {task, key} = job;
  const result = verdict(task);
  const row = element("article", "task " + stateOf(task));
  row.id = key;
  row.tabIndex = -1;
  const body = element("div");
  const heading = element("div", "task-heading");
  heading.append(element("strong", "task-title", task.title || task.id),
    element("span", "task-state",
      result || statuses.get(stateOf(task))));
  body.append(heading);
  const description = task.id === "subject" && !["manual-culture-v11","manual-culture-v12"].includes(run.workflow)
    ? "Archived subject review. This run predates relative rankings." : task.description;
  if (description) body.append(element("p", "desc", description.replace(/the verified (subject|promise)/i, "the $1")));
  if (run?.withdrawn && ["apply", "fit", "proposal", "evaluation", "report"].includes(task.id)) {
    body.append(element("p", "note", "Archived step · Recommendation withdrawn. See the corrected report."));
  } else if (!result && task.note && task.note !== task.error) {
    body.append(element("p", "note", archivedNote(task.note)));
  }
  if (task.id === "trend.search" && run?.roblox_sources) {
    const box = element("div", "format-details");
    box.append(element("strong", "", "Original chart listings · check each reference in context"));
    for (const [phrase, games] of Object.entries(run.roblox_sources)) {
      const group = element("div", "info");
      group.append(element("strong", "", phrase));
      for (const [i, url] of games.entries()) {
        const link = sourceLink(url, (url.includes("/catalog/") ? "Emote " : "Game ") + (i + 1));
        if (link) group.append(link);
      }
      box.append(group);
    }
    body.append(box);
  }
  if (task.id === "format" && task.receipt) body.append(formatDetails(task.receipt));
  if (ranked(task)) body.append(button("View subject rankings", "text-button", showRanks));
  for (const [key, label] of [["error", "Error"], ["recovery", "Recovery"]]) {
    if (!task[key]) continue;
    const details = element("p", key);
    details.append(element("strong", "", label + "  "), String(task[key]));
    body.append(details);
  }
  const info = element("div", "info");
  if (task.id) info.append(element("code", "", task.id));
  if (task.worker) info.append(element("span", "", task.worker));
  const time = element("span");
  addTime(time, task);
  info.append(time);
  const link = sourceLink(task.source);
  if (link) {
    link.id = "source-" + key;
    info.append(link);
  }
  body.append(info);
  row.append(statusMark(task), body);
  return row;
}

function isOpen(stage) {
  if (stage.id === "games" && stage.tasks.length > 50) return expanded.get(stage.id) ?? false;
  return expanded.get(stage.id) ?? (stage.status === "running" || stage.status === "failed" ||
    stage.tasks?.some(t => t.status === "waiting" || t.status === "failed"));
}
function updateToggle() {
  $("toggle").textContent = stages.every(isOpen) ? "Collapse all" : "Expand all";
  $("toggle").hidden = !stages.length;
}
function setOpen(i, open) {
  expanded.set(stages[i].id, open);
  $("stage-" + i).setAttribute("aria-expanded", String(open));
  $("tasks-" + i).hidden = !open;
  updateToggle();
}

function renderWorkflow() {
  $("stage-count").textContent = stages.filter(s => s.status === "done").length + " of " + stages.length + " stages";
  const rows = stages.map((stage, i) => {
    const row = element("div", "stage");
    const head = button(null, "stage-button " + stateOf(stage), () => setOpen(i, !isOpen(stage)));
    head.id = "stage-" + i;
    head.setAttribute("aria-expanded", String(isOpen(stage)));
    head.setAttribute("aria-controls", "tasks-" + i);
    const title = element("span");
    title.append(element("strong", "stage-title", stage.title || stage.id));
    if (stage.description) title.append(element("span", "desc", stage.description));
    const meter = element("span", "stage-meter");
    const line = element("span", "line");
    const tasks = jobs.filter(j => j.stageIndex === i);
    line.append(element("strong", "", statuses.get(stateOf(stage))),
      element("span", "", tasks.filter(j => j.task.status === "done").length + "/" + tasks.length));
    const bar = element("progress");
    bar.max = 100;
    bar.value = percent(stage);
    bar.setAttribute("aria-label", (stage.title || stage.id) + " progress");
    const time = element("span", "stage-timing");
    addTime(time, stage);
    meter.append(line, bar, time);
    head.append(statusMark(stage, i + 1), title, meter, icon("down"));
    const body = element("div", "tasks");
    body.id = "tasks-" + i;
    body.hidden = !isOpen(stage);
    body.append(...tasks.map(renderTask));
    if (!tasks.length) body.append(element("p", "placeholder", "No subtasks recorded."));
    row.append(head, body);
    return row;
  });
  $("stages").replaceChildren(...rows);
  if (!rows.length) $("stages").append(element("p", "placeholder", "Waiting for the workflow."));
  updateToggle();
}

function renderWorkers() {
  const running = jobs.filter(j => j.task.status === "running");
  const workers = new Set(running.map(j => j.task.worker).filter(Boolean));
  $("worker-count").textContent = workers.size;
  $("workers").replaceChildren(...running.map(job => {
    const b = button(null, "worker", () => jumpTo(job));
    b.id = "worker-" + job.key;
    const label = element("span");
    label.append(element("strong", "", job.task.worker || "Worker unassigned"),
      element("span", "secondary", job.task.title || job.task.id));
    b.append(icon("agent"), label);
    return b;
  }));
  if (!running.length) {
    const next = jobs.find(j => j.task.status === "pending");
    const prompt = run.status === "waiting" && next && !jobs.some(j => j.task.status === "waiting")
      ? "Waiting for the next assignment. Up next is " + next.task.title + "."
      : "No tasks running.";
    $("workers").append(element("p", "placeholder", prompt));
  }
}

function archivedNote(text) {
  return /^(?:un)?verified$|^No verified viral subject/i.test(text) ? "Archived review" : text;
}

function renderActivity() {
  const list = issuesOnly ? events.filter(issues) : events;
  $("event-count").textContent = list.length;
  $("event-filter").setAttribute("aria-pressed", String(issuesOnly));
  $("events").replaceChildren(...list.slice(0, eventLimit).map(event => {
    const item = element("div", "event " + stateOf(event));
    const meta = element("div", "event-meta");
    const when = element("span", "", clock(event.time));
    when.title = stamp(event.time);
    meta.append(when);
    if (event.status) meta.append(element("strong", "", statuses.get(event.status) || event.status));
    if (event.worker) meta.append(element("span", "", event.worker));
    item.append(meta);
    const job = event.task && jobs.find(j => j.task.id === event.task);
    const oldSubject = event.task === "subject" && !["manual-culture-v11","manual-culture-v12"].includes(run.workflow);
    if (event.message && event.message !== job?.task.title && !oldSubject) {
      item.append(element("p", "", archivedNote(event.message)));
    }
    if (job) {
      const jump = button(job.task.title || event.task, "", () => jumpTo(job));
      jump.id = "event-" + (events.length - events.indexOf(event));
      jump.title = "Show task " + job.task.id;
      item.append(jump);
    } else if (event.task) item.append(element("span", "secondary", event.task));
    return item;
  }));
  if (!list.length) $("events").append(element("p", "placeholder", issuesOnly ? "No issues recorded." : "No activity recorded yet."));
  $("more").hidden = eventLimit >= list.length;
}

function render(data) {
  const options = data.runs || [];
  const nextHistory = JSON.stringify([selected, options]);
  if (historySignature !== nextHistory) {
    const list = [new Option("Latest run", "")];
    for (const record of options) {
      list.push(new Option(join([record.label || record.id, stamp(record.started), statuses.get(record.status)]), record.id));
    }
    if (selected && !options.some(r => r.id === selected)) list.push(new Option(selected, selected));
    $("runs").replaceChildren(...list);
    $("runs").value = selected;
    historySignature = nextHistory;
  }
  // Ticking estimates should never replace the DOM while a reader is selecting a note.
  const nextSignature = JSON.stringify(data.run, (key, value) => key === "eta" ? undefined : value);
  if (signature === nextSignature && run) {
    run.eta = data.run.eta;
    stages.forEach((stage, i) => {
      const next = data.run.stages[i];
      stage.eta = next.eta;
      stage.tasks?.forEach((task, j) => { task.eta = next.tasks[j].eta; });
    });
    tick();
    return;
  }
  const focused = document.activeElement?.id;
  if (run?.id !== data.run?.id) {
    expanded.clear();
    issuesOnly = false;
    eventLimit = 10;
    issueIndex = 0;
  }
  run = data.run;
  $("empty").hidden = Boolean(run);
  $("dashboard").hidden = !run;
  $("stale").hidden = true;
  if (!run) {
    $("empty-title").textContent = selected ? "Run unavailable" : "Waiting for the first run";
    $("empty-hint").textContent = selected ? "Choose another run from the menu." :
      "Ask Codex to do market research in this repository. Refresh to see the latest run.";
    document.title = "Roblox Research Desk";
  } else {
    stages = run.stages || [];
    events = [...(run.events || [])].reverse();
    jobs = stages.flatMap((stage, stageIndex) => (stage.tasks || []).map((task, i) => ({
      task, stageIndex, key: "task-" + stageIndex + "-" + i
    })));
    timings = [];
    renderOverview();
    renderEvidence();
    renderIssues();
    renderWorkflow();
    renderWorkers();
    renderActivity();
    tick();
    if (focused && document.activeElement === document.body) $(focused)?.focus({preventScroll: true});
  }
  signature = nextSignature;
}

async function refresh(manual = false) {
  clearTimeout(timer);
  activeRequest?.abort();
  const controller = activeRequest = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 9000);
  $("refresh-now").classList.toggle("busy", manual);
  try {
    const response = await fetch("/api/state" + (selected ? "?run=" + encodeURIComponent(selected) : ""), {
      signal: controller.signal, cache: "no-store"
    });
    let data;
    if (selected && [400, 404].includes(response.status)) {
      // A bookmarked run may have been removed. Keep the history picker usable.
      const latest = await fetch("/api/state", {signal: controller.signal, cache: "no-store"});
      if (!latest.ok) throw new Error("HTTP " + latest.status);
      data = {runs: (await latest.json()).runs, run: null};
    } else {
      if (!response.ok) throw new Error("HTTP " + response.status);
      data = await response.json();
    }
    if (activeRequest !== controller) return;
    render(data);
    lastPolled = clock(Date.now());
    $("failure").hidden = true;
    if ($("connection").className !== "online") {
      $("connection").className = "online";
      $("connection").textContent = "Connected";
    }
    $("connection").title = "Refreshed " + lastPolled + (run && !run.finished ? " · Checks every 2 seconds" : " · Manual refresh");
  } catch (error) {
    if (activeRequest !== controller) return;
    $("connection").textContent = "Offline";
    $("connection").className = "offline";
    $("failure").hidden = false;
    $("failure").textContent = join([
      "Refresh failed (" + (controller.signal.aborted ? "timeout" : error.message) + ")",
      run && lastPolled && "Showing data from " + lastPolled, "Use Refresh to reconnect"
    ]);
    if (!run) $("empty-title").textContent = "Waiting for the local server";
  } finally {
    clearTimeout(timeout);
    if (activeRequest === controller) {
      activeRequest = null;
      $("refresh-now").classList.remove("busy");
      if (run && !run.finished) timer = setTimeout(refresh, 2000);
    }
  }
}

$("toggle").addEventListener("click", () => {
  const open = !stages.every(isOpen);
  stages.forEach((_, i) => setOpen(i, open));
});
$("event-filter").addEventListener("click", () => {
  issuesOnly = !issuesOnly;
  eventLimit = 10;
  renderActivity();
});
$("more").addEventListener("click", () => {
  eventLimit += 20;
  renderActivity();
});
$("refresh-now").addEventListener("click", () => refresh(true));
$("runs").addEventListener("change", e => {
  selected = e.target.value;
  const url = new URL(location.href);
  if (selected) url.searchParams.set("run", selected);
  else url.searchParams.delete("run");
  history.replaceState(null, "", url);
  signature = "";
  run = null;
  $("dashboard").hidden = $("stale").hidden = true;
  $("empty").hidden = false;
  $("empty-title").textContent = "Loading research run…";
  $("empty-hint").textContent = "This view updates automatically.";
  refresh(true);
});
refresh();
