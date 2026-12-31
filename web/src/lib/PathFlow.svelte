<!-- Path of a Request (Stage 64): where the requests come from, the layer each one ends in, and the services that answer.
     The boxes are real buttons (a layer or a country filters the whole page); the lines between them are drawn on one canvas
     behind them. The still lines are drawn once per layout, theme and filter into a buffer; a frame draws the buffer and the
     moving marks, 30 times a second at most and only while on screen (static when paused, with reduced motion until the user presses play, or on a device
     that cannot keep up, frames.js). All numbers are sums of the `cells` of the server (pathFlow.js). MoniShield only reads logs: nothing here says a
     request was blocked or stopped. -->
<script>
  import { onMount, tick } from 'svelte';
  import { lang, t, countryName } from '../i18n.js';
  import { theme } from '../theme.js';
  import { num, compactNum, share } from '../format.js';
  import { load as loadPref, save as savePref } from '../store.js';
  import { LAYERS, FINDINGS, STRANDS, OTHER, matches, layerCounts, chips as chipsOf, services as servicesOf, strands, perLine } from '../pathFlow.js';
  import { rgba } from './mapFlow.js';
  import { due, frameGuard, globeTurns } from './frames.js';
  import Flag from './Flag.svelte';
  import Icon from './Icon.svelte';

  let { cells, layer = null, chosen = null, listed = [], scheme = 'crs', onfilter } = $props();
  const ICONS = { attack: 'shield', limit: 'clock', denied: 'key', missing: 'search', error: 'alert', ok: 'check' };
  const counts = $derived(layerCounts(cells, chosen, listed));
  const top = $derived(chipsOf(cells, chosen));
  const services = $derived(servicesOf(cells, chosen, listed));
  /** Is the box part of the chosen country? The "Other" box is, when the country is not one of the others. */
  const holds = (c) => !chosen || (chosen === OTHER ? c.id === 'REST' || !listed.includes(c.id) : c.set(chosen));
  const lines = $derived(strands(
    top.map((c) => (holds(c) ? c.n : 0)),
    top.map((c) => LAYERS.map((l) => cells.reduce((a, x) => a + (x[1] === l && c.set(x[0]) && matches(x[0], chosen, listed) ? x[3] : 0), 0))),
    services.map((s) => s.n)));
  const chipName = (c) => (c.id === 'REST' ? $t('map.other') : $countryName(c.id));

  const reduced = typeof matchMedia !== 'undefined' && matchMedia('(prefers-reduced-motion: reduce)').matches;
  const pref = loadPref('path_anim', null);
  let playing = $state(pref === null ? !reduced : pref === '1');   // reduced motion: still until the user presses play, like the map
  let slow = $state(false);   // stands still on a slow device: the button shows "play"
  const moving = $derived(playing && !slow);
  const guard = frameGuard({ windowMs: 4000, warmMs: 3000 });
  function toggle() {
    playing = !moving; savePref('path_anim', playing ? '1' : '0');
    if (playing) guard.force();   // the user's own choice wins over the frame guard
    slow = false;
  }

  let box = $state(), canvas = $state(), width = $state(600);
  const narrow = $derived(width < 500);
  const pc = (n, whole, key) => (narrow ? share(n, whole, $lang) : $t(key, { p: share(n, whole, $lang) }));

  // Drawing
  let time = 0, seen = false, raf = 0, last = 0;
  const bez = (p, s) => {
    const u = 1 - s;
    return [u * u * u * p[0] + 3 * u * u * s * p[2] + 3 * u * s * s * p[4] + s * s * s * p[6], u * u * u * p[1] + 3 * u * u * s * p[3] + 3 * u * s * s * p[5] + s * s * s * p[7]];
  };
  const still = typeof document !== 'undefined' ? document.createElement('canvas') : null;   // the lines that do not move
  let marks = null;   // what moves: {w, h, ratio, accent, err, pieces: [{at(d), phase, length}], dots: [{ex, reach, yc, li, alpha}]}

  /** Reads the boxes' places, draws the still lines into the buffer and notes where the moving marks go. */
  function layout() {
    marks = null;
    if (!canvas || !box || !canvas.clientWidth) return;
    const w = canvas.clientWidth, h = canvas.clientHeight, ratio = window.devicePixelRatio || 1;
    for (const c of [canvas, still]) if (c.width !== Math.round(w * ratio) || c.height !== Math.round(h * ratio)) { c.width = Math.round(w * ratio); c.height = Math.round(h * ratio); }
    const g = still.getContext('2d');
    g.setTransform(ratio, 0, 0, ratio, 0, 0);
    g.clearRect(0, 0, w, h);
    const tops = [...box.querySelectorAll('[data-chip]')], lays = [...box.querySelectorAll('[data-layer]')], svcs = [...box.querySelectorAll('[data-svc]')];
    if (lays.length < LAYERS.length || !lines.length) return paint();
    const style = getComputedStyle(box), accent = style.getPropertyValue('--accent').trim(), err = style.getPropertyValue('--err').trim();
    const strand = rgba(accent, 0.65), faint = rgba(accent, 0.14), pieces = [], dots = [];
    const first = lays[0], bx = first.offsetLeft, bw = first.offsetWidth, gap = Math.min(7, (bw - 40) / (STRANDS - 1)), x0 = bx + bw / 2 - (gap * (STRANDS - 1)) / 2;
    const answered = lays[LAYERS.length - 1], spread = (el, at, of) => el.offsetLeft + el.offsetWidth / 2 + (at - (of - 1) / 2) * Math.min(6, (el.offsetWidth - 16) / Math.max(1, of));
    lines.forEach((s, i) => {
      const chip = tops[s.chip];
      if (!chip) return;
      const cx = spread(chip, s.at, s.of), cy = chip.offsetTop + chip.offsetHeight + 2, x = x0 + i * gap, y1 = first.offsetTop;
      const picked = !layer || layer === LAYERS[s.layer], end = lays[s.layer].offsetTop + 4;
      const curve = [cx, cy, cx, cy + (y1 - cy) * 0.55, x, y1 - (y1 - cy) * 0.55, x, y1];
      g.strokeStyle = picked ? strand : faint; g.lineWidth = 1.5;
      g.beginPath(); g.moveTo(cx, cy); g.bezierCurveTo(curve[2], curve[3], curve[4], curve[5], x, y1); g.lineTo(x, end); g.stroke();
      let tail = null;
      const svc = !narrow && s.service !== null ? svcs[s.service] : null;
      if (svc) {
        const sx = spread(svc, s.sAt, s.sOf), y2 = answered.offsetTop + answered.offsetHeight, y3 = svc.offsetTop - 2;
        tail = [x, y2, x, y2 + (y3 - y2) * 0.55, sx, y3 - (y3 - y2) * 0.55, sx, y3];
        g.beginPath(); g.moveTo(x, y2 - 4); g.lineTo(x, y2); g.bezierCurveTo(tail[2], tail[3], tail[4], tail[5], sx, y3); g.stroke();
      }
      if (!picked || i % 2) return;
      // a short bright piece that travels down the line
      const l1 = y1 - cy + 20, l2 = end - y1, l3 = tail ? 110 : 0;
      const at = (d) => (d < l1 ? bez(curve, d / l1) : d < l1 + l2 ? [x, y1 + d - l1] : tail ? bez(tail, Math.min(1, (d - l1 - l2) / l3)) : [x, end]);
      pieces.push({ at, length: l1 + l2 + l3, phase: i * 131 });
    });
    // exits: lines from a finding layer to a mark whose height follows the layer's share of all findings
    const ex = bx + bw, reach = narrow ? 24 : 74;
    FINDINGS.forEach((id, li) => {
      const n = counts.by[id];
      if (!n) return;
      const el = lays[li], on = !layer || layer === id, yc = el.offsetTop + el.offsetHeight / 2;
      const tall = 10 + 38 * (n / counts.findings), m = Math.max(2, Math.round(tall / 7)), alpha = on ? 1 : 0.22;
      g.strokeStyle = rgba(err, alpha * 0.75); g.lineWidth = 1.5;
      for (let j = 0; j < m; j++) {
        const u = j / (m - 1) - 0.5, ya = yc + u * tall * 0.45, yb = yc + u * (tall - 4);
        g.beginPath(); g.moveTo(ex, ya); g.bezierCurveTo(ex + reach * 0.5, ya, ex + reach * 0.5, yb, ex + reach, yb); g.stroke();
      }
      g.fillStyle = rgba(err, alpha); g.fillRect(ex + reach, yc - tall / 2, 3, tall);
      if (on) dots.push({ ex, reach, yc, li, alpha });
    });
    marks = { ratio, accent, err, pieces, dots };
    paint();
  }
  /** One picture: the buffer and the moving marks. */
  function paint() {
    if (!canvas || !canvas.width) return;
    const g = canvas.getContext('2d');
    g.setTransform(1, 0, 0, 1, 0, 0);
    g.clearRect(0, 0, canvas.width, canvas.height);
    if (still.width && still.height) g.drawImage(still, 0, 0);
    if (!marks) return;
    g.setTransform(marks.ratio, 0, 0, marks.ratio, 0, 0);
    g.strokeStyle = marks.accent; g.lineWidth = 2.6;
    for (const p of marks.pieces) {
      const pos = (time * 95 + p.phase) % (p.length + 160);
      if (pos >= p.length) continue;
      g.beginPath();
      for (let k = 0; k <= 4; k++) { const [px, py] = p.at(Math.max(0, pos - 16 + 4 * k)); if (k) g.lineTo(px, py); else g.moveTo(px, py); }
      g.stroke();
    }
    for (const d of marks.dots) {
      const along = (time * 0.7 + d.li * 0.3) % 1.6;
      if (along >= 1) continue;
      g.fillStyle = rgba(marks.err, d.alpha); g.beginPath(); g.arc(d.ex + d.reach * along, d.yc, 2.6, 0, 7); g.fill();
    }
  }
  function frame(now) {
    raf = 0;
    if (!moving || !seen || document.hidden) return;
    if (globeTurns()) guard.pause();
    else if (guard.sample(now) && !guard.rate) { slow = true; return; }
    if (due(now, last, guard.rate)) {
      time += Math.min(0.1, (now - last) / 1000);
      last = now;
      paint();
    }
    raf = requestAnimationFrame(frame);
  }
  function kick() {
    if (raf || !moving || !seen || document.hidden) return;
    last = performance.now();
    guard.pause();
    raf = requestAnimationFrame(frame);
  }
  const redraw = () => tick().then(layout);
  onMount(() => {
    const ro = new ResizeObserver(() => { width = box.clientWidth; redraw(); });
    ro.observe(box);
    const io = new IntersectionObserver(([e]) => { seen = e.isIntersecting; kick(); });
    io.observe(box);
    const visible = () => kick();
    document.addEventListener('visibilitychange', visible);
    const offTheme = theme.subscribe(redraw);
    document.fonts?.ready.then(redraw);
    return () => { ro.disconnect(); io.disconnect(); document.removeEventListener('visibilitychange', visible); offTheme(); cancelAnimationFrame(raf); raf = 0; };
  });
  $effect(() => { void [lines, counts, layer, narrow, $lang]; redraw(); });
  $effect(() => { if (moving) kick(); });
