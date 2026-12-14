// Original synthesized audition sounds. Pitch and velocity remain in the MIDI document.
const tau = 2 * Math.PI;

export function synthSample(context, part, pitch) {
  const drum = part === 0;
  const sampleRate = 24000;
  const buffer = context.createBuffer(1, sampleRate * (drum ? 1 : 5), sampleRate);
  const samples = buffer.getChannelData(0);
  const hz = 440 * 2 ** ((pitch - 69) / 12);
  let seed = 2047 + pitch;
  let previous = 0;
  for (let i = 0; i < samples.length; i++) {
    const t = i / sampleRate;
    const x = tau * hz * t;
    if (!drum) {
      const sine = Math.sin(x);
      if (part === 1) samples[i] = .56 * sine + .11 * Math.sin(2 * x) + .07 * Math.sin(x / 2);
      else if (part === 2) samples[i] = .35 * Math.sin(x + .9 * Math.exp(-7 * t) * Math.sin(2 * x)) * Math.exp(-2.2 * t);
      else if (part === 5) samples[i] = .19 * sine + .08 * Math.sin(x * 1.004) + .06 * Math.sin(2.008 * x);
      else samples[i] = .29 * sine + .10 * Math.sin(2 * x) + .06 * Math.sin(3 * x);
      continue;
    }
    seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
    const noise = seed / 2147483648 - 1;
    const high = (noise - previous) * .5;
    previous = noise;
    if (pitch === 36) {
      const phase = tau * (48 * t + 3 * (1 - Math.exp(-42 * t)));
      samples[i] = Math.sin(phase) * .86 * Math.exp(-12 * t);
    } else if (pitch === 39) {
      const early = [0, .013, .025].reduce((total, onset) =>
        total + (t >= onset ? Math.exp(-100 * (t - onset)) : 0), 0);
      samples[i] = high * (.26 * early + .22 * Math.exp(-21 * t));
    } else {
      samples[i] = high * .35 * Math.exp(-(pitch === 46 ? 12 : 44) * t);
    }
  }
  return buffer;
}
