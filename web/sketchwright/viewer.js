const parameter = new URLSearchParams(location.search).get("id") || "";
const generated = location.pathname.endsWith("/exercise.html");
const exercise = /^SW-\d{3,}$/.test(parameter) ? parameter : "";
const legacyEngineering = document.body.dataset.engineeringBracket === "true";
const base = generated ? "library-data/" + exercise + "/" : "";
const assets = {
  drawing: base + (generated ? "drawing.svg" : legacyEngineering ? "SW-001-engineering.svg" : "SW-001.svg"),
  reference: base + (generated ? "reference.dxf" : "SW-001-reference.dxf"),
  specification: base + "exercise.json",
  verification: base + "verification.json",
};
const get = id => document.getElementById(id);
const drawing = get("drawing");
const dimensions = get("show-dimensions");
const construction = get("show-construction");
const zoomIn = get("zoom-in");
const zoomOut = get("zoom-out");
const zoomReset = get("zoom-reset");

async function readAsset(path, type) {
  const response = await fetch(path);
  if (!response.ok) throw new Error(`Could not load ${path} (${response.status})`);
  return response[type]();
}

function setupDrawing(source) {
  const xml = new DOMParser().parseFromString(source, "image/svg+xml");
  if (xml.documentElement.localName !== "svg") throw new Error("Invalid drawing SVG");
  const svg = document.importNode(xml.documentElement, true);
  drawing.replaceChildren(svg);
  const drawingDimensions = svg.querySelector("#dimensions");
  const drawingConstruction = svg.querySelector("#construction");
  const [left, top, width, height] = svg.getAttribute("viewBox").split(" ").map(Number);
  if (generated || legacyEngineering) drawing.style.aspectRatio = width + " / " + height;
  let scale = 1;
  let centerX = left + width / 2;
  let centerY = top + height / 2;
  let drag;

  function showView() {
    const w = width / scale;
    const h = height / scale;
    centerX = Math.max(left + w / 2, Math.min(left + width - w / 2, centerX));
    centerY = Math.max(top + h / 2, Math.min(top + height - h / 2, centerY));
    svg.setAttribute("viewBox", [centerX - w / 2, centerY - h / 2, w, h].join(" "));
    zoomReset.textContent = `${Math.round(scale * 100)}%`;
    zoomOut.disabled = scale <= 1;
    zoomIn.disabled = scale >= 5;
    drawing.classList.toggle("zoomed", scale > 1);
  }

  function setScale(next) {
    scale = Math.max(1, Math.min(5, next));
    showView();
  }

  dimensions.disabled = construction.disabled = zoomReset.disabled = false;
  dimensions.addEventListener("change", () => {
    drawingDimensions.setAttribute("visibility", dimensions.checked ? "visible" : "hidden");
  });
  construction.addEventListener("change", () => {
    drawingConstruction.setAttribute("visibility", construction.checked ? "visible" : "hidden");
  });
  zoomIn.addEventListener("click", () => setScale(scale * 1.25));
  zoomOut.addEventListener("click", () => setScale(scale / 1.25));
  zoomReset.addEventListener("click", () => setScale(1));
  drawing.addEventListener("keydown", event => {
    const moves = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };
    if (scale <= 1 || !moves[event.key]) return;
    event.preventDefault();
    const [x, y] = moves[event.key];
    centerX += x * width / scale / 12;
    centerY += y * height / scale / 12;
    showView();
  });
  drawing.addEventListener("pointerdown", event => {
    if (scale <= 1 || drag || event.button !== 0) return;
    drag = { id: event.pointerId, x: event.clientX, y: event.clientY };
    drawing.setPointerCapture(event.pointerId);
    drawing.classList.add("dragging");
  });
  drawing.addEventListener("pointermove", event => {
    if (drag?.id !== event.pointerId) return;
    const ratio = width / scale / drawing.clientWidth;
    centerX -= (event.clientX - drag.x) * ratio;
    centerY -= (event.clientY - drag.y) * ratio;
    drag.x = event.clientX;
    drag.y = event.clientY;
    showView();
  });
  drawing.addEventListener("lostpointercapture", () => {
    drag = undefined;
    drawing.classList.remove("dragging");
  });
  showView();
}

