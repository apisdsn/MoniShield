<!-- User menu (DRD §2.1 U28, stage 71): an avatar button; the panel shows name and role, the language and theme choices, Reload,
     Account Email and Change Password (pop-ups, lib/AccountDialogs.svelte), API documentation, Sign Out, and below them the time
     zone and the last ingest. It is a small dialog, not a menu, because it holds radio groups. Keyboard: Enter/Space/arrows
     open, up/down move from row to row, left/right choose inside a radio group, Esc closes and returns the focus. -->
<script>
  import { tick } from 'svelte';
  import { lang, t } from '../i18n.js';
  import { theme } from '../theme.js';
  import Icon from './Icon.svelte';
  import { openAccount } from './AccountDialogs.svelte';
  import { restoreFocus } from './focus.js';
  let { me, ingest = null, onlogout, onreload } = $props();

  let open = $state(false);
  let root = $state(), btn = $state(), panel = $state();
  const stops = () => [...(panel?.querySelectorAll('.item, [role="radio"][aria-checked="true"]') || [])];   // one per row

  async function toggle(focusLast = false) {
    open = !open;
    if (open) { await tick(); const a = stops(); (focusLast ? a[a.length - 1] : a[0])?.focus(); }
  }
  function close(refocus = true) { open = false; if (refocus) restoreFocus(btn); }
  function onkey(e) {
    const a = stops(), i = a.indexOf(document.activeElement);
    if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(); }
    else if (e.key === 'ArrowDown') { e.preventDefault(); a[(i + 1) % a.length]?.focus(); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); a[(i - 1 + a.length) % a.length]?.focus(); }
    else if (e.key === 'Home') { e.preventDefault(); a[0]?.focus(); }
    else if (e.key === 'End') { e.preventDefault(); a[a.length - 1]?.focus(); }
  }
  async function segKey(e, values, current, set) {
    if (!['ArrowLeft', 'ArrowRight'].includes(e.key)) return;
    e.preventDefault();
    const group = e.currentTarget;
    set(values[(values.indexOf(current) + (e.key === 'ArrowRight' ? 1 : values.length - 1)) % values.length]);
    await tick();
    group.querySelector('[aria-checked="true"]')?.focus();
  }
  function btnKey(e) {
    if (e.key === 'ArrowDown' && !open) { e.preventDefault(); toggle(); }
    else if (e.key === 'ArrowUp' && !open) { e.preventDefault(); toggle(true); }
    else if (e.key === 'Escape' && open) { e.preventDefault(); close(); }
  }
  function outside(e) { if (open && !root?.contains(e.target)) open = false; }
  function leaving(e) { if (open && e.relatedTarget && !root?.contains(e.relatedTarget)) open = false; }   // Tab out of the panel

  const name = $derived(me.display_name || me.username);
  // initials avatar (reference style): no photo, no outside service
  const initials = $derived(name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0].toUpperCase()).join(''));
  const LANGS = [{ id: 'en', name: 'English' }, { id: 'id', name: 'Bahasa Indonesia' }];
  const THEMES = ['light', 'dark'];
  const tone = $derived(ingest?.running ? 'accent' : ingest?.last_status === 'ok' ? 'ok' : ingest?.last_status ? 'err' : '');
</script>

<svelte:window onclick={outside} />

