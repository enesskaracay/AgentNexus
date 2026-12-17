const element = (id) => document.getElementById(id);
const session = document.querySelector('meta[name="agentnexus-session"]').content;
const statusNames = {
  pending: "Pending", in_progress: "In progress", reviewing: "Reviewing", starting: "Starting",
  paused: "Paused", handoff_required: "Handoff required", waiting_for_approval: "Awaiting approval",
  completed: "Completed", failed: "Failed", succeeded: "Succeeded",
};
const narrow = window.matchMedia("(max-width: 700px)");
const state = {
  workflows: [], runs: [], job: null, selected: null, record: null, workspace: "", maxTokens: null,
  review: null, reviewMessage: "", showHistory: !narrow.matches, tab: "changes",
  showEvidence: window.matchMedia("(min-width: 901px)").matches, action: false,
  composing: false, ready: false, revision: 0, refreshRevision: 0, reviewRevision: 0,
};
let historyKey;
let activityKey;
let displayedReview;
let reviewQueue = Promise.resolve();
let reviewAfterAction = false;
const tabs = ["changes", "tests", "handoff"];

function node(tag, className, text) {
  const item = document.createElement(tag);
  if (className) item.className = className;
  if (text !== undefined) item.textContent = text;
  return item;
}

function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  const use = document.createElementNS(svg.namespaceURI, "use");
  svg.setAttribute("class", "icon");
  svg.setAttribute("aria-hidden", "true");
  use.setAttribute("href", "#i-" + name);
  svg.append(use);
  return svg;
}

function stamp(value) {
  if (!value) return "";
  return new Date(value).toLocaleTimeString([], {hour: "2-digit", minute: "2-digit"});
}

function readable(id) {
  const words = id.replace(/[-_]/g, " ");
  return words.charAt(0).toUpperCase() + words.slice(1);
}

function statusIcon(status) {
  if (status === "completed") return "check";
  if (status === "failed") return "error";
  if (status === "paused") return "pause";
  if (status === "handoff_required") return "transfer";
  return "clock";
}

function output(text) {
  if (text.length <= 260 && text.split("\n").length <= 4) return document.createTextNode(text);
  const details = node("details");
  details.append(node("summary", "", "Read full output"), node("pre", "", text));
  return details;
}

function linkButton(label, tab, name) {
  const button = node("button", "text-button");
  button.type = "button";
  button.append(icon(name), label);
  button.addEventListener("click", () => openEvidence(tab, true));
  return button;
}
async function api(path, body) {
  const headers = {"X-AgentNexus-Session": session};
  const options = {headers};
  if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    options.method = "POST";
    options.body = JSON.stringify(body);
  }
  const response = await fetch(`/api/${path}`, options);
  const data = await response.json();
  if (!response.ok) {
    const error = new Error(data.error || "The request failed.");
    error.status = response.status;
    throw error;
  }
  return data;
}

function runPath(suffix = "") {
  return `runs/${encodeURIComponent(state.selected)}${suffix}`;
}

function notice(message = "", isError = false) {
  const panel = element("notice");
  panel.hidden = !message;
  panel.textContent = message;
  panel.dataset.error = String(isError);
}

function selectRun(id) {
  state.revision += 1;
  state.selected = id;
  state.unpublished = false;
  state.composing = !id;
  state.record = null;
  element("stream").scrollTop = 0;
  element("resume-provider").value = "";
  element("handoff-prompt").value = "";
  clearReview();
  element("handoff-result").hidden = true;
  notice();
  render();
  if (id) refresh().catch((error) => notice(error.message, true));
}

function clearReview() {
  state.reviewRevision += 1;
  state.review = null;
  state.reviewMessage = "";
}

function renderHistory() {
  const key = JSON.stringify([state.runs, state.selected]);
  if (historyKey === key) return;
  historyKey = key;
  const rows = state.runs.map(run => {
    const li = node("li");
    const button = node("button");
    button.type = "button";
    button.title = run.goal;
    button.setAttribute("aria-current", String(run.run_id === state.selected));
    const info = node("span", "history-info");
    info.append(node("span", "history-title", run.goal), node("span", "history-status", statusNames[run.status] || run.status));
    button.append(icon(statusIcon(run.status)), info);
    button.addEventListener("click", () => {
      if (narrow.matches) state.showHistory = false;
      selectRun(run.run_id);
    });
    li.append(button);
    return li;
  });
  element("history").replaceChildren(...(rows.length ? rows : [node("li", "muted", "No tasks yet.")]));
}

