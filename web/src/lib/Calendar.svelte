<!-- Calendar popover (stage 65), the same for the header's log day (FolderPicker) and the upload card (DatePicker): month head, a
     grid of days (Monday first, always six rows, other months blank), a grid of months behind the month name, then the caller's
     summary and footer. The caller says what each day and month is; the pure logic is in calendar.js, the placement in popover.js.
     Keyboard (ARIA grid pattern): arrows ±1 day / ±1 week, PageUp/PageDown ±1 month, Home/End start/end of the week,
     Enter/Space chooses. Days that cannot be chosen stay focusable (aria-disabled). Esc is handled by the caller. -->
<script>
  import { onMount, tick } from 'svelte';
  import { lang, t } from '../i18n.js';
  import { locale } from '../format.js';
  import { addMonths, clampDay, monthCells, monthOf, moveDay, shiftMonth } from '../calendar.js';
  import { place } from './popover.js';
  import Icon from './Icon.svelte';

  /** focus: the day the grid is on (its month is shown); selected: the chosen day or ''; min/max: the first and last day whose
   *  months can be shown (null = no bound); day(d) -> {off, mark, label, today}; month(ym) -> {off, text}. */
  let { label, focus = $bindable(), selected = '', min = null, max = null, day, month, onpick, onhover = null, onleave = null,
        placement, summary = null, footer } = $props();

  let view = $state('days'), year = $state(0), root = $state();
  const ym = $derived(monthOf(focus));
  const fmt = (options) => new Intl.DateTimeFormat(locale($lang), { ...options, timeZone: 'UTC' });
  const title = $derived(view === 'months' ? String(year) : fmt({ month: 'long', year: 'numeric' }).format(new Date(`${ym}-01T00:00:00Z`)));
  const weekdays = $derived(Array.from({ length: 7 }, (_, i) => fmt({ weekday: 'short' }).format(new Date(Date.UTC(2024, 0, 1 + i)))));   // 1 Jan 2024 = Monday
  const monthNames = $derived(Array.from({ length: 12 }, (_, i) => fmt({ month: 'short' }).format(new Date(Date.UTC(2024, i, 1)))));
  const cells = $derived(monthCells(ym));
  const weeks = $derived(Array.from({ length: 6 }, (_, w) => cells.slice(w * 7, w * 7 + 7)));
  const noBack = $derived(view === 'months' ? !!min && year <= +min.slice(0, 4) : !!min && ym <= monthOf(min));
  const noFwd = $derived(view === 'months' ? !!max && year >= +max.slice(0, 4) : !!max && ym >= monthOf(max));

  const focusCell = () => root?.querySelector('[data-day][tabindex="0"]')?.focus();
  onMount(focusCell);

  function step(dir) {
    if (dir < 0 ? noBack : noFwd) return;
    if (view === 'months') year += dir;
    else focus = clampDay(addMonths(focus, dir), min, max);
  }
  function switchView() {
    year = +focus.slice(0, 4);
    view = view === 'days' ? 'months' : 'days';
  }
  async function pickMonth(m) {
    focus = clampDay(addMonths(focus, (+m.slice(0, 4) - +ym.slice(0, 4)) * 12 + (+m.slice(5) - +ym.slice(5))), min, max);
    view = 'days';
    await tick(); focusCell();
  }
  async function key(e) {
    const next = moveDay(focus, e.key);
    if (next) {
      e.preventDefault();
      focus = clampDay(next, min, max);
      await tick(); focusCell();
    } else if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      if (!day(focus).off) onpick(focus);
    }
  }
</script>