function setupExercise(spec) {
  get("metadata").textContent = `${spec.id} · ${spec.difficulty}`;
  get("exercise-title").textContent = spec.title;
  if (generated) {
    document.title = "Sketchwright · " + spec.title;
    get("sheet-id").textContent = spec.id;
    get("svg-export").href = assets.drawing;
    get("svg-export").download = spec.id + ".svg";
    get("spec-export").href = assets.specification;
    get("verification-export").href = assets.verification;
    get("reference").download = spec.id + "-reference.dxf";
  }
  for (const skill of spec.skills) {
    const item = document.createElement("li");
    item.textContent = skill;
    get("skills").append(item);
  }
  for (const [name, original] of spec.instructions) {
    const text = legacyEngineering && name === "Interior cutout"
      ? "Use Detail A to locate the unrounded P, Q and S vertices. Connect P→Q→S→P, round each corner to R4 and retain the minor tangent arcs."
      : original;
    const item = document.createElement("li");
    const lead = document.createElement("strong");
    lead.textContent = name + ". ";
    item.append(lead, text);
    get("instructions").append(item);
  }
  setupCoordinates(spec);
  get("answer").addEventListener("toggle", event => {
    const reference = get("reference");
    if (event.target.open) reference.href = assets.reference;
    else reference.removeAttribute("href");
  });
}

function setupCoordinates(spec) {
  const toggle = get("show-coordinates");
  if (!toggle) return;
  const entries = Object.entries(spec.construction || {}).filter(([, values]) => values.length === 2);
  const table = document.createElement("table");
  const header = table.createTHead().insertRow();
  for (const title of ["Datum", "X (mm)", "Y (mm)"]) {
    const cell = document.createElement("th");
    cell.scope = "col";
    cell.textContent = title;
    header.append(cell);
  }
  const rows = table.createTBody();
  for (const [name, coords] of entries) {
    const row = rows.insertRow();
    for (const value of [name, ...coords.map(coordinate => spec.driving[coordinate] ?? coordinate)]) {
      row.insertCell().textContent = value;
    }
  }
  get("coordinate-table").replaceChildren(table);
  toggle.disabled = false;
  toggle.addEventListener("change", () => {
    get("coordinate-panel").hidden = !toggle.checked;
    if (toggle.checked) get("coordinate-panel").scrollIntoView({ block: "start" });
  });
}

function setupVerification(data) {
  const { geometry, constraints } = data;
  const dof = constraints.remaining_dof;
  const published = data.published_drawing;
  get("verification-status").textContent = published
    ? `Geometry and printed drawing checks passed · ${published.remaining_dof} remaining DoF in reduced model`
    : `Geometry checks passed · ${dof} remaining DoF in reduced model`;
  const rows = [
    ["Closed wires", geometry.closed_wires],
    ["Tangent joins", geometry.tangent_joins],
    ["Max closure", `${geometry.max_closure_mm.toExponential(2)} mm`],
    ["Max tangency", `${geometry.max_tangency_rad.toExponential(2)} rad`],
    ["Redundant equations", constraints.redundant_equations],
    ["Conflicts", constraints.conflicts_detected],
    ["Unresolved branches", constraints.unresolved_branches],
    ["Max reconstruction", `${constraints.max_geometry_residual_mm.toExponential(2)} mm`],
  ];
  if (published) rows.push(
    ["Printed driving callouts", published.driving_callouts],
    ["Drawing reconstruction rank", `${published.rank}/${published.unknowns}`],
    ["Error from printed values", `${published.max_geometry_residual_mm.toExponential(2)} mm`],
  );
  for (const [label, value] of rows) {
    const row = document.createElement("div");
    row.className = "metric";
    const term = document.createElement("dt");
    const description = document.createElement("dd");
    term.textContent = label;
    description.textContent = value;
    row.append(term, description);
    get("metrics").append(row);
  }
}

if (generated && !exercise) {
  get("exercise-title").textContent = "Exercise unavailable";
  drawing.textContent = "Choose an exercise from the library.";
} else {
  readAsset(assets.drawing, "text").then(setupDrawing).catch(error => {
    drawing.textContent = error.message;
  });
  readAsset(assets.specification, "json").then(setupExercise).catch(error => {
    get("exercise-title").textContent = "Exercise unavailable";
    get("instructions").textContent = error.message;
  });
  const verification = readAsset(assets.verification, "json");
  const measured = legacyEngineering
    ? Promise.all([verification, readAsset("SW-001-engineering.json", "json")]).then(
        ([data, published]) => ({...data, published_drawing: published}))
    : verification;
  measured.then(setupVerification).catch(error => {
    get("verification-status").textContent = error.message;
  });
}
