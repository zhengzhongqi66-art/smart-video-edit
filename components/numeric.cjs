"use strict";
// Minimal numeric extracts. See SOURCES.md and MIT licenses for provenance.
// Motionsmith: motion-math.js L13,16 (unchanged)
  const clamp = (v, a = 0, b = 1) => Math.min(b, Math.max(a, v));
  const smootherstep = u => { u = clamp(u); return u * u * u * (u * (u * 6 - 15) + 10); };

// Motionsmith: motion-math.js L53,56-82,87-90 (unchanged)
  const steps = n => u => u >= 1 ? 1 : Math.floor(clamp(u) * n) / n;
  function cubicBezier(x1, y1, x2, y2) {
    if (!(x1 >= 0 && x1 <= 1 && x2 >= 0 && x2 <= 1)) throw new RangeError('cubicBezier: x1 and x2 must be within [0, 1]');
    const cx = 3 * x1, bx = 3 * (x2 - x1) - cx, ax = 1 - cx - bx;
    const cy = 3 * y1, by = 3 * (y2 - y1) - cy, ay = 1 - cy - by;
    const sx = t => ((ax * t + bx) * t + cx) * t, sy = t => ((ay * t + by) * t + cy) * t;
    const dx = t => (3 * ax * t + 2 * bx) * t + cx;
    function solve(x) {
      let t = x;
      for (let i = 0; i < 8; i++) {
        const e = sx(t) - x;
        if (Math.abs(e) < 1e-7) return t;
        const d = dx(t);
        if (Math.abs(d) < 1e-6) break;
        t -= e / d;
      }
      let lo = 0, hi = 1;
      t = x;
      for (let i = 0; i < 60; i++) {
        const v = sx(t);
        if (Math.abs(v - x) < 1e-7) break;
        if (x > v) lo = t; else hi = t;
        t = (lo + hi) / 2;
      }
      return t;
    }
    return x => x <= 0 ? 0 : x >= 1 ? 1 : sy(solve(x));
  }
  function aeEase({outInfluence = 33.33, inInfluence = 33.33, outSpeed = 0, inSpeed = 0} = {}) {
    const io = clamp(outInfluence / 100, .001, 1), ii = clamp(inInfluence / 100, .001, 1);
    return cubicBezier(io, io * outSpeed, 1 - ii, 1 - ii * inSpeed);
  }

// Agentcut framing.ts, types removed
function framingCropAt(framing, seconds) {
  const path = framing.path;
  if (!path?.length || !Number.isFinite(seconds)) return framing.crop;
  if (seconds <= path[0].seconds) return path[0].crop;
  if (seconds >= path[path.length - 1].seconds)
    return path[path.length - 1].crop;
  let low = 0,
    high = path.length - 1;
  while (high - low > 1) {
    const mid = (low + high) >> 1;
    if (path[mid].seconds <= seconds) low = mid;
    else high = mid;
  }
  const a = path[low],
    b = path[high];
  const progress = (seconds - a.seconds) / (b.seconds - a.seconds);
  return {
    x: a.crop.x + (b.crop.x - a.crop.x) * progress,
    y: a.crop.y + (b.crop.y - a.crop.y) * progress,
    width: a.crop.width + (b.crop.width - a.crop.width) * progress,
    height: a.crop.height + (b.crop.height - a.crop.height) * progress,
  };
}

// Motionsmith: motion-math.js L10,171-181,183-186 (unchanged)
  const TAU = Math.PI * 2;
  function spring(t, {freq = 2, damping = .5} = {}) {
    if (t <= 0) return 0;
    const w = TAU * freq, z = damping;
    if (z < 1) {
      const wd = w * Math.sqrt(1 - z * z);
      return 1 - Math.exp(-z * w * t) * (Math.cos(wd * t) + z * w / wd * Math.sin(wd * t));
    }
    if (z === 1) return 1 - Math.exp(-w * t) * (1 + w * t);
    const r = Math.sqrt(z * z - 1), r1 = -w * (z - r), r2 = -w * (z + r);
    return 1 + (r2 * Math.exp(r1 * t) - r1 * Math.exp(r2 * t)) / (r1 - r2);
  }
  function springFromPhysics({stiffness = 170, damping = 26, mass = 1} = {}) {
    const w = Math.sqrt(stiffness / mass);
    return {freq: w / TAU, damping: damping / (2 * Math.sqrt(stiffness * mass))};
  }