function renderActivity(record) {
  // Keep expanded output and keyboard focus across polling ticks.
  const key = JSON.stringify([record.checkpoint_id, record.test_run, record.handoff, record.provider_attempts]);
  if (activityKey === key) return;
  activityKey = key;
  element("run-goal").textContent = record.task.goal;
  element("started").textContent = stamp(record.run.started_at);
  element("started").dateTime = record.run.started_at;
  const attempts = record.provider_attempts || [];
  const lastAttempt = attempts.at(-1);
  element("provider-name").textContent = [record.run.provider_id, lastAttempt?.model].filter(Boolean).join(" · ");
  const events = [];
  attempts.forEach((attempt, i) => {
    const previous = attempts[i - 1];
    if (previous && previous.provider_id !== attempt.provider_id) {
      const event = node("div", "transfer");
      event.append(icon("transfer"), node("strong", "", "Context Handoff"),
        previous.provider_id + " → " + attempt.provider_id, node("time", "", stamp(attempt.started_at)));
      events.push(event);
    }
  });
  if (attempts.length > 1 || attempts.some(a => a.status === "failed")) {
    const details = node("details");
    details.append(node("summary", "", "Provider attempts (" + attempts.length + ")"));
    for (const a of attempts) details.append(node("p", "step-summary",
      [stamp(a.started_at), a.provider_id, a.model, statusNames[a.status], a.error_code].filter(Boolean).join(" · ")));
    events.push(details);
  }
  element("attempts").replaceChildren(...events);
  element("model-result").hidden = !record.run.result;
  element("model-summary").replaceChildren(output(record.run.result?.summary || ""));
  const steps = record.run.workflow?.tasks || [
    ...record.task.completed_steps.map(id => ({id, status: "completed"})),
    ...record.task.remaining_steps.map(id => ({id, status: "pending"})),
  ];
  const rows = steps.map(step => {
    const row = node("li");
    row.dataset.status = step.status;
    const body = node("div", "step-body");
    const title = node("div", "step-title");
    title.append(node("strong", "", readable(step.id)));
    if (step.actor) title.append(node("span", "role", step.actor === "qa" ? "QA" : readable(step.actor)));
    title.append(node(step.status === "completed" ? "span" : "small",
      step.status === "completed" ? "sr" : "muted", statusNames[step.status] || step.status));
    body.append(title);
    if (step.summary) {
      const summary = node("div", "step-summary");
      summary.append(output(step.summary));
      body.append(summary);
    }
    row.append(icon(statusIcon(step.status)), body);
    return row;
  });
  element("steps").replaceChildren(...rows);
  const footer = element("checkpoint-line");
  footer.replaceChildren(linkButton("Checkpoint " + record.checkpoint_id.slice(0, 10), "changes", "hash"));
  const test = record.test_run;
  if (test) {
    const lastLine = test.stdout.trim().split("\n").pop();
    const label = !test.finished_at ? "Tests running" : test.private_output || !lastLine || lastLine.length > 70
      ? "Test result · " + (test.exit_code ?? "no exit code") : lastLine;
    footer.append(linkButton(label, "tests", "test"));
  }
  if (record.handoff) {
    const id = record.handoff.checkpoint_id.slice(0, 10);
    element("handoff-line").replaceChildren(linkButton("Handoff · " + record.handoff.provider_id + " · " + id, "handoff", "transfer"));
  } else element("handoff-line").replaceChildren();
  const approved = record.task.status === "completed" && record.run.approved_at;
  element("resolution").hidden = !approved && record.task.status !== "waiting_for_approval";
  element("resolution-title").textContent = approved ? "Approval recorded" : "Ready for review";
  element("approval-time").textContent = approved ? new Date(record.run.approved_at).toLocaleString() : "";
  element("resolution-content").replaceChildren(approved
    ? document.createTextNode("This workspace checkpoint was approved.")
    : linkButton("Review & approve", "changes", "panel"));
}

