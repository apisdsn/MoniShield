<!-- Request origin map (DRD §7) with MapLibre GL. No requests to outside domains: land/borders from /map/*.geojson
     (built by ingest), labels from /map/labels.json, Noto Sans glyphs from /fonts (bundled). 13 layers §7.3; presets
     Indonesia/World (fit bounds); dots per location + clustering < 40 px up to zoom 7 (cluster circles
     without numbers, owner decision 2026-10-06; numbers in the tooltip and on the labels of the 6 largest locations); arcs per location; server
     dot; chart-style tooltip with "View in table"; cooperative gestures (Ctrl + wheel, two fingers); keyboard
     (arrows, +/−, 0, Esc); attribution always visible; theme/language/data change without losing position.
     MapLibre is loaded separately (dynamic import) so other pages do not carry it.
     Flow animation (owner request 2026-10-07; lib/mapFlow.js): particles travel from the origin location to the server dot +
     a ripple on arrival; arcs graded faint -> bright toward the server. Play/pause button (remembered per browser; off by default
     when the system asks for reduced motion). Realtime-ready: `pulse({lat, lon, n})` (bind:this) or the window event
     `monishield:map-pulse`; the `live` prop turns off ambient particles so only real events move.
     `pub` (public home page, owner request 2026-10-28): the data has no IP counts and the server has no IP address, so
     labels and tooltips name requests only.
     Every other map (Stage 64): flat (2D) or MapLibre's globe (3D), a tint per country by requests, a flag label on the
     busiest countries (HTML markers), a chosen country (`country`), the error colour in a findings layer (`tone`) and, on
     the globe in the World view, a slow rotation. The home page stays flat and without any of these. -->
<script module>
  let labelsP = null;   // labels.json is shared by all maps on the page
  const loadLabels = () => (labelsP ||= fetch('/map/labels.json').then((r) => (r.ok ? r.json() : { c: [], p: [], k: [] })).catch(() => ({ c: [], p: [], k: [] })));
  export const PRESETS = { id: [[94, -12], [142, 8]], world: [[-168, -60], [168, 80]] };
  // MapLibre, loaded once for all maps. Here and not in the component: the listeners that wait for its stylesheet live as
  // long as the page and would keep the first map that asked for it in memory.
  let libP = null;
  const loadLibrary = () => (libP ||= Promise.all([import('maplibre-gl'), import('maplibre-gl/dist/maplibre-gl.css'),
    import('maplibre-gl/dist/maplibre-gl-worker.mjs?url')]).catch((e) => { libP = null; throw e; }));
  // country shapes for the tint; a failed download is tried again on the next map (the file appears after an ingest)
  let shapesP = null;
  const loadShapes = () => (shapesP ||= fetch('/map/countries.geojson').then((r) => (r.ok ? r.json() : Promise.reject(r.status))).catch(() => {
    shapesP = null;
    return { type: 'FeatureCollection', features: [] };
  }));
  const RAD = Math.PI / 180;
  const PINS = 8;                                  // countries with a flag label
  const SPIN = 5;                                  // degrees of longitude per second
  const GLOBE_LAT = 14;                            // centre latitude of the globe's World view
  // places of a flag label around its dot, tried in this order until one is free
  const OFFSETS = [[-44, -24], [46, -22], [50, 26], [-50, 20], [0, -38], [14, 38], [-60, -2], [62, 0], [44, -46], [-44, -46], [44, 48], [-44, 48]];
  const onlyCC = (codes) => ['in', ['get', 'cc'], ['literal', codes]];
  function graticule() {
    const line = (coordinates) => ({ type: 'Feature', properties: {}, geometry: { type: 'LineString', coordinates } });
    const range = (a, b, step) => Array.from({ length: Math.round((b - a) / step) + 1 }, (_, i) => a + i * step);
    return { type: 'FeatureCollection', features: [...range(-180, 160, 20).map((x) => line(range(-80, 80, 5).map((y) => [x, y]))),
      ...range(-60, 60, 20).map((y) => line(range(-180, 180, 5).map((x) => [x, y])))] };
  }
</script>

<script>
  import { onMount, tick, untrack } from 'svelte';
  import { lang, t, countryName } from '../i18n.js';
  import { theme } from '../theme.js';
  import { num, compactNum } from '../format.js';
  import { load as loadPref, save as savePref } from '../store.js';
  import { FlowAnimator, arcGradient, routeOf } from './mapFlow.js';
  import { SPIN_RATES, due, frameGuard, overlayOpen, setTurning, userActivity } from './frames.js';
  import Icon from './Icon.svelte';

  /** points: [{lat, lon, city, region, cc, ips, requests, modules: {module: n}, dim?}] (ascending); server: {ip, lat, lon, city, cc}.
   *  dim: outside the chosen country. countsOnly: the points are filtered by layer, so IP and module counts are not theirs. */
  let { points = [], server = null, preset = $bindable('id'), onpick = null, label = '', compact = false, tall = false, live = false, pub = false,
        mode = '2D', country = null, onselect = null, tone = 'accent', countsOnly = false } = $props();   // tall: fills its row (Command Center)
  const rich = $derived(!pub);
  const globe = $derived(!pub && mode === '3D');
  const plain = $derived(pub || countsOnly);
  let box = $state(), wrap = $state(), map = null, ml = null, ready = $state(false), failed = $state(false);
  let tip = $state(null), full = $state(false);   // tip: {x, y, kind, ...}
  let anim = null;
  let wantSpin = $state(!matchMedia('(prefers-reduced-motion: reduce)').matches);
  let slow = $state(false);   // the device cannot keep up with the turning globe: it stands until the user starts it
  const spinGuard = frameGuard({ rates: SPIN_RATES, windowMs: 2000, warmMs: 3000 });
  const spinning = $derived(globe && preset === 'world' && wantSpin && !slow && !country);
  let held = false, seen = true, userMoved = false, ring = $state(null);   // held: pointer on the map or a label
  const pref = loadPref('map_anim', null);
  let playing = $state(pref === null ? !matchMedia('(prefers-reduced-motion: reduce)').matches : pref === '1');
  let flowSlow = $state(false);   // stands still on a slow device: the button shows "play"
  const moving = $derived(playing && !flowSlow);
  function togglePlay() {
    playing = !moving; savePref('map_anim', playing ? '1' : '0');
    if (playing) anim?.force();   // the user's own choice wins over the frame guard
    flowSlow = false;
    anim?.setPlaying(playing);
  }
  /** One real event (e.g. from Kafka): a particle from (lat, lon) to the server. -> true when drawn. */
  export function pulse(ev) { return anim?.pulse(ev) ?? false; }

  const css = (n) => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
  const place = (p, l) => [p.city, p.region, $countryName(p.cc)].filter(Boolean).filter((x, i, a) => a.indexOf(x) === i).join(', ') || (l === 'en' ? 'Unknown' : 'Tidak diketahui');
  const shortName = (p) => p.city || p.region || $countryName(p.cc) || '?';

  /** The map with its particles as a PNG. The WebGL canvas keeps no copy of its picture, so it is drawn again and read in
   *  the same task. The flag labels are not part of it. */
  function snapshot() {
    if (!map) return '';
    const source = map.getCanvas(), out = document.createElement('canvas');
    map.redraw();
    out.width = source.width; out.height = source.height;
    const g = out.getContext('2d');
    g.drawImage(source, 0, 0);
    if (anim?.canvas.width) g.drawImage(anim.canvas, 0, 0, out.width, out.height);
    return out.toDataURL('image/png');
  }

  // Data -> GeoJSON
  function features(pts, onGlobe) {
    const max = Math.max(1, ...pts.map((p) => p.requests));
    const byRank = [...pts].sort((a, b) => b.requests - a.requests);
    const rank = new Map(byRank.map((p, i) => [p, i + 1]));
    const loc = pts.map((p, i) => ({ type: 'Feature', id: i + 1, geometry: { type: 'Point', coordinates: [p.lon, p.lat] },
      properties: { i, requests: p.requests, ips: p.ips, dim: p.dim ? 1 : 0, rank: rank.get(p), name: shortName(p), sub: plain ? `${num(p.requests, $lang)} req` : `${num(p.ips, $lang)} IP · ${num(p.requests, $lang)} req` } }));
    const arcs = server ? pts.map((p) => {
      const way = routeOf(p.lon, p.lat, server.lon, server.lat, onGlobe), steps = onGlobe ? 48 : 24;   // flat: the old curve
      const line = Array.from({ length: steps + 1 }, (_, k) => way.at(k / steps));
      return { type: 'Feature', geometry: { type: 'LineString', coordinates: line },
        properties: { w: 1 + (3 * p.requests) / max, op: p.dim ? 0.12 : p.requests < max * 0.01 ? 0.25 : 0.45 } };
    }) : [];
    return { loc: { type: 'FeatureCollection', features: loc }, top: { type: 'FeatureCollection', features: loc.filter((f) => f.properties.rank <= 6) },
      arcs: { type: 'FeatureCollection', features: arcs }, max };
  }
  const srvFC = () => ({ type: 'FeatureCollection', features: server ? [{ type: 'Feature', geometry: { type: 'Point', coordinates: [server.lon, server.lat] },
    properties: { name: server.ip ? `${$t('map.server')}\n${server.ip}` : $t('map.server') } }] : [] });
  function labelFC(L) {
    const P = (x, y, props) => ({ type: 'Feature', geometry: { type: 'Point', coordinates: [x, y] }, properties: props });
    return {
      c: { type: 'FeatureCollection', features: L.c.map(([id, en, x, y, r]) => P(x, y, { id: id.toUpperCase(), en: en.toUpperCase(), r })) },
      p: { type: 'FeatureCollection', features: L.p.map(([n, x, y]) => P(x, y, { n })) },
      k: { type: 'FeatureCollection', features: L.k.map(([n, x, y]) => P(x, y, { n })) },
    };
  }

  // Style
  function colors() {
    return { sea: css('--card2'), land: css('--land'), coast: css('--coast'), accent: css(tone === 'err' ? '--err' : '--accent'), server: css('--c10'), fg: css('--fg'), muted: css('--muted'),
      halo: css('--card2') };
  }
  const pointPaint = (c, max) => rich
    ? { 'circle-radius': ['+', 4, ['*', 4, ['sqrt', ['/', ['get', 'requests'], Math.max(max, 1)]]]], 'circle-color': c.accent, 'circle-opacity': ['case', ['==', ['get', 'dim'], 1], 0.35, 1],
        'circle-stroke-color': c.accent, 'circle-stroke-width': 3, 'circle-stroke-opacity': ['case', ['==', ['get', 'dim'], 1], 0.08, 0.22] }
    : { 'circle-radius': 5, 'circle-color': c.accent, 'circle-stroke-color': c.accent, 'circle-stroke-width': 2, 'circle-stroke-opacity': 0.45 };
  function style(L, d, c, l) {
    const font = ['Noto Sans Regular'], bold = ['Noto Sans Bold'];
    const o = location.origin;
    return {
      version: 8, glyphs: `${o}/fonts/{fontstack}/{range}.pbf`,   // bundled glyphs (DRD §7.2); no sprite
      projection: { type: globe ? 'globe' : 'mercator' },
      sources: {
        ...(rich ? { grat: { type: 'geojson', data: graticule() }, countries: { type: 'geojson', data: { type: 'FeatureCollection', features: [] } } } : {}),
        land: { type: 'geojson', data: `${o}/map/land.geojson` },
        borders: { type: 'geojson', data: `${o}/map/borders-country.geojson` },
        prov: { type: 'geojson', data: `${o}/map/borders-province-id.geojson` },
        arcs: { type: 'geojson', data: d.arcs, lineMetrics: true },   // lineMetrics: directional gradient (origin faint -> server bright)
        loc: { type: 'geojson', data: d.loc, cluster: true, clusterRadius: 40, clusterMaxZoom: 7,
          clusterProperties: { requests: ['+', ['get', 'requests']], ips: ['+', ['get', 'ips']], dim: ['min', ['get', 'dim']] } },
        top: { type: 'geojson', data: d.top },
        srv: { type: 'geojson', data: srvFC() },
        lc: { type: 'geojson', data: L.c }, lp: { type: 'geojson', data: L.p }, lk: { type: 'geojson', data: L.k },
      },
      layers: [
        { id: 'sea', type: 'background', paint: { 'background-color': c.sea } },
        ...(rich ? [{ id: 'grat', type: 'line', source: 'grat', layout: { visibility: globe ? 'visible' : 'none' }, paint: { 'line-color': c.coast, 'line-width': 0.6, 'line-opacity': 0.28 } }] : []),
        { id: 'land', type: 'fill', source: 'land', paint: { 'fill-color': c.land } },
        ...(rich ? [{ id: 'tint', type: 'fill', source: 'countries', filter: onlyCC([]), paint: { 'fill-color': c.accent, 'fill-opacity': 0 } }] : []),
        { id: 'coast', type: 'line', source: 'land', paint: { 'line-color': c.coast, 'line-width': 0.5 } },
        { id: 'borders', type: 'line', source: 'borders', paint: { 'line-color': c.coast, 'line-width': 0.75 } },
        ...(rich ? [{ id: 'tint-line', type: 'line', source: 'countries', filter: onlyCC([]), paint: { 'line-color': c.accent, 'line-width': 0.7, 'line-opacity': 0 } }] : []),
        { id: 'prov', type: 'line', source: 'prov', minzoom: 4, paint: { 'line-color': c.coast, 'line-width': 0.5, 'line-dasharray': [3, 2] } },
        { id: 'arcs', type: 'line', source: 'arcs', layout: { 'line-cap': 'round' }, paint: { 'line-gradient': arcGradient(c.accent), 'line-width': ['get', 'w'], 'line-opacity': ['get', 'op'] } },
        { id: 'clusters', type: 'circle', source: 'loc', filter: ['has', 'point_count'],
          paint: { 'circle-color': c.accent, 'circle-opacity': ['case', ['==', ['get', 'dim'], 1], 0.08, 0.28], 'circle-stroke-color': c.accent, 'circle-stroke-width': 2, 'circle-stroke-opacity': ['case', ['==', ['get', 'dim'], 1], 0.3, 0.9],
            'circle-radius': ['interpolate', ['linear'], ['sqrt', ['get', 'requests']], 0, 12, Math.sqrt(Math.max(d.max * 4, 1)), 22] } },
        { id: 'points', type: 'circle', source: 'loc', filter: ['!', ['has', 'point_count']],
          layout: { 'circle-sort-key': ['get', 'requests'] },   // largest on top (old)
          paint: pointPaint(c, d.max) },
        { id: 'server', type: 'circle', source: 'srv', paint: { 'circle-radius': 7, 'circle-color': c.server, 'circle-stroke-color': c.halo, 'circle-stroke-width': 2 } },
        // labels: bottom -> top order = low -> high priority (regency < province < country < IP location < server)
        { id: 'lbl-kab', type: 'symbol', source: 'lk', minzoom: 7,
          layout: { 'text-field': ['get', 'n'], 'text-font': font, 'text-size': 10, 'text-padding': 4 },
          paint: { 'text-color': c.muted, 'text-halo-color': c.halo, 'text-halo-width': 1.2 } },
        { id: 'lbl-prov', type: 'symbol', source: 'lp', minzoom: 4,
          layout: { 'text-field': ['get', 'n'], 'text-font': font, 'text-size': 11, 'text-padding': 4, 'text-max-width': 8 },
          paint: { 'text-color': c.muted, 'text-halo-color': c.halo, 'text-halo-width': 1.2 } },
        { id: 'lbl-country-small', type: 'symbol', source: 'lc', minzoom: rich ? 4 : 3, filter: ['>', ['get', 'r'], 2],
          layout: { 'text-field': ['get', l === 'en' ? 'en' : 'id'], 'text-font': bold, 'text-size': 10, 'text-letter-spacing': 0.15, 'text-max-width': 7 },
          paint: { 'text-color': c.muted, 'text-halo-color': c.halo, 'text-halo-width': 1, 'text-opacity': 0.85 } },
        { id: 'lbl-country', type: 'symbol', source: 'lc', minzoom: rich ? 4 : 0, filter: ['<=', ['get', 'r'], 2],
          layout: { 'text-field': ['get', l === 'en' ? 'en' : 'id'], 'text-font': bold, 'text-size': 11, 'text-letter-spacing': 0.18, 'text-max-width': 7 },
          paint: { 'text-color': c.muted, 'text-halo-color': c.halo, 'text-halo-width': 1, 'text-opacity': 0.9 } },
        { id: 'lbl-loc', type: 'symbol', source: 'loc', minzoom: rich ? 5 : 0, filter: ['all', ['!', ['has', 'point_count']], ['>', ['get', 'rank'], 6]],
          layout: { 'text-field': ['get', 'name'], 'text-font': font, 'text-size': 11, 'text-anchor': 'left', 'text-offset': [0.9, 0], 'text-optional': true,
            'symbol-sort-key': ['-', ['get', 'requests']] },
          paint: { 'text-color': c.fg, 'text-halo-color': c.halo, 'text-halo-width': 1.4 } },
        { id: 'lbl-top', type: 'symbol', source: 'top', minzoom: rich ? 5 : 0,   // the 6 largest locations are always labeled (old); with flag labels only zoomed in
          // 6 largest: placed first (top layer) and may switch sides; do not overlap other labels (§7.3)
          // bold name + small "N IP · N req" line (old label style; requested by the owner 2026-10-06)
          layout: { 'text-field': ['format', ['get', 'name'], { 'text-font': ['literal', bold] }, '\n', {}, ['get', 'sub'], { 'font-scale': 0.85, 'text-font': ['literal', ['Noto Sans Regular']] }],
            'text-font': bold, 'text-size': 12, 'text-line-height': 1.25,
            'text-variable-anchor': ['left', 'right', 'top', 'bottom', 'top-left', 'bottom-left', 'top-right', 'bottom-right'], 'text-radial-offset': 0.9,
            'text-justify': 'auto', 'text-padding': 3, 'symbol-sort-key': ['-', ['get', 'requests']] },
          paint: { 'text-color': c.fg, 'text-halo-color': c.halo, 'text-halo-width': 1.6 } },
        { id: 'lbl-srv', type: 'symbol', source: 'srv', minzoom: rich ? 5 : 0,
          layout: { 'text-field': ['get', 'name'], 'text-font': bold, 'text-size': 11, 'text-anchor': 'right', 'text-justify': 'right', 'text-offset': [-1, 0],
            'text-allow-overlap': true },   // always shown, and other labels avoid it
          paint: { 'text-color': c.server, 'text-halo-color': c.halo, 'text-halo-width': 1.6 } },
      ],
    };
  }

  // Countries of the points: total, busiest place (where the label points), and whether all of it is outside the chosen one
  function countryTotals(pts) {
    const m = new Map();
    for (const p of pts) {
      if (!p.cc) continue;
      const c = m.get(p.cc) || { cc: p.cc, n: 0, top: 0, lon: p.lon, lat: p.lat, dim: true };
      c.n += p.requests;
      if (p.requests > c.top) Object.assign(c, { top: p.requests, lon: p.lon, lat: p.lat });
      if (!p.dim) c.dim = false;
      m.set(p.cc, c);
    }
    return [...m.values()].sort((a, b) => b.n - a.n || a.cc.localeCompare(b.cc));
  }
  let tinted = '';
  function tint(all) {
    if (!map?.getLayer('tint')) return;
    const max = Math.max(1, ...all.map((c) => c.n));
    const match = (value) => (all.length ? ['match', ['get', 'cc'], ...all.flatMap((c) => [c.cc, value(c)]), 0] : 0);
    // only countries with requests are drawn: an outline at opacity 0 would still cost its share of every frame
    const codes = all.map((c) => c.cc).sort();
    if (codes.join() !== tinted) { tinted = codes.join(); for (const id of ['tint', 'tint-line']) map.setFilter(id, onlyCC(codes)); }
    map.setPaintProperty('tint', 'fill-opacity', match((c) => (c.dim ? 0.1 : 0.16 + 0.44 * Math.sqrt(c.n / max))));
    map.setPaintProperty('tint-line', 'line-opacity', match((c) => (c.dim ? 0.2 : 0.55)));
  }

  // Flag labels: HTML markers of MapLibre on the busiest countries, never over each other or a map button, hidden behind the globe
  const pins = new Map();   // cc -> {marker, el, line, off, lon, lat, n}
  // the country shapes (the tint) are the largest map file: asked for once the map is usable and on screen
  let asked = false;
  function askShapes() {
    if (asked || !seen || !ready || !rich) return;
    asked = true;
    setTimeout(() => loadShapes().then((shapes) => map?.getSource('countries')?.setData(shapes)), 0);
  }
  let leads = null;
  function pin(c) {
    const el = document.createElement('button');
    el.type = 'button'; el.className = 'pin';
    el.innerHTML = '<span class="pf"><img alt="" width="20" height="15"></span><span class="pn"></span>';
    const img = el.querySelector('img');
    img.onerror = () => (img.style.visibility = 'hidden');
    img.src = `/flags/${c.cc.toLowerCase()}.svg`;
    el.addEventListener('click', (e) => { e.stopPropagation(); held = false; onselect?.(c.cc === country ? null : c.cc); });
    for (const [on, off] of [['pointerenter', 'pointerleave'], ['focus', 'blur']]) { el.addEventListener(on, () => (held = true)); el.addEventListener(off, () => (held = false)); }
    const line = document.createElementNS('http://www.w3.org/2000/svg', 'line');
    leads.appendChild(line);
    const marker = new ml.Marker({ element: el, anchor: 'center', offset: OFFSETS[0], opacityWhenCovered: '0' }).setLngLat([c.lon, c.lat]).addTo(map);
    return { marker, el, line, off: OFFSETS[0] };
  }
  function syncPins() {
    if (!map || !ready || !rich) return;
    const all = countryTotals(points);
    tint(all);
    const show = all.filter((c) => c.n > 0).slice(0, PINS);
    const chosen = country && all.find((c) => c.cc === country);
    if (chosen && !show.includes(chosen)) show[show.length - 1] = chosen;
    for (const [cc, p] of pins) if (!show.some((c) => c.cc === cc)) { p.marker.remove(); p.line.remove(); pins.delete(cc); }
    for (const c of show) {
      const p = pins.get(c.cc) || pin(c);
      pins.set(c.cc, p);
      Object.assign(p, { lon: c.lon, lat: c.lat, n: c.n });
      p.marker.setLngLat([c.lon, c.lat]);
      p.el.querySelector('.pn').textContent = compactNum(c.n, $lang);
      p.el.setAttribute('aria-label', $t(c.n === 1 ? 'map.label_one' : 'map.label_many', { country: $countryName(c.cc), n: num(c.n, $lang) }));
      p.el.setAttribute('aria-pressed', String(c.cc === country));
      p.el.classList.toggle('dim', !!country && c.cc !== country);
      p.el.style.borderColor = c.cc === country ? `var(--${tone === 'err' ? 'err' : 'accent'})` : '';
    }
    measure();
  }
  // Everything placing the labels needs from the page's layout, so that a map render (every step of the rotation) reads none
  const size = { W: 0, H: 0, taken: [] };
  function measure() {
    if (!map) return;
    size.W = box.clientWidth; size.H = box.clientHeight;
    const base = box.getBoundingClientRect(), scale = base.width / (size.W || 1) || 1;
    size.taken = [...wrap.querySelectorAll('.ctl .mb, .rot, .attr')].map((e) => e.getBoundingClientRect()).filter((r) => r.width)
      .map((r) => [(r.left - base.left) / scale, (r.top - base.top) / scale, (r.right - base.left) / scale, (r.bottom - base.top) / scale]);
    for (const p of pins.values()) p.half = p.el.offsetWidth / 2;
    place_pins();
  }
  // on the camera's side of the globe: the horizon of a perspective view is where cos(angle from the centre) = R / (R + d)
  const inFront = (lon, lat) => {
    const c = map.getCenter(), R = globeRadius();
    return Math.sin(c.lat * RAD) * Math.sin(lat * RAD) + Math.cos(c.lat * RAD) * Math.cos(lat * RAD) * Math.cos((lon - c.lng) * RAD) > R / (R + camera()) + 0.03;
  };
  function place_pins() {
    if (!map || !pins.size) return;
    const { W, H } = size;
    const taken = [...size.taken];
    if (server) { const s = map.project([server.lon, server.lat]); taken.push([s.x - 9, s.y - 9, s.x + 9, s.y + 9]); }
    const free = (x0, y0, x1, y1) => x0 >= 4 && x1 <= W - 4 && y0 >= 4 && y1 <= H - 4 && !taken.some((u) => x1 + 4 > u[0] && x0 - 4 < u[2] && y1 + 4 > u[1] && y0 - 4 < u[3]);
    const order = [...pins].sort((a, b) => (b[0] === country) - (a[0] === country) || b[1].n - a[1].n);
    for (const [, p] of order) {
      const at = map.project([p.lon, p.lat]), half = p.half || 0;
      let off = null;
      if ((!globe || inFront(p.lon, p.lat)) && at.x >= 0 && at.x <= W && at.y >= 0 && at.y <= H)
        off = [p.off, ...OFFSETS].find(([dx, dy]) => free(at.x + dx - half, at.y + dy - 14, at.x + dx + half, at.y + dy + 14)) || null;
      if (!!off !== p.shown) { p.shown = !!off; p.el.style.visibility = off ? 'visible' : 'hidden'; p.line.style.display = off ? '' : 'none'; }
      if (!off) continue;
      if (off !== p.off) { p.off = off; p.marker.setOffset(off); }
      taken.push([at.x + off[0] - half, at.y + off[1] - 14, at.x + off[0] + half, at.y + off[1] + 14]);
      for (const [k, v] of [['x1', at.x], ['y1', at.y], ['x2', at.x + off[0]], ['y2', at.y + off[1]]]) p.line.setAttribute(k, v.toFixed(1));
    }
  }
  // The globe is seen in perspective: MapLibre's camera (field of view 36.87°) stands 1.5 map heights away, so a sphere of
  // radius R (512·2^zoom / 2π·cos(latitude) pixels) shows with the radius d·R/√(d² + 2dR).
  const camera = () => 1.5 * (size.H || box.clientHeight);
  const seenRadius = (R, d) => (d * R) / Math.sqrt(d * d + 2 * d * R);
  const globeRadius = () => (512 * 2 ** map.getZoom()) / (2 * Math.PI * Math.cos(map.getCenter().lat * RAD));
  /** The outline of the globe (the map has no edge of its own). */
  function outline() {
    if (!map || !globe) return (ring = null);
    const r = seenRadius(globeRadius(), camera());
    ring = r < Math.hypot(size.W, size.H) ? r : null;
  }

  // Views: the presets; the globe's World view shows the whole sphere, centred towards the server's side of the world
  function view() {
    const w = box.clientWidth, h = box.clientHeight;
    if (globe && preset === 'world' && w && h) {
      const a = 0.45 * Math.min(w, h), d = camera(), R = (a * a + a * Math.sqrt(a * a + d * d)) / d;   // the sphere fills 90 % of the shorter side
      return { center: [w < 600 ? 98 : 78, GLOBE_LAT], zoom: Math.log2((R * 2 * Math.PI * Math.cos(GLOBE_LAT * RAD)) / 512) };
    }
    return null;
  }
  function fit(duration = 400) {
    if (!map || !box.clientWidth || !box.clientHeight) return;   // hidden (printing): no size to fit into
    userMoved = false;
    const v = view();
    if (v) map.easeTo({ ...v, duration }); else map.fitBounds(PRESETS[preset], { padding: 12, duration });
  }

  // MapLibre UI text (bilingual)
  const uiText = (l) => ({
    'CooperativeGesturesHandler.WindowsHelpText': l === 'en' ? 'Hold Ctrl and scroll to zoom the map' : 'Tahan Ctrl lalu gulir untuk memperbesar peta',
    'CooperativeGesturesHandler.MacHelpText': l === 'en' ? 'Hold ⌘ and scroll to zoom the map' : 'Tahan ⌘ lalu gulir untuk memperbesar peta',
    'CooperativeGesturesHandler.MobileHelpText': l === 'en' ? 'Use two fingers to move the map' : 'Gunakan dua jari untuk menggeser peta',
    'Map.Title': label,
  });

  onMount(() => {
    let alive = true, offTheme, offLang;
    (async () => {
      try {
        // MapLibre 6 runs its worker from a separate file: Vite copies it as an asset (?url) and MapLibre is told where it is
        const [[mod, , worker], L] = await Promise.all([loadLibrary(), loadLabels()]);
        if (!alive) return;
        ml = mod.default ?? mod;   // MapLibre 6 has named exports only (5.x: a default export)
        ml.setWorkerUrl?.(worker.default);
        const l = $lang, LF = labelFC(L);
        const d = features(points, globe);
        map = new ml.Map({
          container: box, style: style(LF, d, colors(), l), ...(view() || { bounds: PRESETS[preset], fitBoundsOptions: { padding: 12 } }),
          maxZoom: 10, minZoom: 0.5, renderWorldCopies: false, dragRotate: false, pitchWithRotate: false, touchPitch: false,
          cooperativeGestures: true, attributionControl: false, locale: uiText(l), maxPitch: 0,
          pixelRatio: Math.min(window.devicePixelRatio || 1, 2),
        });
        box.__map = map;   // read by test tools (browser test scripts): position, zoom, drawn features
        map.touchZoomRotate.disableRotation();
        map.keyboard.disableRotation();
        map.getCanvas().setAttribute('aria-label', label);
        wrap.__snapshot = snapshot;   // the PDF summary of the Command Center (Stage 24)
        map.on('load', () => {
          ready = true;
          anim = new FlowAnimator(map, box);
          anim.onslow = () => (flowSlow = true);
          const c = colors();
          anim.setColors(c.accent, c.server); anim.setLive(live); anim.setPlaying(playing); anim.setData(points, server, globe);
          box.__flow = anim;   // read by test tools (like __map)
          if (!pub) {
            leads = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
            leads.setAttribute('class', 'leads'); leads.setAttribute('aria-hidden', 'true');
            anim.canvas.after(leads);
            askShapes();
            map.on('render', () => { place_pins(); outline(); });
            syncPins(); measure(); outline();
            document.fonts?.ready.then(() => map && measure());
          }
        });
        map.on('error', (e) => { if (/WebGL/i.test(String(e?.error?.message))) failed = true; });
        map.on('movestart', (e) => { if (!e.spin) tip = null; });
        for (const id of ['dragstart', 'zoomstart']) map.on(id, (e) => { if (e.originalEvent) userMoved = true; });
        map.on('resize', () => { if (!pub) measure(); if (!userMoved && !country) fit(0); });
        for (const id of ['points', 'clusters', 'server']) {
          map.on('mouseenter', id, () => (map.getCanvas().style.cursor = 'pointer'));
          map.on('mouseleave', id, () => { map.getCanvas().style.cursor = ''; if (!tip?.sticky) tip = null; });
          map.on('mousemove', id, (e) => show(id, e.features[0], e.point, false));
          map.on('click', id, (e) => { e.preventDefault(); clickOn(id, e.features[0], e.point); });
        }
        map.on('click', (e) => { if (!e.defaultPrevented) tip = null; });
        // theme & language: change paint/text in place (position and zoom kept)
        let firstT = true, firstL = true;
        offTheme = theme.subscribe(() => { if (firstT) return (firstT = false); tick().then(repaint); });
        offLang = lang.subscribe((nl) => { if (firstL) return (firstL = false); relabel(nl); });
      } catch (e) { failed = true; }
    })();
    const onPulse = (e) => anim?.pulse(e.detail || {});
    window.addEventListener('monishield:map-pulse', onPulse);
    const down = () => (held = true), up = () => (held = false);
    box.addEventListener('pointerdown', down, true);
    window.addEventListener('pointerup', up); window.addEventListener('pointercancel', up);
    const io = new IntersectionObserver(([e]) => { seen = e.isIntersecting; askShapes(); });
    io.observe(box);
    return () => {
      alive = false; offTheme?.(); offLang?.(); window.removeEventListener('monishield:map-pulse', onPulse);
      window.removeEventListener('pointerup', up); window.removeEventListener('pointercancel', up); io.disconnect();
      cancelPending();
      for (const p of pins.values()) p.marker.remove();
      pins.clear(); anim?.destroy(); anim = null; map?.remove(); map = null;
      delete box.__map; delete box.__flow; delete wrap.__snapshot;
    };
  });

  // Data changes (filter, module): the page answers in this frame (pressed state, "Showing …", lists), the map follows right
  // after it was painted; only the sources whose content changed get new data, and the camera is not touched.
  let shown = {}, frameId = 0, timerId = 0, painted = null;
  function cancelPending() { cancelAnimationFrame(frameId); clearTimeout(timerId); }
  function afterPaint(fn) {
    cancelPending();
    frameId = requestAnimationFrame(() => (timerId = setTimeout(fn, 0)));
  }
  function applyData() {
    if (!map) return;
    if (painted !== tone) { if (painted !== null) repaint(); painted = tone; }
    const onGlobe = globe, d = features(points, onGlobe);
    const set = (id, data) => {
      const key = JSON.stringify(data);
      if (shown[id] === key) return false;
      shown[id] = key; map.getSource(id)?.setData(data);
      return true;
    };
    set('loc', d.loc); set('top', d.top); set('srv', srvFC());
    if (set('arcs', d.arcs)) anim?.setData(points, server, onGlobe);   // the particles follow the arcs
    if (rich) map.setPaintProperty('points', 'circle-radius', pointPaint(colors(), d.max)['circle-radius']);
    map.setPaintProperty('clusters', 'circle-radius', ['interpolate', ['linear'], ['sqrt', ['get', 'requests']], 0, 12, Math.sqrt(Math.max(d.max * 4, 1)), 22]);
    syncPins();
  }
  $effect(() => {
    void [points, server, globe, tone];
    if (!ready) return;
    tip = null;
    untrack(() => afterPaint(applyData));
  });
  $effect(() => { const l = live; anim?.setLive(l); });
  // the flag labels (and the tint) change with the data above; a chosen country, the tone or the language only change these
  $effect(() => { void [country, tone, $lang]; if (ready) untrack(() => afterPaint(applyData)); });
  $effect(() => { void [globe, spinning, $lang]; if (ready && rich) tick().then(measure); });
  // preset from the Indonesia | World buttons
  let lastPreset = null;
  $effect(() => { const p = preset; if (ready && map && lastPreset !== null && p !== lastPreset) untrack(fit); lastPreset = p; });
  // 2D | 3D
  let lastGlobe = null;
  $effect(() => {
    const g = globe;
    if (ready && map && lastGlobe !== null && g !== lastGlobe) untrack(() => {
      map.setProjection({ type: g ? 'globe' : 'mercator' });
      map.setLayoutProperty('grat', 'visibility', g ? 'visible' : 'none');
      outline(); fit(0);
    });
    lastGlobe = g;
  });
  // a chosen country: the globe turns to it
  let lastCountry = null;
  $effect(() => {
    const cc = country, on = ready;
    if (!on || cc === lastCountry) return;
    lastCountry = cc;
    untrack(() => {
      if (!globe) return;
      const c = cc && countryTotals(points).find((x) => x.cc === cc);
      if (c) map.easeTo({ center: [c.lon, Math.max(-35, Math.min(40, c.lat))], duration: 600 });
      else if (preset === 'world') map.easeTo({ center: [map.getCenter().lng, GLOBE_LAT], duration: 600 });
    });
  });
  // the slow rotation of the globe, at most 30 steps a second: not while held, a tooltip, popover, dialog or menu is open,
  // the user scrolls, zooms or types, the map is off screen or the tab hidden. A device that cannot keep up stops it.
  $effect(() => {
    if (!ready || !spinning) return;
    let raf = 0, last = performance.now();
    const user = userActivity(), who = {};
    setTurning(who, true);
    spinGuard.pause();
    const turn = (now) => {
      raf = requestAnimationFrame(turn);
      if (held || tip || !seen || document.hidden || !map || user.busy(now) || map.isMoving() || map.isZooming() || overlayOpen()) { spinGuard.pause(); last = now; return; }
      if (spinGuard.sample(now) && !spinGuard.rate) { slow = true; return; }
      if (!due(now, last, spinGuard.rate)) return;
      const dt = Math.min(now - last, 100);
      last = now;
      const c = map.getCenter();
      map.jumpTo({ center: [c.lng - (SPIN * dt) / 1000, c.lat] }, { spin: true });
    };
    raf = requestAnimationFrame(turn);
    return () => { cancelAnimationFrame(raf); user.stop(); setTurning(who, false); };
  });
  function toggleSpin() {
    if (spinning) { wantSpin = false; return; }
    wantSpin = true; spinGuard.force(); slow = false;   // the user's own choice wins over the frame guard
    if (country) onselect?.(null);
    preset = 'world';
  }

  function repaint() {
    if (!map) return;
    const c = colors();
    anim?.setColors(c.accent, c.server);
    const set = (id, k, v) => map.getLayer(id) && map.setPaintProperty(id, k, v);
    set('sea', 'background-color', c.sea); set('land', 'fill-color', c.land); set('coast', 'line-color', c.coast); set('borders', 'line-color', c.coast);
    set('prov', 'line-color', c.coast); set('arcs', 'line-gradient', arcGradient(c.accent));
    set('clusters', 'circle-color', c.accent); set('clusters', 'circle-stroke-color', c.accent);
    set('points', 'circle-color', c.accent); set('points', 'circle-stroke-color', c.accent); set('server', 'circle-color', c.server); set('server', 'circle-stroke-color', c.halo);
    set('grat', 'line-color', c.coast); set('tint', 'fill-color', c.accent); set('tint-line', 'line-color', c.accent);
    for (const id of ['lbl-kab', 'lbl-prov', 'lbl-country-small', 'lbl-country']) { set(id, 'text-color', c.muted); set(id, 'text-halo-color', c.halo); }
    for (const id of ['lbl-loc', 'lbl-top']) { set(id, 'text-color', c.fg); set(id, 'text-halo-color', c.halo); }
    set('lbl-srv', 'text-color', c.server); set('lbl-srv', 'text-halo-color', c.halo);
  }
  function relabel(l) {
    if (!map) return;
    for (const id of ['lbl-country', 'lbl-country-small']) map.getLayer(id) && map.setLayoutProperty(id, 'text-field', ['get', l === 'en' ? 'en' : 'id']);
    // cooperative gesture text is read by MapLibre when enabled: rewrite it then enable again (map._locale = MapLibre UI dictionary)
    Object.assign(map._locale, uiText(l));
    map.cooperativeGestures.disable(); map.cooperativeGestures.enable();
    map.getCanvas().setAttribute('aria-label', label);
    tip = null;
  }

  // Tooltip
  async function show(kind, f, pt, sticky) {
    if (tip?.sticky && !sticky) return;
    if (kind === 'server') return (tip = { kind, x: pt.x, y: pt.y, sticky });
    if (kind === 'points') return (tip = { kind, x: pt.x, y: pt.y, p: points[f.properties.i], sticky });
    const src = map.getSource('loc');
    const leaves = await src.getClusterLeaves(f.properties.cluster_id, 10000, 0);
    const ps = leaves.map((x) => points[x.properties.i]).filter(Boolean).sort((a, b) => b.requests - a.requests);
    tip = { kind, x: pt.x, y: pt.y, sticky, n: ps.length, ips: ps.reduce((a, p) => a + p.ips, 0), req: ps.reduce((a, p) => a + p.requests, 0), top: ps.slice(0, 3) };
  }
  async function clickOn(kind, f, pt) {
    if (kind === 'clusters') {
      const z = await map.getSource('loc').getClusterExpansionZoom(f.properties.cluster_id);
      map.easeTo({ center: f.geometry.coordinates, zoom: Math.min(z, 10) });
      return;
    }
    show(kind, f, pt, true);
  }
  function onkey(e) {
    if (e.key === 'Escape') { tip = null; }
    else if (e.key === '0') { e.preventDefault(); fit(); }
  }
  const zoom = (d) => { userMoved = true; map?.easeTo({ zoom: map.getZoom() + d, duration: 250 }); };
  async function toggleFull() { full = !full; await tick(); map?.resize(); if (!full) wrap?.scrollIntoView({ block: 'nearest' }); }
  const mods = (p) => Object.entries(p.modules || {}).sort((a, b) => b[1] - a[1]);
