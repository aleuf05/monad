const $ = id => document.getElementById(id);
const archiveKey = "sketchwright-batches-v1";
const activeKey = "sketchwright-job-v1";
const stages = ["Geometry development", "Dimensional specification", "Constraint reconstruction",
  "Verification", "Technical drawing generation", "Publication"];
let past = JSON.parse(localStorage.getItem(archiveKey) || "[]");
let batch, selected, job, timer, pending = false;
let lastEvent = 0;
let pollVersion = 0;

const api = async (path, body) => {
  const response = await fetch("api/" + path, body ? {
    method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)
  } : {});
  if (response.status === 502 || response.status === 503 && !response.headers.get("content-type")?.includes("json")) {
    throw new Error("The Foundry service is temporarily unavailable. The library remains open.");
  }
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "The Foundry could not complete that request.");
  return data;
};

function feedback(message = "") {
  $("feedback").hidden = !message;
  $("feedback").textContent = message;
}

function busy() {
  return pending || job && ["queued", "running"].includes(job.status);
}

function syncControls() {
  $("generate-button").disabled = !!busy();
  $("generate-button").textContent = batch ? "Regenerate Candidates" : "Generate Candidates";
}

function saveBatch(entry) {
  if (!past.some(item => item.id === entry.id)) {
    past.unshift({id: entry.id, date: entry.created, difficulty: entry.difficulty, brief: entry.brief});
    localStorage.setItem(archiveKey, JSON.stringify(past));
  }
  $("archive-wrap").hidden = past.length === 0;
  $("archive").replaceChildren(...past.map(item => {
    const option = document.createElement("option");
    option.value = item.id;
    const date = new Date(item.date * 1000).toLocaleString([], {dateStyle: "short", timeStyle: "short"});
    option.textContent = `${date} · ${item.brief || item.difficulty}`;
    return option;
  }));
  $("archive").value = entry.id;
}

function image(candidate) {
  const element = document.createElement("img");
  element.alt = candidate.title + " profile";
  element.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(candidate.preview);
  return element;
}

function button(label, handle, css = "secondary") {
  const element = document.createElement("button");
  element.type = "button";
  element.className = css;
  element.textContent = label;
  element.addEventListener("click", handle);
  return element;
}

function exerciseLink(exercise) {
  const link = document.createElement("a");
  link.className = "button";
  link.href = "exercise.html?id=" + encodeURIComponent(exercise);
  link.textContent = "Open " + exercise;
  return link;
}

function gallery() {
  if (!batch) return;
  $("empty-state").hidden = true;
  $("batch-caption").hidden = false;
  $("batch-caption").textContent = batch.difficulty + (batch.brief ? " · " + batch.brief : "");
  $("gallery").replaceChildren(...batch.candidates.map((candidate, index) => {
    const control = button("", () => inspect(index + 1), "candidate");
    control.setAttribute("aria-label", `${index + 1}. ${candidate.title}`);
    control.setAttribute("aria-pressed", String(index + 1 === selected));
    const bar = document.createElement("span");
    bar.className = "candidate-label";
    const number = document.createElement("span");
    number.className = "candidate-number";
    number.textContent = String(index + 1).padStart(2, "0");
    const name = document.createElement("span");
    name.className = "candidate-name";
    name.textContent = candidate.title;
    bar.append(number, name);
    const published = batch.developments?.find(entry => entry.candidate === index + 1);
    if (published) {
      const marker = document.createElement("span");
      marker.className = "published";
      marker.textContent = published.exercise;
      bar.append(marker);
    }
    control.append(image(candidate), bar);
    return control;
  }));
  syncControls();
}

function inspect(number) {
  selected = number;
  const candidate = batch.candidates[number - 1];
  $("gallery").querySelectorAll(".candidate").forEach((card, index) => {
    card.setAttribute("aria-pressed", String(index + 1 === number));
  });
  $("candidate-title").textContent = `${number}. ${candidate.title}`;
  $("candidate-preview").replaceChildren(image(candidate));
  $("candidate-intent").textContent = candidate.intent;
  $("candidate-features").textContent = candidate.features;
  const completed = batch.developments?.find(entry => entry.candidate === number);
  const action = completed ? exerciseLink(completed.exercise) : button("Develop Exercise", () => {
    $("candidate-dialog").close();
    submit("develop", {batch: batch.id, candidate: number});
  }, "");
  if (!completed) action.disabled = !!busy();
  $("candidate-actions").replaceChildren(action);
  $("candidate-dialog").showModal();
}

