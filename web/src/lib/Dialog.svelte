<!-- Modal dialog (DRD §3.11): the browser's built-in <dialog> with showModal(), so content behind it cannot be
     focused (focus trapped inside), Esc closes, and the title becomes the accessible name. Focus returns to the element
     that opened it. Full screen on phones (≤ 560 px). open = $bindable; onclose is called every time it closes.
     wide = up to 860 px (configuration forms with several columns); mid = 640 px (a form of two columns). subtitle = a muted line under the title. -->
<script>
  import { tick } from 'svelte';
  import { t } from '../i18n.js';
  import Icon from './Icon.svelte';
  import { restoreFocus } from './focus.js';
  let { open = $bindable(false), title, onclose = null, returnFocus = null, children, footer = null, wide = false, mid = false, subtitle = null } = $props();   // returnFocus: fallback when the trigger is already gone from the page
  let el = $state(), trigger = null;
  const id = `dlg-${Math.random().toString(36).slice(2, 8)}`;

  $effect(() => {
    if (!el) return;
    if (open && !el.open) {
      trigger = document.activeElement;
      el.showModal();
      tick().then(() => (el.querySelector('[data-autofocus]') || el.querySelector('[autofocus], input:not([disabled]), select, textarea, button:not(.x)') || el).focus());
    } else if (!open && el.open) el.close();
  });
  function closed() {
    open = false;
    onclose?.();
    restoreFocus(trigger?.isConnected ? trigger : returnFocus);
    trigger = null;
  }
</script>

<dialog bind:this={el} class="dlg card" class:wide class:mid aria-labelledby={id} onclose={closed}>
  <header>
    {#if subtitle}<div class="ttl"><h2 {id}>{title}</h2><p class="muted">{subtitle}</p></div>{:else}<h2 {id}>{title}</h2>{/if}
    <button type="button" class="icon-btn x" aria-label={$t('action.close')} title={$t('action.close')} onclick={() => (open = false)}><Icon name="close" size={18} /></button>
  </header>
  <div class="body">{@render children?.()}</div>
  {#if footer}<footer>{@render footer()}</footer>{/if}
</dialog>

<style>
  /* Only the body scrolls: the title and buttons stay in place, and the scrollbar stops short of the rounded corners
     (owner report 2026-10-30: a scrolling dialog cut its own corners). */
  .dlg {
    width: min(520px, calc(100vw - 32px)); max-height: calc(100vh / var(--ui-scale, 1) - 48px); padding: 0; color: var(--fg);
    border: 1px solid var(--line-strong); overflow: hidden;
  }
  .dlg[open] { display: flex; flex-direction: column; }
  .dlg:focus-visible { outline: none; }   /* focus lands on the dialog itself when it has no field: no ring around the whole box */
  .dlg.wide { width: min(860px, calc(100vw - 32px)); }
  .dlg.mid { width: min(640px, calc(100vw - 32px)); }
  .dlg[open] { animation: dlg-in 0.18s ease-out; }
  @keyframes dlg-in { from { opacity: 0; transform: translateY(8px) scale(0.985); } }
  @media (prefers-reduced-motion: reduce) { .dlg[open] { animation: none; } }
  .dlg::backdrop { background: rgba(3, 7, 10, 0.62); }
  header { flex: none; display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 18px 20px 6px; }
  .dlg h2 { font-size: 1.0625rem; font-weight: 600; color: var(--heading); text-transform: none; }   /* title contains the user name: as is */
  .ttl { flex: 1 1 0; min-width: 0; }
  .ttl h2 { overflow-wrap: anywhere; line-height: 1.5; max-height: 6em; overflow-y: auto; }   /* a long address as title: wraps, then scrolls */
  .ttl p { margin: 2px 0 0; font-size: 0.8125rem; }
  .body {
    flex: 1 1 auto; min-height: 0; overflow-y: auto; overscroll-behavior: contain;
    padding: 6px 14px 14px 20px; margin: 0 6px 6px 0;   /* 14 + 6 = the 20 px edge of the header; the bar ends above the corner */
    scrollbar-width: thin; scrollbar-color: var(--line-strong) transparent; scrollbar-gutter: stable;
  }
  .mid .body { scrollbar-gutter: auto; }   /* a form in two columns: its right edge is the one of the buttons below */
  .body::-webkit-scrollbar { width: 8px; }
  .body::-webkit-scrollbar-thumb { background: var(--line-strong); border-radius: 8px; }
  .body::-webkit-scrollbar-track { background: transparent; margin: 4px 0; }
  footer { flex: none; display: flex; gap: 10px; flex-wrap: wrap; padding: 12px 20px 20px; border-top: 1px solid var(--line); }
  @media (max-width: 560px) {
    .dlg, .dlg.wide, .dlg.mid { width: 100vw; max-width: 100vw; height: 100dvh; max-height: 100dvh; margin: 0; border-radius: 0; border: 0; }
  }
</style>
