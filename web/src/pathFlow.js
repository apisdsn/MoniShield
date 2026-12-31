// Command Center, Stage 64: pure logic of the map filter and the Path of a Request (tests/test_path_flow.mjs).
// The server sends `cells` = [[country | null, layer, module, requests], …], the exact counts of the folder; every number
// on the page is a sum of them. null = internal network or unlocated; OTHER = every country outside the listed ones.

export const LAYERS = ['attack', 'limit', 'denied', 'missing', 'error', 'ok'];
export const FINDINGS = LAYERS.slice(0, -1);
export const STRANDS = 36;
export const OTHER = 'XX';
export const LISTED = 8;   // countries of the panel beside the map
export const CHIPS = 4;    // countries at the top of the path
export const SERVICES = 4; // services at its bottom

const sum = (a) => a.reduce((x, y) => x + y, 0);
const byCount = (m) => [...m].sort((a, b) => b[1] - a[1] || String(a[0]).localeCompare(String(b[0]))).map((x) => x[0]);
function group(cells, col, keep = () => true) {
  const m = new Map();
  for (const c of cells) if (keep(c)) m.set(c[col], (m.get(c[col]) || 0) + c[3]);
  return m;
}

/** The busiest countries (all layers, so the order stays when filtering). A chosen country outside them takes the last place. */
export function topCountries(cells, limit, chosen = null) {
  const totals = group(cells, 0, (c) => c[0] !== null);
  const top = byCount(totals).slice(0, limit);
  if (chosen && chosen !== OTHER && !top.includes(chosen)) top.splice(Math.max(0, Math.min(top.length, limit - 1)), 1, chosen);
  return top;
}

/** Does a request's country pass the chosen one? `listed` = the countries that are not "Other". */
export const matches = (cc, chosen, listed) => !chosen || (chosen === OTHER ? cc !== null && !listed.includes(cc) : cc === chosen);

/** Sum of the cells that pass {layer, country}. */
export const total = (cells, { layer = null, country = null, listed = [] } = {}) =>
  sum(cells.filter((c) => (!layer || c[1] === layer) && matches(c[0], country, listed)).map((c) => c[3]));

/** Rows of the country panel for a layer: {rows: [{cc, n}], other: n | null, unlocated: n | null, sum, max, listed}. */
export function countryRows(cells, { layer = null, chosen = null } = {}) {
  const listed = topCountries(cells, LISTED, chosen);
  const inLayer = group(cells, 0, (c) => !layer || c[1] === layer);
  const all = group(cells, 0);
  const rows = listed.map((cc) => ({ cc, n: inLayer.get(cc) || 0 }));
  const rest = (m) => sum([...m].filter(([cc]) => cc !== null && !listed.includes(cc)).map((x) => x[1]));
  const other = rest(all) || chosen === OTHER ? rest(inLayer) : null;
  const unlocated = all.has(null) ? inLayer.get(null) || 0 : null;
  return { rows, other, unlocated, sum: sum([...inLayer.values()]), max: Math.max(0, ...rows.map((r) => r.n)), listed };
}

/** Requests per layer (and in all, and needing a look) of one country choice. */
export function layerCounts(cells, chosen = null, listed = []) {
  const m = group(cells, 1, (c) => matches(c[0], chosen, listed));
  const by = Object.fromEntries(LAYERS.map((l) => [l, m.get(l) || 0]));
  return { by, total: sum(Object.values(by)), findings: sum(FINDINGS.map((l) => by[l])) };
}

/** The boxes at the top of the path: the busiest countries, then everything else. `set` = the countries of a box. */
export function chips(cells, chosen = null) {
  const top = topCountries(cells, CHIPS, chosen === OTHER ? null : chosen);
  const totals = group(cells, 0);
  const out = top.map((cc) => ({ id: cc, n: totals.get(cc) || 0, set: (x) => x === cc }));
  const rest = sum([...totals].filter(([cc]) => !top.includes(cc)).map((x) => x[1]));
  if (rest) out.push({ id: 'REST', n: rest, set: (x) => !top.includes(x) });
  return out;
}

/** The boxes at the bottom: answered requests per service, the busiest services of the folder first, then the rest. */
export function services(cells, chosen = null, listed = []) {
  const top = byCount(group(cells, 2)).slice(0, SERVICES);
  const ok = group(cells, 2, (c) => c[1] === 'ok' && matches(c[0], chosen, listed));
  const out = top.map((m) => ({ id: m, n: ok.get(m) || 0 }));
  const others = [...group(cells, 2).keys()].filter((m) => !top.includes(m));
  if (others.length) out.push({ id: null, n: sum(others.map((m) => ok.get(m) || 0)) });
  return out;
}

/** Split n lines over the sizes: at least one for each size above zero, the sum is n (when there are enough lines). */
export function split(sizes, n) {
  const t = sum(sizes);
  if (!t || n <= 0) return sizes.map(() => 0);
  const out = sizes.map((s) => (s > 0 ? Math.max(1, Math.round((s / t) * n)) : 0));
  const big = () => out.indexOf(Math.max(...out));
  while (sum(out) > n && out[big()] > 1) out[big()]--;
  if (sum(out) < n) out[sizes.indexOf(Math.max(...sizes))] += n - sum(out);
  return out;
}

/** The strands of the drawing. chipSizes: requests per box (0 for a box outside the chosen country); chipLayers[box]: requests
 *  per layer (LAYERS order); serviceSizes: answered requests per service box.
 *  -> [{chip, at, of, layer, service, sAt, sOf}]: the box a line starts at (and its place among the box's lines), the layer it
 *  ends in, and for an answered line the service it goes to. A line that ends in a finding belongs to the box with the most
 *  findings of that layer. */
export function strands(chipSizes, chipLayers, serviceSizes, n = STRANDS) {
  const counts = LAYERS.map((_, i) => sum(chipLayers.map((c, k) => (chipSizes[k] ? c[i] : 0))));
  const perLayer = split(counts, n);
  if (!sum(perLayer)) return [];
  const from = split(chipSizes, n);
  const out = [];
  from.forEach((of, chip) => { for (let at = 0; at < of; at++) out.push({ chip, at, of, layer: null, service: null, sAt: 0, sOf: 0 }); });
  const ok = LAYERS.length - 1;
  for (let li = 0; li < ok; li++) {
    const rank = from.map((_, k) => k).sort((a, b) => chipLayers[b][li] - chipLayers[a][li] || a - b);
    let need = perLayer[li];
    for (const k of rank) for (let i = out.length - 1; i >= 0 && need > 0; i--) if (out[i].chip === k && out[i].layer === null) { out[i].layer = li; need--; }
  }
  for (const s of out) if (s.layer === null) s.layer = ok;
  const toService = split(serviceSizes, out.filter((s) => s.layer === ok).length);
  const order = [];
  toService.forEach((of, service) => { for (let sAt = 0; sAt < of; sAt++) order.push({ service, sAt, sOf: of }); });
  let w = 0;
  for (const s of out) if (s.layer === ok && order[w]) Object.assign(s, order[w++]);
  return out;
}

/** What one line stands for, rounded: the number in the note under the drawing. */
export const perLine = (requests) => (requests >= STRANDS * 10 ? Math.round(requests / STRANDS / 10) * 10 : Math.max(1, Math.round(requests / STRANDS)));