<div class="um" bind:this={root} onfocusout={leaving} role="presentation">
  <button bind:this={btn} type="button" class="who" aria-haspopup="dialog" aria-expanded={open} aria-controls="user-menu"
    aria-label="{$t('menu.label')}: {name}" title="{$t('menu.label')}: {name}" onclick={() => toggle()} onkeydown={btnKey}>
    <span class="av" aria-hidden="true">{initials}</span>
  </button>
  {#if open}
    <div bind:this={panel} id="user-menu" class="menu" role="dialog" tabindex="-1" aria-label={$t('menu.label')} onkeydown={onkey}>
      <div class="me">
        <b>{name}</b>
        <span>{me.username} · {$t(`role.${me.role}`)}</span>
      </div>
      <div class="pick">
        <span id="um-lang">{$t('ui.language')}</span>
        <div role="radiogroup" aria-labelledby="um-lang" tabindex="-1" onkeydown={(e) => segKey(e, LANGS.map((l) => l.id), $lang, (v) => lang.set(v))}>
          {#each LANGS as l (l.id)}
            <button type="button" role="radio" data-v={l.id} aria-checked={$lang === l.id} tabindex={$lang === l.id ? 0 : -1}
              aria-label="{l.id.toUpperCase()}, {l.name}" title={l.name} onclick={() => lang.set(l.id)}><span>{l.id.toUpperCase()}</span></button>
          {/each}
        </div>
      </div>
      <div class="pick">
        <span id="um-theme">{$t('ui.theme')}</span>
        <div role="radiogroup" aria-labelledby="um-theme" tabindex="-1" onkeydown={(e) => segKey(e, THEMES, $theme, (v) => theme.set(v))}>
          {#each THEMES as v (v)}
            <button type="button" role="radio" data-v={v} aria-checked={$theme === v} tabindex={$theme === v ? 0 : -1} onclick={() => theme.set(v)}><span>{$t(`theme.opt_${v}`)}</span></button>
          {/each}
        </div>
      </div>
      <div class="items">
        <button type="button" class="item" onclick={() => { close(); onreload(); }}><Icon name="refresh" size={17} />{$t('action.reload')}</button>
        <button type="button" class="item" onclick={() => { close(); openAccount('email'); }}><Icon name="mail" size={17} />{$t('menu.email')}</button>
        <button type="button" class="item" onclick={() => { close(); openAccount('password'); }}><Icon name="key" size={17} />{$t('menu.password')}</button>
        <a class="item" href="/api/v1/docs" target="_blank" rel="noopener" onclick={() => close(false)}><Icon name="code" size={17} />{$t('menu.api_docs')}</a>
        <button type="button" class="item out" onclick={() => { close(false); onlogout(); }}><Icon name="logout" size={17} />{$t('menu.logout')}</button>
      </div>
      <div class="info">
        <p>{$t('ui.all_wib')}</p>
        {#if ingest}<p><span class="dot {tone}" aria-hidden="true"></span>{ingest.running ? $t('ingest.running') : $t(`ingest.${ingest.last_status || 'none'}`)}</p>{/if}
      </div>
    </div>
  {/if}
</div>

<style>
  .um { position: relative; flex: none; }
  .who { width: var(--touch); height: var(--touch); display: grid; place-items: center; padding: 0; border: 0; border-radius: var(--r-ctl); background: transparent; cursor: pointer; }
  .who:hover { background: var(--nav-hover); }
  .av { width: 28px; height: 28px; border-radius: 50%; display: grid; place-items: center; font-size: 0.75rem; font-weight: 600; color: var(--sheet); background: var(--fg); }
  .menu {
    position: absolute; right: 0; top: calc(100% + 8px); z-index: 50; width: 272px; max-width: calc(100vw - 16px);
    max-height: calc(100vh / var(--ui-scale, 1) - 72px); overflow-y: auto;
    background: var(--sheet); border: 1px solid var(--line); border-radius: 14px; box-shadow: var(--pop-shadow); padding: 8px; text-align: left;
  }
  .me { padding: 4px 10px 10px; display: flex; flex-direction: column; overflow-wrap: anywhere; font-size: 0.875rem; }
  .me b { font-weight: 600; }
  .me span { font-size: 0.75rem; color: var(--muted); }
  .pick { display: flex; align-items: center; justify-content: space-between; gap: 8px; min-height: 45px; padding-left: 10px; border-top: 1px solid var(--line); font-size: 0.875rem; color: var(--label); }
  .pick [role='radiogroup'] { display: flex; }
  .pick button { min-width: 44px; height: 44px; padding: 0 10px; border: 0; border-radius: var(--r-ctl); background: transparent; color: var(--muted); font-size: 0.875rem; cursor: pointer; }
  .pick button span { display: inline-block; padding: 3px 0; border-bottom: 2px solid transparent; }
  .pick button:hover { background: var(--nav-hover); color: var(--fg); }
  .pick button[aria-checked='true'] { color: var(--fg); font-weight: 600; }
  .pick button[aria-checked='true'] span { border-bottom-color: var(--accent); }
  .items { display: flex; flex-direction: column; padding-top: 4px; border-top: 1px solid var(--line); }
  .item {
    display: flex; align-items: center; gap: 10px; width: 100%; min-height: var(--touch); padding: 0 10px; border: 0; border-radius: var(--r-ctl);
    background: transparent; color: var(--fg); font-size: 0.875rem; text-align: left; text-decoration: none; cursor: pointer;
  }
  .item :global(svg) { color: var(--muted); }
  .item.out, .item.out :global(svg) { color: var(--err); }
  .item:hover, .item:focus-visible { background: var(--nav-hover); }
  .menu :focus-visible { outline-offset: -2px; }
  .info { margin-top: 4px; padding: 8px 10px 2px; border-top: 1px solid var(--line); font-size: 0.75rem; color: var(--muted); }
  .info p { margin: 0 0 2px; }
</style>