function render() {
  const record = state.record;
  const job = state.job?.run_id === state.selected ? state.job : null;
  const busy = Boolean(state.job?.running);
  const status = record?.task.status || (job?.error ? "failed" : "starting");
  element("sidebar").hidden = !state.showHistory;
  element("open-history").hidden = state.showHistory;
  element("project").textContent = record?.task.goal || state.workspace || "Workspace";
  element("project").title = element("project").textContent;
  element("new-task").disabled = !state.ready;
  element("empty").hidden = Boolean(state.selected);
  element("run").hidden = !record && !job?.error;
  element("start").disabled = !state.ready || !state.workflows.length || !element("test-setup").hidden || !element("provider").value || busy || state.action;
  element("no-workflow").hidden = !state.ready || Boolean(state.workflows.length);
  element("toggle-evidence").disabled = !record;
  const visible = Boolean(record && state.showEvidence);
  element("toggle-evidence").setAttribute("aria-expanded", String(visible));
  element("evidence").hidden = !visible;
  for (const tab of tabs) {
    const active = tab === state.tab;
    element("tab-" + tab).setAttribute("aria-selected", String(active));
    element("tab-" + tab).tabIndex = active ? 0 : -1;
    element("pane-" + tab).hidden = !active;
  }
  renderHistory();
  element("run-status").hidden = !state.selected;
  element("run-status").textContent = record?.pause_requested ? "Pause requested" : statusNames[status] || status;
  element("run-status").dataset.status = status;
  const attempts = record?.provider_attempts || [];
  const knownUsage = a => a.usage && [a.usage.total_tokens,a.usage.input_tokens,a.usage.output_tokens].some(n => n != null);
  const count = record?.run.tokens_used || 0;
  const hasUsage = attempts.some(knownUsage) || count > 0;
  const partial = attempts.some(({usage}) => usage?.total_tokens == null &&
    (usage?.input_tokens == null || usage?.output_tokens == null));
  const limit = state.maxTokens?.toLocaleString();
  element("budget").hidden = !record || !limit;
  element("budget").replaceChildren(icon("budget"), hasUsage
    ? (partial ? "≥ " : "") + count.toLocaleString() + " / " + limit + " tokens"
    : limit + " token limit");
  element("budget").title = hasUsage ? "Reported tokens used / workspace token budget at page load"
    : "Workspace token budget at page load. No usage reported.";
  element("pause").hidden = !record || !["in_progress", "reviewing", "handoff_required"].includes(status);
  element("pause").disabled = state.action || record?.pause_requested || (busy && !job);
  element("continue-controls").hidden = !record || !["paused", "handoff_required", "failed", "in_progress", "reviewing"].includes(status) || busy;
  element("resume").disabled = state.action;
  const reused = Boolean(record?.run.result);
  element("resume-provider").hidden = element("resume-provider").disabled = reused;
  element("reuse-note").hidden = !reused || element("continue-controls").hidden;
  const error = job?.error || record?.run.error;
  element("run-error").hidden = !error;
  element("run-error").textContent = error || "";
  if (record) renderActivity(record);
  else if (job?.error) {
    element("run").hidden = true;
    notice(error, true);
  }
  if (record) renderEvidence(status, busy);
}