</script>

<svelte:window onkeydown={(e) => full && e.key === 'Escape' && toggleFull()} />

<div class="mapwrap" class:compact class:tall class:full class:rich class:globe bind:this={wrap}>
  <!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
  <div class="map" bind:this={box} role="application" aria-label={label} onkeydown={onkey}></div>
  {#if ring}<div class="ring" aria-hidden="true" style="width:{2 * ring}px;height:{2 * ring}px;border-color:color-mix(in srgb, var(--{tone === 'err' ? 'err' : 'accent'}) 55%, transparent)"></div>{/if}
  {#if failed}<p class="fail muted">{$t('map.no_webgl')}</p>{/if}
  <div class="ctl">
    <button type="button" class="mb" aria-label={$t('map.zoom_in')} title={$t('map.zoom_in')} onclick={() => zoom(1)}>{#if pub}+{:else}<Icon name="plus" />{/if}</button>
    <button type="button" class="mb" aria-label={$t('map.zoom_out')} title={$t('map.zoom_out')} onclick={() => zoom(-1)}>{#if pub}−{:else}<Icon name="minus" />{/if}</button>
    <button type="button" class="mb" aria-label={$t('map.reset')} title={$t('map.reset')} onclick={() => fit()}>{#if pub}⤢{:else}<Icon name="reset" />{/if}</button>
    <button type="button" class="mb" aria-pressed={moving} aria-label={$t(moving ? 'map.anim_pause' : 'map.anim_play')} title={$t(moving ? 'map.anim_pause' : 'map.anim_play')}
      onclick={togglePlay}>
      <svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true">{#if moving}<rect x="3.5" y="2.5" width="3" height="11" rx="1" fill="currentColor" /><rect x="9.5" y="2.5" width="3" height="11" rx="1" fill="currentColor" />{:else}<path d="M4.5 2.8v10.4a.6.6 0 0 0 .9.5l8.2-5.2a.6.6 0 0 0 0-1L5.4 2.3a.6.6 0 0 0-.9.5Z" fill="currentColor" />{/if}</svg></button>
    <button type="button" class="mb fs" aria-pressed={full} aria-label={$t(full ? 'map.exit_full' : 'map.full')} title={$t(full ? 'map.exit_full' : 'map.full')} onclick={toggleFull}>{#if pub}{full ? '×' : '⛶'}{:else}<Icon name={full ? 'close' : 'expand'} />{/if}</button>
  </div>
  {#if globe}
    <button type="button" class="rot" aria-pressed={spinning} onclick={toggleSpin}><Icon name={spinning ? 'pause' : 'play'} />{$t(spinning ? 'map.spin_stop' : 'map.spin_start')}</button>
  {/if}
  {#if tip}
    <div class="tip" class:flipx={tip.x > (wrap?.clientWidth ?? 0) - 340} class:flipy={tip.y > (wrap?.clientHeight ?? 0) - 170}
      role="dialog" aria-label={$t('map.details')} style="left:{tip.x}px;top:{tip.y}px">
      {#if tip.kind === 'server'}
        <b>{$t('map.server')}</b>{#if server.ip} <code>{server.ip}</code>{/if}<div class="muted">{[server.city, $countryName(server.cc)].filter(Boolean).join(', ')}</div>
      {:else if tip.kind === 'points'}
        <b>{place(tip.p, $lang)}</b>
        <div>{plain ? $t(tip.p.requests === 1 ? 'map.tip_req_one' : 'map.tip_req', { n: num(tip.p.requests, $lang) }) : $t('map.tip_line', { ips: num(tip.p.ips, $lang), n: num(tip.p.requests, $lang) })}</div>
        {#each countsOnly ? [] : mods(tip.p) as [m, n], i}<div class="mod"><span class="sys">{i === 0 ? '→ ' : '  '}{m}</span> ({num(n, $lang)})</div>{/each}
        {#if onpick}<button type="button" class="btn accent sm" onclick={() => { onpick(tip.p.city || tip.p.region || $countryName(tip.p.cc)); tip = null; }}>{$t('map.see_table')}</button>{/if}
      {:else}
        <b>{plain ? $t('map.cluster_req', { n: num(tip.n, $lang), req: num(tip.req, $lang) }) : $t('map.cluster_line', { n: num(tip.n, $lang), ips: num(tip.ips, $lang), req: num(tip.req, $lang) })}</b>
        {#each tip.top as p}<div class="mod">{shortName(p)} ({num(p.requests, $lang)})</div>{/each}
        <div class="muted">{$t('map.cluster_hint')}</div>
      {/if}
    </div>
  {/if}
  <div class="attr">{$t('map.attr_pre')} <a href="https://www.maxmind.com" target="_blank" rel="noreferrer">MaxMind</a> · <a href="https://www.geonames.org" target="_blank" rel="noreferrer">GeoNames</a> · Natural Earth</div>
</div>

<style>
  .mapwrap { position: relative; width: 100%; aspect-ratio: 2.4 / 1; border-radius: 12px; overflow: hidden; border: 1px solid var(--line); background: var(--card2); }
  .map { position: absolute; inset: 0; }
  .map :global(canvas:focus-visible) { outline: 2px solid var(--focus); outline-offset: -2px; }
  .ctl { position: absolute; top: 10px; right: 10px; display: flex; flex-direction: column; gap: 6px; z-index: 2; }
  .mb {
    width: 34px; height: 34px; border-radius: 10px; border: 1px solid var(--line-strong); background: var(--card); color: var(--fg);
    font-size: 1.05rem; cursor: pointer; display: grid; place-items: center; box-shadow: var(--glow);
  }
  .mb:hover { background: var(--nav-hover); }
  .fs { display: none; }
  .attr {
    position: absolute; right: 0; bottom: 0; z-index: 2; font-size: 0.75rem; padding: 3px 8px; border-top-left-radius: 8px;
    background: color-mix(in srgb, var(--card) 88%, transparent); color: var(--muted);
  }
  .attr a { color: inherit; }
  .tip {
    position: absolute; z-index: 3; transform: translate(12px, 12px); max-width: min(320px, calc(100% - 24px)); pointer-events: auto;
    background: var(--tooltip-bg); color: #e2ecf3; border: 1px solid var(--tooltip-line); border-radius: 12px; padding: 10px 12px;
    font-size: 0.8125rem; line-height: 1.45; box-shadow: var(--glow);
  }
  .tip.flipx { transform: translate(calc(-100% - 12px), 12px); }
  .tip.flipy { transform: translate(12px, calc(-100% - 12px)); }
  .tip.flipx.flipy { transform: translate(calc(-100% - 12px), calc(-100% - 12px)); }
  .tip .muted { color: #9fb0bf; }
  .tip code { color: #e2ecf3; }
  .mod { white-space: pre; font-size: 0.75rem; }
  .sm { min-height: 32px; margin-top: 8px; padding: 0.3rem 0.8rem; font-size: 0.75rem; }
  .fail { position: absolute; inset: 0; display: grid; place-items: center; padding: 16px; text-align: center; font-size: 0.875rem; }
  .compact { aspect-ratio: 2.4 / 1; }
  .mapwrap.tall { aspect-ratio: auto; min-height: 536px; }   /* fills the row beside the country list */
  /* every map but the home page's: buttons at the bottom like a touch map, attribution out of their way at the top */
  .rich .ctl { top: auto; bottom: 12px; right: 12px; }
  .rich .mb { width: 44px; height: 44px; border-radius: var(--r-ctl); }
  .rich .attr { bottom: auto; right: auto; left: 0; top: 0; border-radius: 0 0 8px 0; }
  .rich.globe { background: var(--bg); }
  .rich.compact { min-height: 360px; }
  .ring { position: absolute; left: 50%; top: 50%; transform: translate(-50%, -50%); border: 1.2px solid; border-radius: 50%; pointer-events: none; }
  .rot {
    position: absolute; left: 12px; bottom: 12px; z-index: 2; display: inline-flex; align-items: center; gap: 8px; height: 44px; padding: 0 14px 0 12px;
    border: 1px solid var(--line-strong); border-radius: var(--r-ctl); background: var(--card); color: var(--fg); font-size: 0.875rem; font-weight: 500; cursor: pointer;
  }
  .rot:hover { background: var(--ctl-hover); }
  .mapwrap :global(.leads) { position: absolute; left: 0; top: 0; width: 100%; height: 100%; pointer-events: none; overflow: hidden; }
  .mapwrap :global(.leads line) { stroke: var(--line-strong); stroke-width: 1; }
  .mapwrap :global(.pin) {
    display: inline-flex; align-items: center; gap: 6px; height: 28px; padding: 0 9px 0 6px; border: 1px solid var(--line-strong); border-radius: 8px;
    background: var(--card); color: var(--fg); box-shadow: var(--glow); font-size: 0.75rem; font-weight: 600; font-variant-numeric: tabular-nums; white-space: nowrap; cursor: pointer;
  }
  .mapwrap :global(.pin .pf) { width: 20px; height: 15px; border-radius: 2px; overflow: hidden; box-shadow: 0 0 0 1px color-mix(in srgb, var(--fg) 18%, transparent); }
  .mapwrap :global(.pin img) { display: block; width: 20px; height: 15px; object-fit: cover; }
  .mapwrap :global(.pin.dim) { color: var(--muted); }
  .mapwrap :global(.pin.dim .pf) { opacity: 0.55; }
  .mapwrap :global(.maplibregl-cooperative-gesture-screen) { font-family: inherit; font-size: 1rem; background: rgba(0, 0, 0, 0.45); }
  @media (max-width: 900px) {
    .mapwrap { aspect-ratio: 4 / 3; min-height: 300px; }
    .mapwrap.tall { aspect-ratio: auto; min-height: 380px; }
    .mb { width: 44px; height: 44px; }
    .fs { display: grid; }
    .mapwrap.full { position: fixed; inset: 0; z-index: 80; aspect-ratio: auto; border-radius: 0; min-height: 0; }
    .rich .rot { font-size: 0.875rem; }
  }
</style>
