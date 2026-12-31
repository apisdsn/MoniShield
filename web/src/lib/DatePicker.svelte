<!-- MoniShield-styled date picker (owner request 2026-10-07: the browser's built-in date input is "kurang bagus"), used by the
     upload card. Button holding the formatted date (ID/EN) -> the calendar of the header's log day (lib/Calendar.svelte,
     stage 65): today ringed, dates after `max` cannot be chosen, "Today" and "Clear". Choosing a date or Esc closes it and
     returns the focus to the button. Value = 'YYYY-MM-DD' or ''. -->
<script>
  import { localToday } from '../tz.js';
  import { tick } from 'svelte';
  import { lang, t } from '../i18n.js';
  import { dLabel } from '../format.js';
  import { monthOf } from '../calendar.js';
  import { restoreFocus } from './focus.js';
  import Calendar from './Calendar.svelte';
  import Icon from './Icon.svelte';

  let { value = $bindable(''), id, disabled = false, max = null, onchange = null } = $props();

  const today = $derived(localToday());   // folder date = the site's local date (tz.js)
  const limit = $derived(max ?? today);

  let open = $state(false), focus = $state(''), root = $state(), trigger = $state(), field = $state();

  function show() {
    if (disabled) return;
    focus = value || (today > limit ? limit : today); open = true;
  }
  async function close(back = true) {
    open = false;
    if (back) { await tick(); restoreFocus(trigger); }
  }
  function pick(d) {
    if (d > limit) return;
    value = d; close(); onchange?.(d);
  }
  function clear() { value = ''; close(); onchange?.(''); }
  const day = (d) => ({ off: d > limit, today: d === today, label: dLabel(d, $lang) });
  const month = (ym) => ({ off: ym > monthOf(limit), text: '' });
  function outside(e) { if (open && root && !root.contains(e.target)) close(false); }
  function leaving(e) { if (open && e.relatedTarget && !root.contains(e.relatedTarget)) close(false); }
  function key(e) { if (open && e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(); } }
</script>

<svelte:window onpointerdown={outside} />

<div class="dp" bind:this={root} onkeydown={key} onfocusout={leaving} role="presentation">
  <div class="field" class:on={open} class:dis={disabled} bind:this={field}>
    <button {id} bind:this={trigger} type="button" class="trig" onclick={() => (open ? close() : show())} {disabled}
      aria-haspopup="dialog" aria-expanded={open}>
      <Icon name="calendar" size={17} />
      <span class:muted={!value}>{value ? dLabel(value, $lang) : $t('dp.placeholder')}</span>
    </button>
    {#if value && !disabled}
      <button type="button" class="x" onclick={clear} aria-label={$t('dp.clear')} title={$t('dp.clear')}><Icon name="close" size={16} /></button>
    {/if}
  </div>

  {#if open}
    <Calendar label={$t('dp.dialog')} bind:focus selected={value} max={limit} {day} {month} onpick={pick}
      placement={{ anchor: () => field, align: 'start', fit: false }}>
      {#snippet footer()}
        <button type="button" class="cal-btn" onclick={() => pick(today > limit ? limit : today)}>{$t('dp.today')}</button>
        {#if value}<button type="button" class="cal-btn" onclick={clear}>{$t('dp.clear')}</button>{/if}
      {/snippet}
    </Calendar>
  {/if}
</div>

<style>
  .dp { position: relative; display: inline-block; }
  .field {
    display: flex; align-items: center; min-height: var(--touch); min-width: 190px; border-radius: 12px;
    border: 1px solid var(--line-strong); background: var(--bg2); transition: border-color 0.15s, box-shadow 0.15s;
  }
  .field:hover:not(.dis), .field.on { border-color: var(--accent); }
  .field.on { box-shadow: 0 0 0 3px color-mix(in srgb, var(--accent) 22%, transparent); }
  .field.dis { opacity: 0.55; }
  .trig {
    flex: 1; display: flex; align-items: center; gap: 10px; min-height: calc(var(--touch) - 2px); padding: 0 12px;
    background: none; border: 0; color: var(--fg); font: inherit; font-size: 0.9375rem; cursor: pointer; text-align: left; border-radius: 12px;
  }
  .trig :global(svg) { color: var(--accent-text); }
  .trig:disabled { cursor: not-allowed; }
  .muted { color: var(--muted); }
  .x { display: inline-grid; place-items: center; width: 42px; height: 42px; margin-right: 1px; padding: 0; border-radius: 10px; border: 0; background: none; color: var(--muted); cursor: pointer; }
  .x:hover { background: var(--nav-hover); color: var(--fg); }
  .trig:focus-visible, .x:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
</style>