function renderEvidence(status, busy) {
  const review = state.review;
  const canReview = ["waiting_for_approval", "completed"].includes(status);
  element("refresh-evidence").disabled = busy || !state.record;
  element("git-status").textContent = busy ? "Git evidence will be available when execution stops."
    : state.reviewMessage || (!review ? "Refresh to inspect the current workspace." : "");
  element("git-meta").hidden = !review;
  element("git-head").textContent = review?.head || "";
  element("evidence-checkpoint").textContent = review?.checkpoint_id || "";
  element("approval-evidence").textContent = review?.approval_current ? "Current at inspection"
    : canReview ? "Needs revalidation" : "Pending verification";
  element("diff-card").hidden = !review;
  element("git-diff").textContent = review?.diff_summary || "No tracked diff against HEAD.";
  element("files-card").hidden = !review;
  const paths = review?.dirty_paths || [];
  element("file-count").textContent = paths.length;
  if (displayedReview !== review) {
    displayedReview = review;
    const assigned = new Set(state.record.run.workflow?.tasks.flatMap(step => step.writable_paths) || []);
    const primary = paths.filter(path => assigned.has(path));
    const other = paths.filter(path => !assigned.has(path));
    const untracked = new Set(review?.untracked || []);
    const fileRows = files => files.map(path => {
      const row = node("li");
      row.append(icon("file"), path, untracked.has(path) ? node("small", "muted", "Untracked") : "");
      return row;
    });
    element("dirty-paths").replaceChildren(node("li", "muted", "Task changes (" + primary.length + ")"), ...fileRows(primary));
    if (other.length) {
      const row = node("li", "other-files");
      const details = node("details");
      const files = node("ul");
      files.append(...fileRows(other));
      details.append(node("summary", "", "Other workspace changes (" + other.length + ")"), files);
      row.append(details);
      element("dirty-paths").append(row);
    }
  }
  const test = state.record.test_run;
  const result = !test ? "No test run saved." : test.timed_out ? "Timed out." :
    test.exit_code != null ? "Exit code " + test.exit_code : test.finished_at ? "No exit code recorded." : "Tests running…";
  element("test-status").textContent = [result, test?.private_output ? "Output was not saved." : "", test?.error].filter(Boolean).join(" · ");
  const duration = test?.finished_at ? ((Date.parse(test.finished_at) - Date.parse(test.started_at)) / 1000).toFixed(2) + " s" : "";
  const outcome = test?.finished_at ? (test.exit_code === 0 && !test.error && !test.timed_out ? "Passed" : "Failed") : "";
  element("test-outcome").textContent = [outcome, duration,
    test && review ? (review.test_current ? "Current evidence" : "No current passing evidence") : ""].filter(Boolean).join(" · ");
  element("test-details").hidden = !test;
  element("test-command").textContent = test ? JSON.stringify(test.command) : "";
  for (const stream of ["stdout", "stderr"]) {
    const section = element("test-" + stream + "-wrap");
    section.hidden = !test?.[stream];
    if (test && section.dataset.attempt !== test.id) {
      section.dataset.attempt = test.id;
      section.open = (test[stream] || "").length < 1400;
    }
    element("test-" + stream).textContent = test?.[stream] || "";
  }
  const handoff = state.record.handoff;
  const stale = handoff && (handoff.checkpoint_id !== state.record.checkpoint_id ||
    (review && handoff.fingerprint !== review.fingerprint));
  element("stale-handoff").hidden = !stale && !state.unpublished;
  element("handoff-result").hidden = !review || Boolean(stale) || !element("handoff-prompt").value;
  const task = state.record.task;
  element("handoff-steps").textContent = "Checkpoint " + state.record.checkpoint_id.slice(0, 10) +
    " · Provider " + state.record.run.provider_id + " · Completed: " + (task.completed_steps.join(", ") || "none") +
    " · Remaining: " + (task.remaining_steps.join(", ") || "none");
  element("saved-handoff").textContent = handoff ? [
    handoff.provider_id, stamp(handoff.created_at), "checkpoint " + handoff.checkpoint_id.slice(0, 10),
  ].join(" · ") : "No handoff package saved for this task.";
  element("handoff-next").hidden = !handoff;
  element("handoff-next").textContent = handoff?.next_step || "";
  element("handoff").disabled = busy || state.action;
  element("approve").hidden = busy || status !== "waiting_for_approval" || !review?.approval_current;
  element("revalidate").hidden = busy || !canReview || !review || review.approval_current;
  element("approve").disabled = element("revalidate").disabled = state.action;
  element("evidence-actions").hidden = element("approve").hidden && element("revalidate").hidden;
}

function openEvidence(tab, focus = false) {
  state.showEvidence = true;
  state.tab = tab;
  render();
  if (focus) element("tab-" + tab).focus();
  void inspectEvidence();
  if (tab === "handoff") void inspectHandoff();
}

let handoffTicket = 0;
function showPrompt(result) {
  const path = element("handoff-path");
  const absolute = result.path || "";
  const root = element("workspace").title;
  path.textContent = absolute.startsWith(root + "\\") || absolute.startsWith(root + "/")
    ? absolute.slice(root.length + 1) : absolute;
  state.unpublished = !result.prompt && Boolean(state.record?.handoff);
  path.title = absolute;
  element("handoff-prompt").value = result.prompt || "";
  element("handoff-result").hidden = !result.prompt;
  render();
}

