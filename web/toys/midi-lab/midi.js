// Standard MIDI File format 1 for the fixed-tempo musical document.
const ascii = value => [...value].map(char => char.charCodeAt(0));
const word = n => [(n >>> 8) & 255, n & 255];
const dword = n => [...word(n >>> 16), ...word(n)];
const variable = value => {
  const bytes = [value & 127];
  while (value >>= 7) bytes.unshift((value & 127) | 128);
  return bytes;
};

function chunk(name, bytes) {
  return [...ascii(name), ...dword(bytes.length), ...bytes];
}

function trackChunk(events, end) {
  events.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  const bytes = [];
  let prior = 0;
  for (const [tick, , data] of events) {
    bytes.push(...variable(tick - prior), ...data);
    prior = tick;
  }
  bytes.push(...variable(Math.max(0, end - prior)), 255, 47, 0);
  return chunk("MTrk", bytes);
}

export function exportMidi(doc) {
  const end = doc.loop.end;
  const tempo = Math.round(60000000 / doc.tempo);
  const conductor = trackChunk([
    [0, 0, [255, 81, 3, (tempo >>> 16) & 255, ...word(tempo)]],
    [0, 0, [255, 88, 4, doc.meter[0], Math.log2(doc.meter[1]), 24, 8]],
  ], end);
  const trackData = doc.tracks.map((track, index) => {
    const channel = track.drum ? 9 : index;
    const label = ascii(track.role);
    const events = [[0, -2, [255, 3, ...variable(label.length), ...label]],
                    [0, -1, [192 | channel, track.program]]];
    for (const [onset, duration, pitch, velocity] of track.notes) {
      events.push([onset, 1, [144 | channel, pitch, velocity]],
                  [onset + duration, 0, [128 | channel, pitch, 0]]);
    }
    return trackChunk(events, end);
  });
  const header = chunk("MThd", [...word(1), ...word(1 + trackData.length), ...word(doc.ticksPerQuarter)]);
  return Uint8Array.from([...header, ...conductor, ...trackData.flat()]);
}