<div class="cal-pop" data-calendar role="dialog" aria-label={label} tabindex="-1" bind:this={root} use:place={placement}>
  <div class="head">
    <button type="button" class="nav" onclick={() => step(-1)} aria-disabled={noBack}
      aria-label={view === 'months' ? $t('cal.prev_year') : $t('dp.prev')}><Icon name="prev" stroke={2} /></button>
    <button type="button" class="title" onclick={switchView}
      aria-label={view === 'months' ? $t('cal.back_aria', { year }) : $t('cal.month_aria', { month: title })}>
      <span aria-live="polite">{title}</span><span class="chev"><Icon name={view === 'months' ? 'up' : 'down'} size={16} stroke={2} /></span>
    </button>
    <button type="button" class="nav" onclick={() => step(1)} aria-disabled={noFwd}
      aria-label={view === 'months' ? $t('cal.next_year') : $t('dp.next')}><Icon name="next" stroke={2} /></button>
  </div>

  <div class="body">
    {#if view === 'days'}
      <table role="grid" aria-label={title} onkeydown={key}>
        <thead><tr>{#each weekdays as w}<th scope="col" abbr={w}>{w.slice(0, 3)}</th>{/each}</tr></thead>
        <tbody>
          {#each weeks as week}
            <tr>
              {#each week as d}
                {#if d}
                  {@const info = day(d)}
                  <td role="gridcell" aria-selected={d === selected}>
                    <button type="button" class="day" data-day={d} class:off={info.off} class:sel={d === selected} class:today={info.today}
                      tabindex={d === focus ? 0 : -1} aria-disabled={info.off} aria-label={info.label} aria-current={info.today ? 'date' : undefined}
                      onclick={() => { if (!info.off) onpick(d); }} onpointerenter={() => onhover?.(d)} onpointerleave={() => onleave?.()}
                      onfocus={() => { focus = d; onhover?.(d); }} onblur={() => onleave?.()}>
                      <span class="face">{+d.slice(8)}{#if info.mark}<span class="mark {info.mark}" aria-hidden="true"></span>{/if}</span>
                    </button>
                  </td>
                {:else}
                  <td></td>
                {/if}
              {/each}
            </tr>
          {/each}
        </tbody>
      </table>
    {:else}
      <div class="months">
        {#each monthNames as name, i}
          {@const m = `${year}-${String(i + 1).padStart(2, '0')}`}
          {@const info = month(m)}
          <button type="button" data-month={m} class:on={!!selected && m === monthOf(selected)} disabled={info.off} onclick={() => pickMonth(m)}>
            <span class="mn">{name}</span>{#if info.text}<span class="mi">{info.text}</span>{/if}
          </button>
        {/each}
      </div>
    {/if}
  </div>

  {#if summary}{@render summary()}{/if}
  <div class="foot">{@render footer()}</div>
</div>

<style>
  .cal-pop {
    position: absolute; z-index: 40; top: calc(100% + 10px); left: 0; width: 344px; padding: 14px; overflow-y: auto;
    display: flex; flex-direction: column; gap: 10px; text-align: left; cursor: default;
    background: var(--card); border: 1px solid var(--line-strong); border-radius: var(--r-card); box-shadow: var(--pop-shadow);
  }
  .cal-pop:focus { outline: none; }
  .cal-pop > :global(*) { flex: none; }   /* on a low window the popover scrolls; its parts keep their height */
  .head { display: grid; grid-template-columns: var(--touch) minmax(0, 1fr) var(--touch); gap: 6px; align-items: center; }
  .nav, .title { height: var(--touch); padding: 0; background: transparent; color: var(--fg); cursor: pointer; display: flex; align-items: center; justify-content: center; }
  .nav { border: 1px solid var(--line-strong); border-radius: var(--r-ctl); }
  .nav:hover:not([aria-disabled='true']), .title:hover { background: var(--ctl-hover); }
  .nav[aria-disabled='true'] { border-color: var(--line); color: var(--off); cursor: default; }
  .title { gap: 6px; border: 0; border-radius: 10px; font-size: 1rem; font-weight: 600; text-transform: capitalize; }
  .chev { display: inline-flex; color: var(--muted); }
  .body { height: 292px; }
  table { width: 100%; border-collapse: collapse; table-layout: fixed; }
  th { height: 28px; padding: 0; font-size: 0.75rem; font-weight: 500; color: var(--muted); text-align: center; text-transform: capitalize; letter-spacing: 0; background: none; border: 0; }
  td { height: 44px; padding: 0; border: 0; }
  /* the button fills the 44 px cell (touch target); the drawn box is 2 px inside it */
  .day { display: flex; width: 100%; height: 44px; padding: 2px; border: 0; background: transparent; cursor: pointer; }
  .face {
    position: relative; flex: 1; display: flex; align-items: center; justify-content: center; border: 1px solid transparent; border-radius: 10px;
    color: var(--fg); font-size: 0.875rem; font-weight: 500; font-variant-numeric: tabular-nums;
  }
  .day:hover:not(.off):not(.sel) .face { background: var(--ctl-hover); border-color: var(--line-strong); }
  .day.today .face { border-color: var(--accent); color: var(--accent-text); font-weight: 600; }
  .day.sel .face { background: var(--accent); border-color: var(--accent); color: var(--brand-fg); font-weight: 600; }
  .day.off { cursor: default; }
  .day.off .face { color: var(--off); font-weight: 400; }
  .day:focus-visible { outline: none; }
  .day:focus-visible:not([data-quiet]) .face { outline: 2px solid var(--focus); outline-offset: 0; }
  .day.sel:focus-visible:not([data-quiet]) .face { outline-offset: 2px; }
  .mark { position: absolute; left: 50%; bottom: 2px; width: 6px; height: 6px; margin-left: -3px; border-radius: 50%; }
  .mark.incomplete { background: var(--warn); }
  .mark.empty { border: 1.5px solid var(--muted); }
  .sel .mark.incomplete { background: var(--brand-fg); }
  .sel .mark.empty { border-color: var(--brand-fg); }
  .months { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); grid-template-rows: repeat(4, minmax(0, 1fr)); gap: 8px; height: 100%; padding: 4px 0; }
  .months button {
    display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 2px; padding: 0;
    border: 1px solid var(--line); border-radius: var(--r-ctl); background: transparent; color: var(--fg); cursor: pointer;
  }
  .months button:hover:not(:disabled):not(.on) { background: var(--ctl-hover); border-color: var(--line-strong); }
  .months button.on { border-color: var(--accent); background: var(--seg-on); color: var(--accent-text); }
  .months button:disabled { border-color: transparent; color: var(--off); cursor: default; }
  .mn { font-size: 0.9375rem; line-height: 20px; font-weight: 600; text-transform: capitalize; }
  .mi { font-size: 0.75rem; line-height: 16px; }
  .foot { display: flex; justify-content: space-between; align-items: center; gap: 10px; }
  .foot :global(.cal-btn) {
    height: var(--touch); padding: 0 16px; border: 1px solid var(--line-strong); border-radius: var(--r-ctl);
    background: transparent; color: var(--fg); font-size: 0.875rem; font-weight: 600; white-space: nowrap; cursor: pointer;
  }
  .foot :global(.cal-btn:hover:not(:disabled)) { background: var(--ctl-hover); }
  .foot :global(.cal-btn:disabled) { border-color: var(--line); color: var(--off); cursor: default; }
  @media (max-width: 480px) { .cal-pop { top: calc(100% + 8px); } }
  @media (max-width: 360px) { .cal-pop { padding: 14px 8px; } }
</style>