function activity() {
  if (!job) return;
  $("activity").hidden = false;
  const candidate = job.kind === "develop" && job.batch === batch?.id ? batch.candidates[job.candidate - 1] : null;
  $("activity-title").textContent = candidate?.title || (job.kind === "develop" ? "Exercise development" : "Candidate generation");
  if ($("activity-preview").dataset.candidate !== (candidate?.title || "")) {
    $("activity-preview").replaceChildren(...(candidate ? [image(candidate)] : []));
    $("activity-preview").dataset.candidate = candidate?.title || "";
  }
  const seconds = job.metrics?.seconds;
  $("activity-status").textContent = job.error || job.stage + (seconds != null ? ` · ${seconds.toFixed(1)} s` : "");
  $("stages").replaceChildren(...(job.kind === "develop" ? stages.map((stage, i) => {
    const item = document.createElement("li");
    item.textContent = stage;
    if (stage === job.stage) item.setAttribute("aria-current", "step");
    if (job.status === "completed" || i < stages.indexOf(job.stage)) item.className = "done";
    return item;
  }) : []));
  const actions = [];
  if (["queued", "running"].includes(job.status)) {
    actions.push(button("Cancel job", async () => {
      try { await api(`jobs/${job.id}/cancel`, {}); }
      catch (error) { feedback(error.message); }
    }));
  } else if (job.status === "completed" && job.exercise) {
    actions.push(exerciseLink(job.exercise));
  } else if (["failed", "cancelled"].includes(job.status)) {
    const previous = job;
    actions.push(button("Retry job", () => {
      if (previous.kind === "develop") submit("develop", {batch: previous.batch, candidate: previous.candidate});
      else submit("batch", {brief: previous.brief, difficulty: previous.difficulty});
    }));
  }
  $("activity-actions").replaceChildren(...actions);
  syncControls();
}

function showBatch(entry) {
  batch = entry;
  saveBatch(batch);
  history.replaceState(null, "", "#" + batch.id);
  gallery();
}

async function loadBatch(id) {
  const entry = await api("jobs/" + id);
  if (entry.status === "completed" && entry.candidates) showBatch(entry);
}

function appendEvents(events) {
  for (const entry of events) {
    const line = document.createElement("li");
    const stamp = document.createElement("time");
    stamp.textContent = new Date(entry.timestamp * 1000).toLocaleTimeString();
    line.append(stamp, entry.message);
    $("events").append(line);
    lastEvent = entry.id;
  }
}

function watch(id, restore = false) {
  clearTimeout(timer);
  const version = ++pollVersion;
  lastEvent = 0;
  $("events").replaceChildren();
  localStorage.setItem(activeKey, id);
  const poll = async () => {
    try {
      let entry = await api("jobs/" + id + "?since=" + lastEvent);
      if (version !== pollVersion) return;
      appendEvents(entry.events);
      job = entry;
      pending = false;
      feedback();
      if (entry.status === "completed") {
        if (entry.kind === "batch") {
          if (!entry.candidates) entry = await api("jobs/" + id);
          if (version !== pollVersion) return;
          if (!restore || !batch || batch.id === entry.id) showBatch(entry);
        } else if (batch?.id === entry.batch) {
          await loadBatch(entry.batch);
        }
      }
      activity();
      if (["queued", "running"].includes(entry.status)) timer = setTimeout(poll, 800);
    } catch (error) {
      if (version !== pollVersion) return;
      feedback(error.message);
      timer = setTimeout(poll, 3000);
    }
  };
  poll();
}

async function submit(kind, payload) {
  if (busy()) return;
  pending = true;
  $("activity").hidden = false;
  $("activity-status").textContent = "Submitting job…";
  $("activity-actions").replaceChildren();
  syncControls();
  feedback();
  try {
    const result = await api(kind, payload);
    watch(result.job);
    $("activity").scrollIntoView({block: "nearest"});
  } catch (error) {
    pending = false;
    syncControls();
    feedback(error.message);
  }
}

$("generate").addEventListener("submit", event => {
  event.preventDefault();
  submit("batch", {brief: $("brief").value, difficulty: $("difficulty").value});
});
$("archive").addEventListener("change", async () => {
  try { await loadBatch($("archive").value); activity(); }
  catch (error) { feedback(error.message); }
});
$("close-candidate").addEventListener("click", () => $("candidate-dialog").close());
const restored = location.hash.slice(1) || past[0]?.id;
if (restored && /^[a-f0-9]{32}$/.test(restored)) {
  try { await loadBatch(restored); }
  catch (error) { feedback(error.message); }
}
const active = localStorage.getItem(activeKey);
if (active && /^[a-f0-9]{32}$/.test(active)) watch(active, true);