</script>

<section class="card path" class:narrow aria-labelledby="path-h">
  <header>
    <span class="ttl"><h2 id="path-h">{$t('path.title')}</h2><span class="muted">{$t('path.hint')}</span></span>
    <button type="button" class="icon-btn" aria-label={$t(moving ? 'path.pause' : 'path.play')} title={$t(moving ? 'path.pause' : 'path.play')} onclick={toggle}>
      <Icon name={moving ? 'pause' : 'play'} />
    </button>
  </header>
  <div class="heads">
    <span class="big"><b class="arrive">{num(counts.total, $lang)}</b><span class="muted">{$t(counts.total === 1 ? 'path.arrive_one' : 'path.arrive_many')}</span></span>
    <span class="big end"><b class="findings">{num(counts.findings, $lang)}</b><span class="muted">{$t(counts.findings === 1 ? 'path.look_one' : 'path.look_many', { p: share(counts.findings, counts.total, $lang) })}</span></span>
  </div>
  <div class="draw" bind:this={box}>
    <canvas bind:this={canvas} aria-hidden="true"></canvas>
    <div class="chips" style="grid-template-columns:repeat({Math.max(1, top.length)},minmax(0,1fr))">
      {#each top as c (c.id)}
        {@const on = c.id === 'REST' ? chosen === OTHER || (!!chosen && !listed.includes(chosen) && holds(c)) : chosen === c.id}
        <button type="button" class="chip-c" data-chip={c.id} class:off={chosen && !on} aria-pressed={on} title={chipName(c)}
          aria-label={$t(c.n === 1 ? 'map.label_one' : 'map.label_many', { country: chipName(c), n: num(c.n, $lang) })}
          onclick={() => onfilter({ country: c.id === 'REST' || chosen === c.id ? null : c.id })}>
          <span class="code">{#if c.id !== 'REST'}<Flag cc={c.id} />{c.id}{:else}{$t('path.other')}{/if}</span>
          <b>{compactNum(c.n, $lang)}</b>
        </button>
      {/each}
    </div>
    <div class="layers">
      {#each LAYERS as id (id)}
        {@const n = counts.by[id]}
        {@const ok = id === 'ok'}
        <div class="row">
          <button type="button" class="layer" data-layer={id} class:ok class:zero={!n} class:lead={ok && !layer} aria-pressed={layer === id}
            onclick={() => onfilter({ layer: layer === id ? null : id })}>
            <Icon name={ICONS[id]} size={20} />
            <span class="name"><span class="t">{$t(`path.layer.${id}`)}</span><span class="d">{$t(id === 'attack' && scheme !== 'crs' ? 'path.desc.attack_old' : `path.desc.${id}`)}</span></span>
          </button>
          <span class="val">
            <b class:none={!n}>{num(n, $lang)}</b>
            <span class="muted">{ok ? pc(n, counts.total, 'path.of_requests') : n ? pc(n, counts.findings, 'path.of_findings') : $t(narrow || chosen ? 'path.none' : 'path.none_folder')}</span>
          </span>
        </div>
      {/each}
    </div>
    <ul class="services" style="grid-template-columns:repeat({narrow ? 1 : Math.max(1, services.length)},minmax(0,1fr))">
      {#each services as s (s.id)}
        <li data-svc><span class="muted sys" title={s.id ?? $t('path.other')}>{s.id ?? $t('path.other')}</span><b>{compactNum(s.n, $lang)}</b></li>
      {/each}
    </ul>
  </div>
  <p class="note muted">{#if counts.total}{$t(perLine(counts.total) === 1 ? 'path.note_one' : 'path.note_many', { n: num(perLine(counts.total), $lang) })}{/if} {$t('path.read_only_note')}</p>
</section>

<style>
  .path { display: flex; flex-direction: column; gap: 14px; min-width: 0; margin: 0; }
  header { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; margin: 0; flex-wrap: nowrap; }
  .ttl { display: flex; flex-direction: column; gap: 4px; min-width: 0; }
  h2 { font-size: 0.9375rem; font-weight: 600; color: var(--heading); }
  .ttl .muted { font-size: 0.8125rem; line-height: 18px; }
  .heads { display: flex; justify-content: space-between; gap: 12px; padding-top: 14px; border-top: 1px solid var(--line); }
  .big { display: flex; flex-direction: column; gap: 2px; font-size: 0.8125rem; }
  .big b { font-size: 1.75rem; line-height: 34px; font-weight: 600; font-variant-numeric: tabular-nums; color: var(--fg); }
  .big.end { text-align: right; }
  .big b.findings { color: var(--err); }
  /* a taller column beside the card: the extra height goes evenly into the gaps between the layers, the note stays at the bottom */
  .draw { position: relative; isolation: isolate; display: flex; flex-direction: column; flex: 1 0 auto; }
  canvas { position: absolute; inset: 0; width: 100%; height: 100%; z-index: -1; pointer-events: none; }
  .chips { display: grid; gap: 8px; margin-bottom: 84px; }
  .chip-c {
    min-width: 0; min-height: 52px; padding: 5px 4px; border-radius: 10px; border: 1px solid transparent; background: transparent; color: var(--fg);
    display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 3px; cursor: pointer;
  }
  .chip-c:hover { background: var(--nav-hover); }
  .chip-c[aria-pressed='true'] { border-color: var(--accent); background: var(--seg-on); }
  .chip-c.off { opacity: 0.5; }
  .code { display: inline-flex; align-items: center; gap: 6px; height: 18px; font-size: 0.8125rem; color: var(--muted); white-space: nowrap; }
  .chip-c b { font-size: 0.875rem; line-height: 18px; font-weight: 600; font-variant-numeric: tabular-nums; white-space: nowrap; }
  .layers { display: flex; flex-direction: column; justify-content: space-between; gap: 34px; flex: 1 0 auto; }
  .row { display: grid; grid-template-columns: minmax(0, 1fr) 220px; align-items: center; }
  .layer {
    width: 100%; min-height: 62px; padding: 0 14px; border-radius: 12px; border: 1px solid var(--line); background: var(--card); color: var(--fg);
    display: flex; align-items: center; gap: 12px; text-align: left; cursor: pointer;
  }
  .layer:hover { border-color: var(--line-strong); }
  .layer.zero { background: var(--bg); }
  .layer.lead { border-color: var(--accent); }
  .layer[aria-pressed='true'] { border-color: var(--err); box-shadow: 0 0 0 1px var(--err); }
  .layer.ok[aria-pressed='true'] { border-color: var(--accent); box-shadow: 0 0 0 1px var(--accent); }
  .name { display: flex; flex-direction: column; min-width: 0; }
  .t { font-size: 0.875rem; line-height: 20px; font-weight: 600; }
  .d { font-size: 0.75rem; line-height: 16px; color: var(--muted); }
  .val { display: flex; flex-direction: column; text-align: right; min-width: 0; }
  .val b { font-size: 1.125rem; line-height: 24px; font-weight: 600; font-variant-numeric: tabular-nums; }
  .val b.none { color: var(--muted); }
  .val span { font-size: 0.75rem; line-height: 16px; font-variant-numeric: tabular-nums; }
  .services { display: grid; gap: 8px; margin: 76px 0 0; padding: 0; list-style: none; }
  li { min-width: 0; min-height: 52px; padding: 5px 4px; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 3px; }
  li span { max-width: 100%; font-size: 0.8125rem; line-height: 18px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  li b { font-size: 0.875rem; line-height: 18px; font-weight: 600; font-variant-numeric: tabular-nums; }
  .note { margin: 0; font-size: 0.8125rem; line-height: 19px; }
  /* phone: services as a list, short percentages */
  .narrow .chips { gap: 4px; }
  .narrow .code { gap: 4px; }
  .narrow .row { grid-template-columns: minmax(0, 1fr) 92px; }
  .narrow .layer { padding: 0 10px; gap: 10px; }
  .narrow .services { gap: 0; margin-top: 12px; }
  .narrow li { flex-direction: row; justify-content: space-between; min-height: 40px; padding: 0; border-top: 1px solid var(--row-line); }
</style>