async function inspectHandoff() {
  const ticket = ++handoffTicket;
  const record = state.record;
  element("handoff-result").hidden = true;
  element("handoff-prompt").value = "";
  if (!record?.handoff) return;
  try {
    const result = await api(runPath("/handoff"));
    if (ticket !== handoffTicket || state.selected !== record.run.id ||
        state.record?.checkpoint_id !== record.checkpoint_id) return;
    showPrompt(result);
  } catch (error) {
    if (state.selected === record.run.id) notice(error.message, true);
  }
}

async function refresh() {
  const refreshRevision = ++state.refreshRevision;
  const revision = state.revision;
  const id = state.selected;
  const {runs, job} = await api("runs");
  if (revision !== state.revision || refreshRevision !== state.refreshRevision) return;
  const wasBusy = state.job?.running;
  state.runs = runs;
  state.job = job;
  if (!id && !state.composing) {
    selectRun(job?.running ? job.run_id : runs[0]?.run_id || null);
    return;
  }
  if (id) {
    let record;
    try {
      record = await api(`runs/${encodeURIComponent(id)}`);
    } catch (error) {
      if (error.status !== 404 || job?.run_id !== id) throw error;
    }
    if (revision !== state.revision || refreshRevision !== state.refreshRevision) return;
    const changed = state.record?.checkpoint_id !== record?.checkpoint_id;
    const packageChanged = state.record?.handoff?.id !== record?.handoff?.id;
    if (changed || job?.running) clearReview();
    state.record = record || null;
    if (changed || packageChanged) {
      element("handoff-prompt").value = "";
      element("handoff-result").hidden = true;
      if (state.showEvidence && state.tab === "handoff") void inspectHandoff();
    }
    if (state.showEvidence && record && !job?.running && (changed || wasBusy)) {
      void inspectEvidence();
    }
  }
  render();
}

function inspectEvidence() {
  if (!state.record || state.job?.running) return;
  if (state.action) {
    reviewAfterAction = true;
    return;
  }
  const ticket = ++state.reviewRevision;
  const path = runPath("/review");
  state.review = null;
  state.reviewMessage = "Checking workspace…";
  render();
  // Git inspection and mutations take the same workspace lease. Queue local
  // inspections so tab changes cannot race each other or the user's next action.
  reviewQueue = reviewQueue.then(async () => {
    if (ticket !== state.reviewRevision) return;
    try {
      const review = await api(path);
      if (ticket !== state.reviewRevision) return;
      state.review = review;
      state.reviewMessage = "";
    } catch (error) {
      if (ticket !== state.reviewRevision) return;
      state.reviewMessage = error.message;
    }
    render();
  });
}

async function act(operation) {
  if (state.action) return;
  state.action = true;
  const revision = state.revision;
  notice();
  render();
  try {
    await reviewQueue;
    if (revision !== state.revision) return;
    await operation();
  } catch (error) {
    notice(error.message, true);
  } finally {
    state.action = false;
    render();
    if (reviewAfterAction) {
      reviewAfterAction = false;
      if (state.showEvidence) inspectEvidence();
    }
  }
}

async function resume(provider) {
  const result = await api(runPath("/resume"), {provider});
  state.revision += 1;
  state.job = result;
  clearReview();
  render();
}

