<!-- Log day picker of the header (DRD §6.1, stage 65): one 44 px pill with the previous arrow, the date button and the next
     arrow; the button opens a calendar of the days that have logs. The date shown is the day the logs cover (format.js logDay),
     the same for every source; the folder name stays in addresses. The source is the switch next to it, and the log period and
     update time are in the tooltip (`info`). Shortcuts [ ] in App (off while the calendar is open). Disabled in Trends. -->
<script>
  import { tick } from 'svelte';
  import { lang, t } from '../i18n.js';
  import { dLabel, folderOfDay, logDay, num } from '../format.js';
  import { dayState, logIndex, stepDay } from '../calendar.js';
  import { restoreFocus } from './focus.js';
  import Calendar from './Calendar.svelte';
  import Icon from './Icon.svelte';

  let { folders = [], value, info = '', disabled = false, onchange } = $props();

  const index = $derived(logIndex(folders));
  const chosen = $derived(value && index.byDay.has(logDay(value)) ? logDay(value) : '');
  const prev = $derived(chosen ? stepDay(index, chosen, -1) : null);
  const next = $derived(chosen ? stepDay(index, chosen, 1) : null);

  let open = $state(false), focus = $state(''), over = $state(null), root = $state(), trigger = $state(), pill = $state();

  // the day changes while the calendar is open (arrows, browser back): the calendar follows
  $effect(() => { if (chosen) focus = chosen; });
  $effect(() => { if (disabled) open = false; });

  function show() {
    if (disabled || !chosen) return;
    focus = chosen; over = null; open = true;
  }
  async function close(back = true) {
    open = false; over = null;
    if (back) { await tick(); restoreFocus(trigger); }
  }
  const go = (d) => onchange(folderOfDay(d));
  function pick(d) { close(); if (d !== chosen) go(d); }

  const stateOf = (d) => dayState(index.byDay.get(d), d === index.last);
  const lines = (n) => $t(n === 1 ? 'cal.lines_one' : 'cal.lines', { n: num(n, $lang) });
  const requests = (n) => $t(n === 1 ? 'cal.requests_one' : 'cal.requests', { n: num(n, $lang) });
  const corrupt = (n) => $t(n === 1 ? 'cal.corrupt_one' : 'cal.corrupt', { n: num(n, $lang) });
  function day(d) {
    const f = index.byDay.get(d), date = dLabel(d, $lang);
    if (!f) return { off: true, label: `${date}, ${$t('cal.aria_none')}` };
    const s = stateOf(d);
    const parts = [date, s === 'empty' ? $t('cal.aria_empty') : lines(f.lines)];
    if (s === 'incomplete') parts.push($t('cal.aria_incomplete'), corrupt(f.files_corrupt));
    return { off: false, mark: s === 'incomplete' || s === 'empty' ? s : null, label: parts.join(', ') };
  }
  function month(ym) {
    const n = index.months.get(ym);
    return { off: !n, text: n ? $t(n === 1 ? 'cal.days_one' : 'cal.days', { n }) : $t('cal.no_logs') };
  }
  // the summary: the day under the pointer or focus when it has logs, else the chosen day
  const shown = $derived(over && index.byDay.has(over) ? over : chosen);
  const folder = $derived(index.byDay.get(shown));

  function outside(e) { if (open && root && !root.contains(e.target)) close(false); }
  function leaving(e) { if (open && e.relatedTarget && !root.contains(e.relatedTarget)) close(false); }   // Tab out of the calendar
  function key(e) { if (open && e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(); } }
</script>

<svelte:window onpointerdown={outside} />

