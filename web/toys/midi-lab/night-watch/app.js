import { Playback } from "./audio.js";
import { applyFeel, copyWindow, replaceWindow } from "./feel.js";
import { exportMidi } from "../midi.js";

const $ = id => document.getElementById(id);
const playback = new Playback();
const muted = new Set();
const soloed = new Set();
const barTicks = 1920;
const labels = ["A", "17%", "33%", "50%", "67%", "83%", "B"];
const storageKey = "lithophone-night-watch-public-v1";
const defaults = {position: 0, humanized: false, timing: 65, dynamics: 75, kickLock: true, sync: true};
let state = {...defaults};
let data;
let generation = 0;

function button(label, action) {
  const element = document.createElement("button");
  element.type = "button";
  element.textContent = label;
  element.onclick = action;
  return element;
}

function save() {
  try { localStorage.setItem(storageKey, JSON.stringify(state)); }
  catch (error) { console.info("Could not save the local audition", error); }
}

function currentDocument() {
  const {document: original, positions, matches} = data;
  const tracks = original.tracks.slice();
  const lead = tracks[4];
  tracks[4] = {...lead, notes: replaceWindow(lead.notes, 0, positions[state.position])};
  if (state.humanized) {
    const drums = tracks[0];
    const originalHits = copyWindow(drums.notes, 0);
    const transformed = applyFeel(originalHits, matches,
      state.timing / 100, state.dynamics / 100, state.kickLock,
      drums.notes.filter(note => note[0] >= 2 * barTicks));
    tracks[0] = {...drums, notes: replaceWindow(drums.notes, 0, transformed)};
  }
  return {...original, tracks};
}

function miniature(notes, low, high) {
  const canvas = document.createElement("canvas");
  canvas.width = 112;
  canvas.height = 56;
  canvas.setAttribute("aria-hidden", "true");
  const context = canvas.getContext("2d");
  context.fillStyle = "#354e57";
  context.fillRect(56, 0, 1, 56);
  context.fillStyle = "#99e0d3";
  for (const [tick, duration, pitch] of notes) {
    context.fillRect(tick * 112 / (2 * barTicks), 2 + (high - pitch) * 49 / (high - low),
      Math.max(2, duration * 112 / (2 * barTicks)), 3);
  }
  return canvas;
}

function renderTimeline() {
  const grid = document.createElement("div");
  grid.className = "timeline-grid";
  $("timeline").replaceChildren(grid);
  const cell = (label, bar, active) => {
    const node = document.createElement("div");
    node.className = active ? "cell has-notes" : "cell";
    node.textContent = label;
    if (bar !== undefined) node.dataset.bar = bar;
    grid.append(node);
  };
  cell("Chords");
  data.document.chords.forEach((chord, index) => cell(chord.label, index));
  currentDocument().tracks.forEach((track, part) => {
    if (!track.notes.length && part !== 4) return;
    const mixer = document.createElement("div");
    mixer.className = "track-controls";
    const title = document.createElement("span");
    title.textContent = ["Drums", "Bass", "Keys", "Organ", "Lead", "Pad"][part];
    mixer.append(title);
    for (const [name, set] of [["Mute", muted], ["Solo", soloed]]) {
      const control = button(name[0], () => {
        if (set.has(part)) set.delete(part); else set.add(part);
        control.setAttribute("aria-pressed", String(set.has(part)));
        playback.setMix(muted, soloed);
      });
      control.setAttribute("aria-label", `${name} ${title.textContent}`);
      control.setAttribute("aria-pressed", String(set.has(part)));
      mixer.append(control);
    }
    grid.append(mixer);
    for (let bar = 0; bar < 8; bar++) {
      cell("", bar, track.notes.some(note => note[0] >= bar * barTicks && note[0] < (bar + 1) * barTicks));
    }
  });
}

