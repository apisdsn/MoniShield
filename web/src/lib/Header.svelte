<!-- Page header (DRD §2.1 U3, §8.2; redesign 2026-10-27, mockup "Overview: before & after"). Wide screen: one sticky
     row: title + compact status line (left), then source switch, log day picker (arrows and a calendar, details in its tooltip), search,
     Sync (admin), the language menu, the dark-theme icon button and the avatar menu holding reload and the account items (right). The date is shown once,
     in the picker. ≤ 900 px: sticky bar [☰] [search] [sync] [language] [theme] [avatar] with a second row [S3 | Kafka] [‹ date ›]; the title
     flows below it. DOM order = Tab order: tools first, title (h1, tabindex -1) after; visual placement set by the grid. -->
<script>
  import Logo from './Logo.svelte';
  import { lang, t } from '../i18n.js';
  import FolderPicker from './FolderPicker.svelte';
  import UserMenu from './UserMenu.svelte';
  import LangMenu from './LangMenu.svelte';
  import ThemeSwitch from './ThemeSwitch.svelte';
  import GlobalSearch from './GlobalSearch.svelte';
  import SyncButton from './SyncButton.svelte';
  import { APP_NAME } from '../brand.js';
  let { me, route, folders, folder, folderDisabled = false, showDate = true, sources = [], source = 's3', onsource = null, onfolder, folderInfo = '', onreload, onlogout, onmenu, drawerOpen = false,
        menuBtn = $bindable(), onsynced = null, title, sysTitle = false, status = [], titleEl = $bindable() } = $props();

  function segKey(e, values, current, set) {
    if (!['ArrowLeft', 'ArrowRight'].includes(e.key)) return;
    e.preventDefault();
    const i = values.indexOf(current), n = values[(i + (e.key === 'ArrowRight' ? 1 : values.length - 1)) % values.length];
    set(n);
    e.currentTarget.querySelector(`[data-v="${n}"]`)?.focus();
  }
</script>

<header class="top">
  <div class="bar">
    <button bind:this={menuBtn} class="icon-btn burger" onclick={onmenu} aria-expanded={drawerOpen} aria-controls="side" aria-label={$t('nav.open')}>☰</button>
    <span class="brand" aria-hidden="true"><Logo size={24} />{APP_NAME}</span>
    <div class="tools">
      {#if sources.length > 1 || (showDate && folders?.length)}
      <div class="where">
        {#if sources.length > 1}
          <div class="seg" role="radiogroup" aria-label={$t('src.label')} tabindex="-1" onkeydown={(e) => segKey(e, sources, source, (v) => onsource?.(v))}>
            {#each sources as s}
              <button role="radio" data-v={s} aria-checked={source === s} tabindex={source === s ? 0 : -1} onclick={() => onsource?.(s)}
                title={$t(`src.${s}.hint`)}>{$t(`src.${s}`)}</button>
            {/each}
          </div>
        {/if}
        {#if showDate && folders?.length}<FolderPicker {folders} value={folder} info={folderInfo} disabled={folderDisabled} onchange={onfolder} />{/if}
      </div>
      {/if}
      {#if folders?.length}<GlobalSearch {folder} />{/if}
      {#if me?.role === 'admin'}<SyncButton {onsynced} />{/if}
      <LangMenu />
      <ThemeSwitch />
      <UserMenu {me} {route} {onlogout} {onreload} />
    </div>
  </div>
  <div class="ttl">
    <h1 bind:this={titleEl} tabindex="-1"><span class:sys={sysTitle}>{title}</span></h1>
    {#if status.length}
      <p class="status">
        {#each status as s, i}{#if i}<span class="sep" aria-hidden="true">·</span>{/if}<span class="it"><span class="dot {s.tone || ''}" aria-hidden="true"></span>{#if s.n !== undefined}<b>{s.n}</b>&nbsp;{/if}{s.text}</span>{/each}
      </p>
    {/if}
  </div>
</header>

<style>
  .top {
    position: sticky; top: 10px; z-index: 20; margin: 14px 0 10px;
    display: flex; flex-wrap: wrap; align-items: center; gap: 12px 18px;
    padding: 14px 18px; border-radius: var(--r-card); border: 1px solid var(--card-border);
    background: color-mix(in srgb, var(--card) 92%, transparent); backdrop-filter: blur(10px); box-shadow: var(--glow);
  }
  .bar { display: contents; }
  /* the title keeps at least ~15rem (the status line wraps inside it); when the tools do not fit next to it they move to their own line (right-aligned)
     instead of squeezing the title into one word per line (owner report 2026-10-08, 1280 px in English) */
  .tools { order: 1; flex: 0 1 auto; margin-left: auto; display: flex; flex-wrap: wrap; justify-content: flex-end; align-items: center; gap: 10px; min-width: 0; }
  .ttl { order: 0; flex: 1 1 15rem; min-width: 0; }
  h1 { font-size: 1.375rem; font-weight: 600; line-height: 1.25; color: var(--heading); overflow-wrap: break-word; text-wrap: balance; }
  h1:focus { outline: none; }   /* the title is focused by code on a page change (screen readers); it is not a control, so it never shows a ring */
  .status { margin: 4px 0 0; font-size: 0.78rem; color: var(--muted); display: flex; flex-wrap: wrap; align-items: center; gap: 2px 8px; }
  .it { display: inline-flex; align-items: center; white-space: nowrap; }
  .status .it :global(b) { color: var(--fg); font-weight: 600; }
  .sep { color: var(--line-strong); }
  .where { display: flex; align-items: center; gap: 10px; min-width: 0; }
  .burger, .brand { display: none; }
  /* source switch: the same 44 px box as the other header controls (theme.css .seg is the generic version) */
  .seg { height: var(--touch); padding: 3px; align-items: stretch; border-color: var(--line-strong); background: var(--bg2); }
  .seg button { min-width: var(--touch); min-height: 0; border-radius: calc(var(--r-ctl) - 4px); }
  .seg button:not([aria-checked='true']):hover { background: var(--ctl-hover); color: var(--fg); }
  .seg button:focus-visible { outline: none; }   /* the ring goes around the whole switch, like the date picker */
  .seg:has(button:focus-visible:not([data-quiet])) { outline: 2px solid var(--focus); outline-offset: 2px; }
  @media (max-width: 900px) {
    .top { display: contents; }
    .bar {
      display: flex; flex-wrap: wrap; position: sticky; top: 0; z-index: 20; align-items: center; gap: 8px;
      padding: 6px 16px 8px; margin: 0 -16px 8px; border-bottom: 1px solid var(--line);
      background: color-mix(in srgb, var(--bg) 90%, transparent); backdrop-filter: blur(8px);
    }
    .burger { display: inline-grid; }
    .brand { display: flex; align-items: center; gap: 8px; font-weight: 600; white-space: nowrap; flex: 1; min-width: 0; }
    .tools { display: contents; }
    /* second row: source switch + date picker, full width, so neither covers the other */
    .where { order: 10; flex: 1 1 100%; }
    .where :global(.fpw) { flex: 1; min-width: 0; }
    .ttl { margin: 6px 0 12px; }
    h1 { font-size: 1.5rem; }
  }
  @media (max-width: 420px) { .brand { visibility: hidden; } .bar { gap: 4px; } }
  /* narrow phones: the source switch and the date picker each get a full row, so the date is never cut */
  @media (max-width: 480px) {
    .where { flex-wrap: wrap; }
    .where > :global(.seg) { flex: 1 1 100%; }
    .where > :global(.seg button) { flex: 1; }
    .where > :global(.fpw) { flex: 1 1 100%; }
  }
</style>