<div class="fpw" bind:this={root} onkeydown={key} onfocusout={leaving} role="presentation">
  <div class="fp" class:open class:dis={disabled} bind:this={pill} title={disabled ? $t('folder.disabled_trends') : undefined}>
    <button type="button" class="arrow prev" onclick={() => go(prev)} disabled={disabled || !prev}
      aria-label={$t('cal.prev_day')} title={disabled ? undefined : `${$t('cal.prev_day')} ([)`}><Icon name="prev" stroke={2} /></button>
    <button type="button" id="folder-select" class="date" bind:this={trigger} onclick={() => (open ? close() : show())} {disabled}
      aria-haspopup="dialog" aria-expanded={open} aria-label={chosen ? $t('cal.date_aria', { date: dLabel(chosen, $lang) }) : $t('cal.dialog')}
      title={disabled ? undefined : info || undefined}>
      <Icon name="calendar" />
      <span class="val">{chosen ? dLabel(chosen, $lang) : '–'}</span>
    </button>
    <button type="button" class="arrow next" onclick={() => go(next)} disabled={disabled || !next}
      aria-label={$t('cal.next_day')} title={disabled ? undefined : `${$t('cal.next_day')} (])`}><Icon name="next" stroke={2} /></button>
  </div>

  {#if open && focus}
    <Calendar label={$t('cal.dialog')} bind:focus selected={chosen} min={index.first} max={index.last} {day} {month} onpick={pick}
      onhover={(d) => (over = d)} onleave={() => (over = null)}
      placement={{ anchor: () => pill, row: () => pill?.closest('.where'), align: 'center', fit: true }}>
      {#snippet summary()}
        <div class="sum">
          {#if folder}
            {@const s = stateOf(shown)}
            <span class="l1"><b>{dLabel(shown, $lang)}</b><span class="pill {s}">{$t(`cal.state.${s}`)}</span></span>
            <!-- one line: a part that does not fit wraps below it and is hidden -->
            <span class="l2">
              {#if s === 'empty'}
                <span>{$t('cal.empty_text')}</span>
              {:else}
                <span>{lines(folder.lines)}</span>
                {#if folder.requests !== null && folder.requests !== undefined}<span class="more">{requests(folder.requests)}</span>{/if}
                {#if s === 'incomplete'}<span class="more">{corrupt(folder.files_corrupt)}</span>{/if}
              {/if}
            </span>
          {/if}
        </div>
      {/snippet}
      {#snippet footer()}
        <button type="button" class="cal-btn latest" disabled={chosen === index.last} onclick={() => pick(index.last)}>{$t('cal.latest')}</button>
        <span class="total">{$t(index.days.length === 1 ? 'cal.total_one' : 'cal.total', { n: num(index.days.length, $lang) })}</span>
      {/snippet}
    </Calendar>
  {/if}
</div>

<style>
  .fpw { position: relative; display: flex; min-width: 0; }
  /* the same 44 px box as the other header controls; the arrows and the date button sit inside it */
  .fp { flex: 1; display: flex; align-items: center; gap: 2px; min-width: 0; height: var(--touch); padding: 3px; border: 1px solid var(--line-strong); border-radius: var(--r-ctl); background: var(--bg2); }
  .fp.open { border-color: var(--accent); box-shadow: 0 0 0 3px var(--seg-on); }
  button {
    position: relative; height: 100%; display: inline-flex; align-items: center; justify-content: center;
    border: 0; border-radius: calc(var(--r-ctl) - 3px); background: transparent; color: var(--fg); cursor: pointer;
  }
  button::after { content: ''; position: absolute; inset: -4px 0; }   /* the hit area reaches the border: 44 px high */
  .arrow { flex: none; width: 40px; padding: 0; }
  .arrow::after { inset: -4px -2px; }
  .date { flex: 1 1 auto; min-width: 0; gap: 8px; padding: 0 10px; font-size: 0.875rem; font-weight: 600; font-variant-numeric: tabular-nums; white-space: nowrap; }
  .date :global(svg) { color: var(--accent-text); }
  .val { min-width: 94px; text-align: center; }
  button:hover:not(:disabled) { background: var(--ctl-hover); }
  .open .date, .open .date:hover:not(:disabled) { background: var(--seg-on); }
  button:disabled { cursor: not-allowed; color: var(--off); }
  .dis .date, .dis .date :global(svg) { color: var(--muted); }
  /* focus: one ring around the whole pill, the same as on the other header controls */
  button:focus-visible { outline: none; }
  .fp:has(:focus-visible:not([data-quiet])) { outline: 2px solid var(--focus); outline-offset: 2px; }
  .sum { border-top: 1px solid var(--line); padding-top: 12px; height: 55px; display: flex; flex-direction: column; gap: 2px; }
  .l1 { display: flex; justify-content: space-between; align-items: center; gap: 8px; font-size: 0.875rem; line-height: 20px; }
  .l1 b { font-weight: 600; }
  .pill { display: inline-flex; align-items: center; height: 20px; padding: 0 8px; border-radius: 6px; font-size: 0.75rem; font-weight: 600; white-space: nowrap; }
  .pill.latest, .pill.complete { color: var(--accent-text); background: var(--seg-on); }
  .pill.incomplete { color: var(--warn); background: color-mix(in srgb, var(--warn) 13%, var(--card)); }
  .pill.empty { color: var(--muted); background: var(--ctl-hover); }
  .l2 { display: flex; flex-wrap: wrap; height: 20px; overflow: hidden; font-size: 0.8125rem; line-height: 20px; color: var(--muted); font-variant-numeric: tabular-nums; white-space: nowrap; }
  .more::before { content: '·'; padding: 0 0.3em; }
  .total { font-size: 0.8125rem; color: var(--muted); font-variant-numeric: tabular-nums; text-align: right; }
</style>
