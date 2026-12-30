"use strict";
// IMA ADPCM, the same as Adpcm.java and calls.py
const Adpcm = (() => {
  const STEPS = [7, 8, 9, 10, 11, 12, 13, 14, 16, 17, 19, 21, 23, 25, 28, 31, 34, 37, 41, 45, 50, 55, 60, 66, 73, 80, 88, 97, 107, 118, 130, 143,
    157, 173, 190, 209, 230, 253, 279, 307, 337, 371, 408, 449, 494, 544, 598, 658, 724, 796, 876, 963, 1060, 1166, 1282, 1411, 1552, 1707,
    1878, 2066, 2272, 2499, 2749, 3024, 3327, 3660, 4026, 4428, 4871, 5358, 5894, 6484, 7132, 7845, 8630, 9493, 10442, 11487, 12635, 13899,
    15289, 16818, 18500, 20350, 22385, 24623, 27086, 29794, 32767];
  const LATER = [-1, -1, -1, -1, 2, 4, 6, 8];
  const clamp = (low, x, high) => Math.max(low, Math.min(high, x));

  function move(at, code) {
    const step = STEPS[at.index];
    const change = (step >> 3) + (code & 4 ? step : 0) + (code & 2 ? step >> 1 : 0) + (code & 1 ? step >> 2 : 0);
    at.value = clamp(-32768, at.value + (code & 8 ? -change : change), 32767);
    at.index = clamp(0, at.index + LATER[code & 7], 88);
  }

  /** at: {value, index}, kept between packets. */
  function encode(at, samples) {
    const out = new Uint8Array(3 + (samples.length >> 1));
    out[0] = at.value >> 8; out[1] = at.value; out[2] = at.index;
    for (let i = 0; i < samples.length; i++) {
      const step = STEPS[at.index];
      let gap = samples[i] - at.value, code = 0;
      if (gap < 0) { code = 8; gap = -gap; }
      if (gap >= step) { code |= 4; gap -= step; }
      if (gap >= step >> 1) { code |= 2; gap -= step >> 1; }
      if (gap >= step >> 2) code |= 1;
      move(at, code);
      out[3 + (i >> 1)] |= i & 1 ? code : code << 4;
    }
    return out;
  }

  function decode(data) {
    const at = { value: (data[0] << 8 | data[1]) << 16 >> 16, index: clamp(0, data[2] << 24 >> 24, 88) };
    const out = new Float32Array((data.length - 3) * 2);
    for (let i = 0; i < out.length; i++) {
      const pair = data[3 + (i >> 1)];
      move(at, i & 1 ? pair & 15 : pair >> 4);
      out[i] = at.value / 32768;
    }
    return out;
  }
  return { encode, decode };
})();
if (typeof module !== "undefined") module.exports = Adpcm;
