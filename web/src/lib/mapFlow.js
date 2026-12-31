// Flow animation on the map (owner request 2026-10-07: "animate the map lines so they visibly move towards the destination IP",
// i.e. animate the map lines so the direction to the target IP is visible; Kafka realtime preparation). Glowing particles
// travel along the arcs from the origin location to the server dot, with a fading tail; every particle that arrives
// triggers a ripple at the server dot.
//
// Two particle sources:
//   ambient  historical data (one folder): each arc spawns particles periodically, more often the more requests it
//            has (square root, so small locations stay visible).
//   pulse()  one real event (e.g. a Kafka message forwarded to the browser): a particle on that location's arc, or a temporary
//            arc when the location is not on the map yet. `live` mode turns off ambient so only real events
//            move. Other code only needs to send the window event `monishield:map-pulse` {lat, lon, n}.
//
// The particles are drawn on a 2D canvas laid over the map canvas (stage 66), projected with the map's own projection:
// the animation never changes a map source, so with a still camera MapLibre does not render at all. 30 steps a second at
// most (lower on a slow device, frames.js); stops by itself when the map is not visible, the tab is hidden, or paused.
// Direction is readable without motion too: base arcs get a faint -> bright gradient.

import { FLOW_RATES, due, frameGuard, globeTurns } from './frames.js';

const MAX = 320;          // maximum active particles
const TAIL = 0.14;        // tail length (fraction of the arc)
const RIPPLE_MS = 1100;
const SAMPLES = 48;       // points of a route, computed once per data change
const GLOW = 2.8;         // radius of the glow around a particle head, times the head's radius
const RAD_ = Math.PI / 180;

