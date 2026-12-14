const BAR = 1920;
const WINDOW = 2 * BAR;
const KICKS = new Set([35, 36]);
const clamp = (value, low, high) => Math.min(high, Math.max(low, value));
const noteOrder = (a, b) => a[0] - b[0] || a[1] - b[1] || a[2] - b[2] || a[3] - b[3];

export function copyWindow(notes, start) {
  return notes.filter(n => n[0] >= start && n[0] < start + WINDOW)
    .map(([tick, duration, pitch, velocity]) => [tick - start, duration, pitch, velocity]);
}

export function replaceWindow(notes, start, clip) {
  return notes.filter(n => n[0] < start || n[0] >= start + WINDOW)
    .concat(clip.map(([tick, duration, pitch, velocity]) => [tick + start, duration, pitch, velocity]))
    .sort(noteOrder);
}

export function applyFeel(original, matches, timing, dynamics, kickLock, context = []) {
  const byIndex = new Map(matches.map(match => [match.index, match]));
  const changed = original.map(([tick, duration, pitch, velocity], index) => {
    const match = byIndex.get(index);
    if (!match) return [tick, duration, pitch, velocity];
    const delta = kickLock && KICKS.has(pitch) ? 0 : Math.round(match.timing * timing);
    const onset = delta && tick + duration <= WINDOW ? clamp(tick + delta, 0, WINDOW - duration) : tick;
    return [onset, duration, pitch,
      clamp(Math.round(velocity + (match.velocity - velocity) * dynamics), 1, 127)];
  });
  const groups = new Map();
  original.forEach((note, i) => {
    if (!groups.has(note[2])) groups.set(note[2], []);
    groups.get(note[2]).push(i);
  });
  for (const [pitch, indexes] of groups) {
    // Same-pitch MIDI note-ons must preserve order and unambiguous note-offs.
    // If any movement introduces a collision, restore timing for that pitch.
    const external = context.filter(n => n[2] === pitch);
    indexes.sort((a, b) => original[a][0] - original[b][0]);
    const collides = indexes.some((i, position) => {
      const next = indexes[position + 1];
      const [tick, length] = changed[i];
      return (next !== undefined && tick + length > changed[next][0]) ||
        external.some(([other, duration]) => tick < other + duration && tick + length > other);
    });
    if (collides) for (const i of indexes) changed[i][0] = original[i][0];
  }
  return changed;
}