function wireControls() {
  const history = (show) => {
    state.showHistory = show;
    render();
    element(show ? "close-history" : "open-history").focus();
  };
  element("close-history").onclick = () => history(false);
  element("open-history").onclick = () => history(true);
  narrow.addEventListener("change", () => { state.showHistory = !narrow.matches; render(); });
  element("new-task").onclick = () => {
    if (narrow.matches) state.showHistory = false;
    selectRun(null);
    element("goal").focus();
  };
  const closeEvidence = () => {
    state.showEvidence = false;
    render();
    element("toggle-evidence").focus();
  };
  element("toggle-evidence").onclick = () => state.showEvidence ? closeEvidence() : openEvidence(state.tab, true);
  element("close-evidence").onclick = closeEvidence;
  document.addEventListener("keydown", e => {
    if (e.key !== "Escape") return;
    if (narrow.matches && state.showHistory) history(false);
    else if (!element("evidence").hidden) closeEvidence();
  });
  tabs.forEach((tab, index) => {
    const button = element("tab-" + tab);
    button.onclick = () => openEvidence(tab);
    button.onkeydown = event => {
      const offsets = {ArrowRight: 1, ArrowLeft: -1, Home: -index, End: tabs.length - 1 - index};
      if (!(event.key in offsets)) return;
      event.preventDefault();
      openEvidence(tabs[(index + tabs.length + offsets[event.key]) % tabs.length], true);
    };
  });
  element("refresh-evidence").addEventListener("click", inspectEvidence);
  element("task-form").addEventListener("submit", (event) => {
    event.preventDefault();
    void act(async () => {
      const job = await api("runs", {
        goal: element("goal").value,
        workflow: element("workflow").value,
        provider: element("provider").value,
      });
      element("goal").value = "";
      state.job = job;
      selectRun(job.run_id);
    });
  });
  element("workflow").addEventListener("change", () => {
    const goal = element("goal");
    const previous = goal.dataset.suggestion || "";
    const recipe = state.workflows.find(({id}) => id === element("workflow").value);
    if (!recipe) return;
    const next = recipe.goals[0] || recipe.id;
    element("workflow-summary").textContent = next + " · Fixed workflow";
    element("workflow-plan").textContent = "Steps: " + recipe.steps.join(" → ") + ". Roles: " + recipe.roles.join(", ") +
      ". Writable files: " + (recipe.paths.join(", ") || "none") + ". Test step: " + (recipe.tests ? "yes" : "no") + ".";
    element("test-setup").hidden = !recipe.tests || state.testConfigured;
    render();
    if (!goal.value || goal.value === previous) goal.value = next;
    goal.dataset.suggestion = next;
  });
  element("pause").addEventListener("click", () => void act(async () => {
    const result = await api(runPath("/pause"), {});
    if (result.pause_requested) notice("Pause requested. Execution will stop at a checkpoint.");
    await refresh();
  }));
  element("resume").addEventListener("click", () => void act(() => resume(element("resume-provider").disabled ? null : element("resume-provider").value || null)));
  element("revalidate").addEventListener("click", () => void act(() => resume(null)));
  element("approve").addEventListener("click", () => void act(async () => {
    try {
      await api(runPath("/approve"), {checkpoint_id: state.review.checkpoint_id});
      await refresh();
    } catch (error) {
      void inspectEvidence();
      throw error;
    }
  }));
  element("handoff").addEventListener("click", () => void act(async () => {
    const selected = state.selected;
    const result = await api(runPath("/handoff"), {});
    if (selected !== state.selected) return;
    showPrompt(result);
    await refresh();
  }));
  element("copy-handoff").addEventListener("click", async () => {
    const prompt = element("handoff-prompt");
    try {
      await navigator.clipboard.writeText(prompt.value);
      notice("Continuation prompt copied.");
    } catch {
      prompt.focus();
      prompt.select();
    }
  });
}

async function poll() {
  try {
    if (!document.hidden) await refresh();
  } catch (error) {
    if (!element("notice").textContent) notice(error.message, true);
  } finally {
    setTimeout(poll, state.job?.running ? 850 : 2400);
  }
}

async function setup() {
  try {
    const config = await api("workspace");
    state.workflows = config.workflows;
    state.testConfigured = config.test_configured;
    state.workspace = config.workspace.name;
    state.maxTokens = config.max_tokens;
    const workspace = element("workspace");
    workspace.textContent = config.workspace.name;
    workspace.title = config.workspace.path;
    for (const workflow of config.workflows) element("workflow").add(new Option(workflow.id, workflow.id));
    for (const profile of config.providers) {
      const label = profile.id === "fake" ? "Fake · Offline demo" :
        [profile.id, profile.model || profile.kind, profile.probe ? "Last probe: " + readable(profile.probe.status) + " (" + new Date(profile.probe.checked_at).toLocaleDateString() + ")" : "Not probed"].join(" · ");
      element("provider").add(new Option(label, profile.id));
      element("resume-provider").add(new Option(label, profile.id));
    }
    element("workflow").dispatchEvent(new Event("change"));
    state.ready = true;
    await poll();
  } catch (error) {
    element("workspace").textContent = "Workspace unavailable";
    notice(error.message, true);
  }
}

wireControls();
void setup();
