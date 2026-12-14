import { synthSample } from "./synth.js";

const ranges = [[35, 59], [24, 60], [43, 84], [43, 84], [48, 96]];
const levels = [.78, .78, .55, .40, .62, .34];
const pans = [0, 0, -.25, .25, .05, .12];

export function samplePitch(part, pitch, program) {
  const [low, high] = part === 5 ? [48, 67] : part === 2 && program === 4 ? [53, 67] : ranges[part];
  return Math.min(high, Math.max(low, pitch));
}

function sampleKey(part, pitch, program) {
  const prefix = part === 5 ? "pad" : part === 2 && program === 4 ? "ep" : part;
  return `${prefix}-${samplePitch(part, pitch, program)}`;
}

export function voice(context, output, buffer, part, pitch, velocity, time, duration, program) {
  const source = context.createBufferSource();
  const envelope = context.createGain();
  source.buffer = buffer;
  source.playbackRate.value = 2 ** ((pitch - samplePitch(part, pitch, program)) / 12);
  const level = (velocity / 127) ** 1.3;
  const hold = part === 0 ? Math.max(.09, duration) : duration;
  const release = part === 0 ? .13 : part === 5 ? .24 : .045;
  envelope.gain.setValueAtTime(0, time);
  envelope.gain.linearRampToValueAtTime(level, time + Math.min(part === 5 ? .13 : .004, hold / 2));
  envelope.gain.setValueAtTime(level, time + hold);
  envelope.gain.linearRampToValueAtTime(0, time + hold + release);
  source.connect(envelope).connect(output);
  source.start(time);
  source.stop(time + hold + release);
  return { source, envelope, time, end: time + hold + release };
}

export class Playback {
  context = null;
  samples = new Map();
  looping = true;
  running = false;
  position = 0;
  voices = [];
  underruns = 0;
  cycles = 0;

  async prepare(tracks) {
    this.context ??= new AudioContext();
    await this.context.resume();
    if (!this.outputs) {
      const master = this.context.createDynamicsCompressor();
      master.connect(this.context.destination);
      this.outputs = levels.map((_, part) => {
        const output = this.context.createGain();
        output.gain.value = levels[part];
        const pan = this.context.createStereoPanner();
        pan.pan.value = pans[part];
        output.connect(pan).connect(master);
        return output;
      });
      this.voices = levels.map(() => new Set());
    }
    const needed = tracks.flatMap((track, i) => track.notes.map(note => [i, note[2], track.program]));
    for (let pitch = 48; pitch <= 96; pitch++) needed.push([4, pitch]);
    for (const [part, pitch, program] of needed) {
      const key = sampleKey(part, pitch, program);
      if (!this.samples.has(key)) {
        this.samples.set(key, synthSample(this.context, part, samplePitch(part, pitch, program)));
      }
    }
  }

  start(doc, tracks, position = this.position) {
    this.stop(false);
    this.tracks = tracks;
    this.secondsPerTick = 60 / (doc.tempo * doc.ticksPerQuarter);
    this.length = doc.loop.end - doc.loop.start;
    this.cycleSeconds = this.length * this.secondsPerTick;
    const now = this.context.currentTime;
    this.epoch = now + .055 - position * this.secondsPerTick;
    this.pending = new Map();
    this.lastSchedule = now;
    this.maxScheduleGapMs = 0;
    this.cursors = tracks.map(() => now + .05);
    this.position = position;
    this.cycles = 0;
    this.running = true;
    this.schedule();
    this.timer = setInterval(() => this.schedule(), 25);
  }

  setMix(muted, soloed) {
    this.outputs?.forEach((output, i) => {
      const audible = !muted.has(i) && (!soloed.size || soloed.has(i));
      output.gain.setTargetAtTime(audible ? levels[i] : 0, this.context.currentTime, .008);
    });
  }

  stopVoices(part) {
    if (!this.voices[part]) return;
    this.retireVoices(part, this.context.currentTime);
  }

  retireVoices(part, boundary) {
    const now = this.context.currentTime;
    for (const {source, envelope, time, end} of this.voices[part]) {
      if (end <= boundary) continue;
      if (time >= boundary) {
        source.stop(Math.max(now, boundary));
      } else {
        envelope.gain.cancelAndHoldAtTime(boundary);
        envelope.gain.linearRampToValueAtTime(0, boundary + .015);
        source.stop(boundary + .016);
      }
    }
  }

  setTrack(part, track, atBar = false) {
    if (!this.running) return;
    const now = this.context.currentTime;
    const barSeconds = this.secondsPerTick * 1920;
    const boundary = atBar
      ? this.epoch + Math.ceil((now + .15 - this.epoch) / barSeconds) * barSeconds
      : now + .015;
    this.pending.set(part, {track, boundary});
    this.schedule(false);
  }

  setLead(track) {
    this.setTrack(4, track);
  }

  stop(reset = true) {
    clearInterval(this.timer);
    if (this.running) {
      this.position = reset ? 0 : this.tick();
      this.voices.forEach((_, i) => this.stopVoices(i));
    } else if (reset) {
      this.position = 0;
    }
    this.running = false;
  }

  tick() {
    if (!this.running) return this.position;
    const ticks = Math.max(0, (this.context.currentTime - this.epoch) / this.secondsPerTick);
    return this.looping ? ticks % this.length : Math.min(ticks, this.length);
  }

  schedule(trackGap = true) {
    const now = this.context.currentTime;
    if (trackGap) {
      this.maxScheduleGapMs = Math.max(this.maxScheduleGapMs, (now - this.lastSchedule) * 1000);
      this.lastSchedule = now;
    }
    const horizon = now + .13;
    this.cycles = Math.max(0, Math.floor((now - this.epoch) / this.cycleSeconds));
    if (!this.looping && now >= this.epoch + this.cycleSeconds) {
      this.stop();
      return;
    }
    this.tracks.forEach((track, part) => {
      const pending = this.pending.get(part);
      if (pending && pending.boundary < horizon) {
        if (pending.boundary > this.cursors[part]) {
          this.scheduleTrack(track, part, now, pending.boundary);
        }
        const boundary = Math.max(now, pending.boundary);
        this.retireVoices(part, boundary);
        this.tracks[part] = pending.track;
        this.cursors[part] = boundary;
        this.pending.delete(part);
        track = pending.track;
      }
      this.scheduleTrack(track, part, now, horizon);
    });
  }

  scheduleTrack({notes, program}, part, now, horizon) {
    if (this.cursors[part] < now - .01) this.underruns++;
    const start = Math.max(this.cursors[part], now);
    if (start >= horizon) return;
    const first = Math.max(0, Math.floor((start - this.epoch) / this.cycleSeconds));
    const last = Math.floor((horizon - this.epoch) / this.cycleSeconds);
    for (let cycle = first; cycle <= last && (this.looping || cycle === 0); cycle++) {
      const origin = this.epoch + cycle * this.cycleSeconds;
      for (const [tick, duration, pitch, velocity] of notes) {
        const time = origin + tick * this.secondsPerTick;
        if (time < start || time >= horizon) continue;
        const buffer = this.samples.get(sampleKey(part, pitch, program));
        if (!buffer || buffer instanceof Promise) continue;
        const event = voice(this.context, this.outputs[part], buffer, part, pitch, velocity,
          time, duration * this.secondsPerTick, program);
        this.voices[part].add(event);
        event.source.onended = () => this.voices[part].delete(event);
      }
    }
    this.cursors[part] = horizon;
  }
}