function updateControls() {
  for (const child of $("positions").children) {
    child.setAttribute("aria-pressed", String(Number(child.dataset.position) === state.position));
  }
  $("original").setAttribute("aria-pressed", String(!state.humanized));
  $("humanized").setAttribute("aria-pressed", String(state.humanized));
  for (const key of ["timing", "dynamics"]) {
    $(key).value = state[key];
    $(key + "-value").textContent = `${state[key]}%`;
  }
  $("kick-lock").checked = state.kickLock;
  $("sync").checked = state.sync;
}

function update(...parts) {
  const {tracks} = currentDocument();
  for (const part of parts) playback.setTrack(part, tracks[part], state.sync);
  save();
  updateControls();
}

function download(doc, filename) {
  const uri = URL.createObjectURL(new Blob([exportMidi(doc)], {type: "audio/midi"}));
  const link = document.createElement("a");
  link.href = uri;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(uri), 1000);
}

function frame() {
  const beats = Math.floor(playback.tick() / 480);
  const bar = Math.floor(beats / 4);
  $("position").textContent = `${bar + 1}.${beats % 4 + 1}`;
  if ($("timeline").dataset.bar !== String(bar)) {
    $("timeline").dataset.bar = bar;
    $("timeline").querySelectorAll("[data-bar]").forEach(el =>
      el.classList.toggle("current", Number(el.dataset.bar) === bar));
  }
  requestAnimationFrame(frame);
}

async function init() {
  const response = await fetch("session.json");
  if (!response.ok) throw Error("The Night Watch arrangement could not load.");
  data = await response.json();
  try {
    const saved = JSON.parse(localStorage.getItem(storageKey));
    if (saved && Number.isInteger(saved.position) && data.positions[saved.position]) state = {...defaults, ...saved};
  } catch (error) { console.info("Could not restore the local audition", error); }

  const pitches = data.positions.flatMap(notes => notes.map(note => note[2]));
  const low = Math.min(...pitches) - 1;
  const high = Math.max(...pitches) + 1;
  data.positions.forEach((notes, index) => {
    const choice = button(labels[index], () => { state.position = index; update(4); });
    choice.dataset.position = index;
    choice.append(miniature(notes, low, high));
    $("positions").append(choice);
  });
  renderTimeline();
  updateControls();
  $("play").onclick = async () => {
    if (playback.running) return;
    const request = ++generation;
    $("play").disabled = true;
    try {
      const preparation = currentDocument().tracks;
      preparation[4] = {...preparation[4], notes: data.positions.flat()};
      await playback.prepare(preparation);
      if (request !== generation) return;
      const doc = currentDocument();
      playback.setMix(muted, soloed);
      playback.start(doc, doc.tracks);
    } catch (error) { $("status").textContent = error.message; }
    finally { $("play").disabled = false; }
  };
  $("stop").onclick = () => { generation++; playback.stop(); };
  $("cue").onclick = () => {
    const doc = currentDocument();
    if (playback.running) playback.start(doc, doc.tracks, 0);
    else playback.position = 0;
  };
  $("original").onclick = () => { state.humanized = false; update(0); };
  $("humanized").onclick = () => { state.humanized = true; update(0); };
  for (const key of ["timing", "dynamics"]) {
    $(key).oninput = () => { state[key] = Number($(key).value); state.humanized = true; update(0); };
  }
  $("kick-lock").onchange = () => { state.kickLock = $("kick-lock").checked; update(0); };
  $("sync").onchange = () => { state.sync = $("sync").checked; save(); };
  $("reset").onclick = () => { state = {...defaults}; update(0, 4); };
  $("export").onclick = () => download(currentDocument(), "night-watch-arrangement.mid");
  $("export-phrase").onclick = () => {
    const doc = currentDocument();
    download({...doc, loop: {start: 0, end: 2 * barTicks}, tracks: [doc.tracks[4]]},
      "night-watch-phrase-" + state.position + ".mid");
  };
  frame();
}

init().catch(error => { $("status").textContent = error.message; });