export function rgba(color, a) {
  const m = /^#?([0-9a-f]{6})$/i.exec((color || '').trim());
  if (!m) return color;
  const n = parseInt(m[1], 16);
  return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${a})`;
}

/** Quadratic arc (same as the map's arc lines): control point above the midpoint. */
export function arcOf(x0, y0, x1, y1) {
  return { x0, y0, x1, y1, cx: (x0 + x1) / 2, cy: (y0 + y1) / 2 + Math.hypot(x1 - x0, y1 - y0) / 4 };
}
const RAD = Math.PI / 180;
/** The great circle from (x0, y0) to (x1, y1) on the globe, as s in 0..1 -> [lon, lat]; longitudes run on past 180 so the
 *  line does not jump back across the whole map. */
function greatCircle(x0, y0, x1, y1) {
  const v = (x, y) => [Math.cos(y * RAD) * Math.cos(x * RAD), Math.cos(y * RAD) * Math.sin(x * RAD), Math.sin(y * RAD)];
  const A = v(x0, y0), B = v(x1, y1);
  const om = Math.acos(Math.max(-1, Math.min(1, A[0] * B[0] + A[1] * B[1] + A[2] * B[2]))), so = Math.sin(om) || 1;
  return (s) => {
    const a = Math.sin((1 - s) * om) / so, b = Math.sin(s * om) / so, q = [0, 1, 2].map((i) => A[i] * a + B[i] * b);
    let lon = Math.atan2(q[1], q[0]) / RAD;
    while (lon - x0 > 180) lon -= 360;
    while (lon - x0 < -180) lon += 360;
    return [lon, Math.atan2(q[2], Math.hypot(q[0], q[1])) / RAD];
  };
}
/** The way of one arc: the old curve on the flat map, the great circle on the globe. `.at(s)` = the point at share s. */
export function routeOf(x0, y0, x1, y1, globe = false) {
  const a = arcOf(x0, y0, x1, y1);
  a.at = globe ? greatCircle(x0, y0, x1, y1) : (s) => at(a, s);
  return a;
}
const at = (a, s) => { const u = 1 - s; return [u * u * a.x0 + 2 * u * s * a.cx + s * s * a.x1, u * u * a.y0 + 2 * u * s * a.cy + s * s * a.y1]; };
const durOf = (a) => Math.min(3200, Math.max(900, 800 + Math.hypot(a.x1 - a.x0, a.y1 - a.y0) * 45));

export const arcGradient = (accent) => ['interpolate', ['linear'], ['line-progress'], 0, rgba(accent, 0.25), 1, accent];

/** The route's points, so that a frame only reads them. */
function sampled(a) {
  a.pts = Array.from({ length: SAMPLES + 1 }, (_, k) => a.at(k / SAMPLES));
  return a;
}
const pointAt = (a, s) => {
  const x = Math.min(SAMPLES - 1e-6, Math.max(0, s * SAMPLES)), i = x | 0, f = x - i, p = a.pts[i], q = a.pts[i + 1];
  return [p[0] + (q[0] - p[0]) * f, p[1] + (q[1] - p[1]) * f];
};

/** Glow and head of a particle as one picture (the look of a blurred circle), head radius `R` pixels. */
function headSprite(accent) {
  const R = 16, size = Math.ceil(2 * GLOW * R), mid = size / 2;
  const c = document.createElement('canvas');
  c.width = c.height = size;
  const g = c.getContext('2d');
  const disc = (radius, blur, alpha) => {   // full up to 1 - blur of the radius, then a smooth fade to the edge
    const fill = g.createRadialGradient(mid, mid, 0, mid, mid, radius);
    for (let k = 0; k <= 4; k++) { const t = k / 4; fill.addColorStop(1 - blur + blur * t, rgba(accent, alpha * (1 - t * t * (3 - 2 * t)))); }
    g.fillStyle = fill;
    g.fillRect(0, 0, size, size);
  };
  disc(GLOW * R, 1, 0.3);
  disc(R, 0.35, 0.95);
  return { image: c, scale: size / R };   // drawn size = head radius * scale
}

export class FlowAnimator {
  /** map: a loaded maplibre Map; box: map element (for visibility detection). `this.canvas` lies over the map's canvas. */
  constructor(map, box) {
    this.map = map; this.arcs = []; this.parts = []; this.ripples = []; this.server = null; this.globe = false;
    this.on = true; this.live = false; this.visible = true; this.raf = 0; this.last = 0; this.drawn = false;
    this.frames = 0; this.moved = false; this.accent = '#000000'; this.serverColor = '#000000'; this.sprite = null;
    this.guard = frameGuard({ rates: FLOW_RATES, windowMs: 4000, warmMs: 3000 });
    this.onslow = null;   // called when the device is too slow for the animation (it stands still)
    this.canvas = document.createElement('canvas');
    this.canvas.className = 'flow'; this.canvas.setAttribute('aria-hidden', 'true');
    this.canvas.style.cssText = 'position:absolute;left:0;top:0;pointer-events:none';
    map.getCanvas().after(this.canvas);
    // a moving camera: draw again with the frame MapLibre renders, so the particles stay on their routes
    this._onMove = () => { this.moved = true; };
    this._onRender = () => { if (this.moved) { this.moved = false; if (this.drawn) this._paint(performance.now()); } };
    map.on('move', this._onMove); map.on('resize', this._onMove); map.on('render', this._onRender);
    this.io = new IntersectionObserver(([e]) => { this.visible = e.isIntersecting; this._kick(); });
    this.io.observe(box);
    this._onVis = () => this._kick();
    document.addEventListener('visibilitychange', this._onVis);
  }

  setColors(accent, server) {
    this.accent = accent; this.serverColor = server; this.sprite = headSprite(accent);
    if (this.drawn) this._paint(performance.now());
  }

  /** pts: [{lon, lat, requests, dim?}], server: {lon, lat} — ambient arcs rebuilt (travelling particles dropped).
   *  Points outside the chosen country (`dim`) keep their arc but send no particles. */
  setData(pts, server, globe = false) {
    this.globe = globe;
    this.server = server && Number.isFinite(server.lon) ? server : null;
    const max = Math.max(1, ...pts.map((p) => p.requests || 0));
    const now = performance.now();
    this.arcs = this.server ? pts.filter((p) => !p.dim).map((p) => {
      const a = sampled(routeOf(p.lon, p.lat, this.server.lon, this.server.lat, globe));
      const share = Math.sqrt((p.requests || 0) / max);
      a.every = 3800 - 3200 * share;            // ms between particles: 0.6 s (largest) .. 3.8 s (smallest)
      a.w = 1.5 + 2.5 * share;
      a.next = now + Math.random() * a.every;  // not in sync
      return a;
    }) : [];
    this.parts = []; this.ripples = [];
    this._clear();
    this._kick();
  }

  setPlaying(on) { this.on = on; if (!on) this._clear(); this._kick(); }
  setLive(live) { this.live = live; this._kick(); }
  /** The user asked for the animation: full rate from now on, whatever the device measures. */
  force() { this.guard.force(); this._kick(); }

  /** One real event from (lat, lon) toward the server; n = request count (max. 5 particles, staggered). */
  pulse({ lat, lon, n = 1, w = 2.5 }) {
    if (!this.server || !Number.isFinite(lat) || !Number.isFinite(lon)) return false;
    let a = this.arcs.find((x) => Math.abs(x.x0 - lon) < 0.05 && Math.abs(x.y0 - lat) < 0.05);
    if (!a) { a = sampled(routeOf(lon, lat, this.server.lon, this.server.lat, this.globe)); a.w = w; }
    const now = performance.now();
    for (let k = 0; k < Math.min(5, Math.max(1, n)); k++) this._spawn(a, now + k * 140);
    this._kick();
    return true;
  }

  destroy() {
    cancelAnimationFrame(this.raf); this.raf = 0;
    this.io.disconnect();
    this.map.off('move', this._onMove); this.map.off('resize', this._onMove); this.map.off('render', this._onRender);
    document.removeEventListener('visibilitychange', this._onVis);
    this.canvas.remove();
    this.arcs = []; this.parts = []; this.onslow = null;
  }

  // Internals
  _spawn(a, t0) {
    if (this.parts.length >= MAX) return;
    this.parts.push({ a, t0, dur: durOf(a) });
  }
  _active() { return this.on && this.guard.rate > 0 && this.visible && !document.hidden && (this.parts.length || this.ripples.length || (!this.live && this.arcs.length)); }
  _kick() {
    if (this.raf || !this._active()) return;
    this.guard.pause();
    this.raf = requestAnimationFrame((t) => this._frame(t));
  }
  _clear() {
    if (!this.drawn) return;
    const g = this.canvas.getContext('2d');
    g.setTransform(1, 0, 0, 1, 0, 0);
    g.clearRect(0, 0, this.canvas.width, this.canvas.height);
    this.drawn = false;
  }
  _frame(now) {
    this.raf = 0;
    if (!this._active()) return;
    if (globeTurns()) this.guard.pause();
    else if (this.guard.sample(now) && !this.guard.rate) { this._clear(); this.onslow?.(); return; }
    if (due(now, this.last, this.guard.rate)) {
      this.last = now;
      if (!this.live) for (const a of this.arcs) if (now >= a.next) { this._spawn(a, now); a.next = now + a.every * (0.8 + Math.random() * 0.4); }
      this.parts = this.parts.filter((p) => {
        if (now < p.t0 || now - p.t0 < p.dur) return true;
        if (this.ripples.length < 8) this.ripples.push(now);
        return false;
      });
      this.ripples = this.ripples.filter((t0) => now - t0 < RIPPLE_MS);
      this.frames++;
      this._paint(now);
    }
    this.raf = requestAnimationFrame((t) => this._frame(t));
  }
  /** The map's canvas sets the size (same resolution), and the camera where a place shows. -> (lon, lat) => [x, y, k] | null;
   *  k = how much smaller a circle looks away from the middle of the globe; null = behind the globe. */
  _camera() {
    const source = this.map.getCanvas(), c = this.canvas;
    const w = parseFloat(source.style.width) || source.clientWidth, h = parseFloat(source.style.height) || source.clientHeight;
    if (c.width !== source.width || c.height !== source.height) { c.width = source.width; c.height = source.height; }
    if (c.style.width !== source.style.width || c.style.height !== source.style.height) { c.style.width = source.style.width; c.style.height = source.style.height; }
    const g = c.getContext('2d');
    g.setTransform(c.width / (w || 1), 0, 0, c.height / (h || 1), 0, 0);
    g.clearRect(0, 0, w, h);
    const map = this.map;
    if (!this.globe) return { g, to: (lon, lat) => { const p = map.project([lon, lat]); return [p.x, p.y, 1]; } };
    // the camera stands 1.5 map heights from a sphere of radius R (as in MapView): a point is in front when the angle from
    // the middle of the view has cos > R / (R + d)
    const mid = map.getCenter(), R = (512 * 2 ** map.getZoom()) / (2 * Math.PI * Math.cos(mid.lat * RAD_)), d = 1.5 * h;
    const s = Math.sin(mid.lat * RAD_), co = Math.cos(mid.lat * RAD_), horizon = R / (R + d);
    return { g, to: (lon, lat) => {
      const cos = s * Math.sin(lat * RAD_) + co * Math.cos(lat * RAD_) * Math.cos((lon - mid.lng) * RAD_);
      if (cos <= horizon) return null;
      const p = map.project([lon, lat]);
      return [p.x, p.y, d / (d + R * (1 - cos))];
    } };
  }
  _paint(now) {
    const { g, to } = this._camera();
    const heads = [], tail = [];
    g.lineCap = 'round'; g.lineJoin = 'round';
    for (const p of this.parts) {
      if (now < p.t0) continue;
      const s = (now - p.t0) / p.dur;
      if (s >= 1) continue;
      const e = s * s * (3 - 2 * s);          // slow at the start/end
      const s0 = Math.max(0, e - TAIL);
      tail.length = 0;
      for (let k = 0; k <= 4; k++) { const q = pointAt(p.a, s0 + (e - s0) * (k / 4)); const xy = to(q[0], q[1]); if (xy) tail.push(xy); }
      if (!tail.length) continue;
      const first = tail[0], end = tail[tail.length - 1];
      if (tail.length > 1 && (first[0] !== end[0] || first[1] !== end[1])) {
        const fade = g.createLinearGradient(first[0], first[1], end[0], end[1]);
        fade.addColorStop(0, rgba(this.accent, 0)); fade.addColorStop(1, rgba(this.accent, 0.9));
        g.strokeStyle = fade; g.lineWidth = p.a.w; g.beginPath(); g.moveTo(first[0], first[1]);
        for (let k = 1; k < tail.length; k++) g.lineTo(tail[k][0], tail[k][1]);
        g.stroke();
      }
      const head = to(...pointAt(p.a, e));
      if (head) heads.push(head[0], head[1], (1.6 + p.a.w * 0.7) * head[2]);
    }
    const sp = this.sprite;
    if (sp) for (let i = 0; i < heads.length; i += 3) { const size = heads[i + 2] * sp.scale; g.drawImage(sp.image, heads[i] - size / 2, heads[i + 1] - size / 2, size, size); }
    const home = this.server && to(this.server.lon, this.server.lat);
    if (home) {
      g.strokeStyle = this.serverColor; g.lineWidth = 1.5;
      for (const t0 of this.ripples) {
        const k = (now - t0) / RIPPLE_MS;
        if (k >= 1) continue;
        g.globalAlpha = 0.7 * (1 - k); g.beginPath(); g.arc(home[0], home[1], (7 + 16 * k) * home[2] + 0.75, 0, 7); g.stroke();
      }
      g.globalAlpha = 1;
      // the server dot (radius 7 + 2 of outline, a map layer below this canvas) stays on top
      g.globalCompositeOperation = 'destination-out';
      g.beginPath(); g.arc(home[0], home[1], 9 * home[2], 0, 7); g.fill();
      g.globalCompositeOperation = 'source-over';
    }
    this.drawn = true;
  }
}