// Motionsmith: motion-math.js L252-265,429-433,435-448 (unchanged)
  function pathSampler(points) {
    if (points.length < 2) throw new RangeError('pathSampler needs at least two points');
    const lengths = [0];
    for (let i = 1; i < points.length; i++) lengths.push(lengths[i - 1] + Math.hypot(points[i][0] - points[i - 1][0], points[i][1] - points[i - 1][1]));
    const total = lengths[lengths.length - 1];
    function at(u) {
      const d = clamp(u) * total;
      let lo = 0, hi = lengths.length - 1;
      while (hi - lo > 1) { const m = (lo + hi) >> 1; if (lengths[m] <= d) lo = m; else hi = m; }
      const seg = lengths[hi] - lengths[lo] || 1, k = (d - lengths[lo]) / seg, a = points[lo], b = points[hi];
      return {point: [a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k], angle: Math.atan2(b[1] - a[1], b[0] - a[0])};
    }
    return {at, length: total};
  }
  function resamplePath(points, n, {closed = false} = {}) {
    const pts = closed ? [...points, points[0]] : points, path = pathSampler(pts);
    return Array.from({length: n}, (_, k) => path.at(closed ? k / n : k / (n - 1)).point);
  }
  const signedArea = pts => pts.reduce((s, p, i) => { const q = pts[(i + 1) % pts.length]; return s + p[0] * q[1] - q[0] * p[1]; }, 0) / 2;
  function alignPaths(a, b, {closed = true} = {}) {
    if (a.length !== b.length) throw new RangeError('alignPaths: resample both paths to the same number of points first');
    let best = b;
    if (closed) {
      const wound = Math.sign(signedArea(a)) !== Math.sign(signedArea(b)) ? [...b].reverse() : b;
      let bestCost = Infinity;
      for (let s = 0; s < wound.length; s++) {
        let cost = 0;
        for (let i = 0; i < a.length; i++) { const q = wound[(i + s) % wound.length]; cost += (a[i][0] - q[0]) ** 2 + (a[i][1] - q[1]) ** 2; }
        if (cost < bestCost) { bestCost = cost; best = wound.map((_, i) => wound[(i + s) % wound.length]); }
      }
    }
    return best;
  }

// Motionsmith: motion-math.js L268-272,385,388-395,422-425 (unchanged)
  function hash(n, seed = 0) {
    let h = Math.imul((n | 0) ^ Math.imul(seed | 0, 0x9E3779B1), 0x85EBCA6B);
    h ^= h >>> 13; h = Math.imul(h, 0xC2B2AE35); h ^= h >>> 16;
    return (h >>> 0) / 4294967296;
  }
  function halton(i, base) { let f = 1, r = 0; while (i > 0) { f /= base; r += f * (i % base); i = Math.floor(i / base); } return r; }
  function exposureTimes(t, {fps = 60, shutter = 180, phase, samples = 16} = {}) {
    const ph = phase ?? -shutter / 2, open = t + ph / 360 / fps, length = shutter / 360 / fps;
    return Array.from({length: samples}, (_, j) => ({
      t: open + (j + .5) / samples * length,
      jitter: samples > 1 ? [halton(j + 1, 2) - .5, halton(j + 1, 3) - .5] : [0, 0],
      weight: 1 / samples,
    }));
  }
  function particle(i, t, {life = 3, seed = 0} = {}) {
    const start = hash(i, seed * 7 + 1) * life, local = t + start, cycle = Math.floor(local / life);
    return {u: (local - cycle * life) / life, cycle, rand: k => hash(i * 9973 + cycle * 131 + k, seed)};
  }

const input = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));
if (input.mode === 'exposure') {
  const times = exposureTimes(0, {fps:1, samples:input.samples, shutter:input.angle});
  process.stdout.write(JSON.stringify(times.map(({t,weight})=>[t,weight])));
} else if (input.mode === 'emitter') {
  const rows = Array.from({length:input.count}, (_,i) => {
    const p = particle(i, input.cycle, {life:1, seed:input.seed});
    return [p.u, p.rand(0), p.rand(1), p.rand(2), p.rand(3), p.rand(4), p.rand(5)];
  });
  process.stdout.write(JSON.stringify(rows));
} else if (input.mode === 'align') {
  const pairs = input.pairs.map(([start,end]) => {
    const a = resamplePath(start,192,{closed:true});
    const b = resamplePath(end,192,{closed:true});
    return [a,alignPaths(a,b)];
  });
  process.stdout.write(JSON.stringify(pairs));
} else if (input.mode === 'spring') {
  const p = springFromPhysics(input);
  process.stdout.write(JSON.stringify(Array.from({length: input.n}, (_, i) => spring(i / input.fps, p))));
} else if (input.mode === 'clusters') {
  const segmenter = new Intl.Segmenter('zh', {granularity: 'grapheme'});
  const chars = String.fromCodePoint(...input.codes);
  process.stdout.write(JSON.stringify(Array.from(segmenter.segment(chars), x => Array.from(x.segment).length)));
} else if (input.mode === 'easing') {
  const n = input.n;
  // All handles stay inside the unit square. No arbitrary expressions or callbacks.
  const curves = new Map([
    ['smooth', smootherstep],
    ['quick', cubicBezier(.18, .72, .28, 1)],
    ['settle', aeEase({outInfluence: 30, inInfluence: 57, outSpeed: .2})],
    ['ticks', steps(12)]
  ]);
  const curve = curves.get(input.curve ?? 'smooth');
  if (!curve) throw new Error('Unknown curve');
  const result = Array.from({length: n}, (_, i) => clamp(curve(i / (n - 1))));
  process.stdout.write(JSON.stringify(result));
} else if (input.mode === 'boxes') {
  const path = input.keys.map(([seconds,x,y,width,height]) => ({seconds,crop:{x,y,width,height}}));
  const framing = {crop:path[0].crop, path};
  const result = input.times.map(t => {
    const b = framingCropAt(framing, t);
    return [b.x,b.y,b.width,b.height];
  });
  process.stdout.write(JSON.stringify(result));
} else {
  throw new Error('Unknown operation');
}
