<!-- Header and page heading (stage 71, DRD §2.4). Wide screen: the first row of the sheet, sticky: breadcrumb (left), then the
     data source, the log day picker, Search, Sync (admin) and the user menu. ≤ 900 px: a sticky block [menu] [page name]
     [search] [sync] [avatar] with a second row [source] [‹ date ›] when one of the two applies. The heading (h1, status
     line) follows below and scrolls away with the page. -->
<script>
  import { lang, t } from '../i18n.js';
  import { build } from '../state.js';
  import { sysName } from '../format.js';
  import { crumbs } from '../menu.js';
  import FolderPicker from './FolderPicker.svelte';
  import UserMenu from './UserMenu.svelte';
  import GlobalSearch from './GlobalSearch.svelte';
  import SyncButton from './SyncButton.svelte';
  import Icon from './Icon.svelte';
  let { me, route, folders, folder, folderDisabled = false, showDate = true, sources = [], source = 's3', onsource = null, onfolder, folderInfo = '', onreload, onlogout, onmenu, drawerOpen = false,
        menuBtn = $bindable(), onsynced = null, ingest = null, containers = false, summary = null, title, sysTitle = false, status = [], lead = '', titleEl = $bindable() } = $props();

  const trail = $derived(crumbs(route.tab, route.tab === 'service' ? sysName(route.service) : route.service, containers));
  const name = $derived(trail.key ? $t(trail.key) : trail.text);
  const up = $derived(trail.parent ? build({ ...route, tab: trail.parent.tab, service: null, q: null }) : null);
</script>

<header class="top">
  <div class="bar">
    <button bind:this={menuBtn} class="burger" onclick={onmenu} aria-expanded={drawerOpen} aria-controls="side" aria-label={$t('nav.open')} title={$t('nav.open')}><Icon name="menu" size={20} /></button>
    <nav class="crumb" aria-label={$t('nav.crumbs')}>
      {#if trail.parent}
        <a class="up" href={up}>{$t(trail.parent.key)}</a><span class="slash up-slash" aria-hidden="true">/</span>
      {:else if trail.group}
        <span class="grp">{$t(trail.group)}</span><span class="slash grp" aria-hidden="true">/</span>
      {/if}
      <span class="here" class:sys={route.tab === 'service'} aria-current="page" title={name}>{name}</span>
    </nav>
    {#if sources.length > 1 || (showDate && folders?.length)}
      <div class="where">
        {#if sources.length > 1}
          <select class="src" aria-label={$t('src.label')} title={$t(`src.${source}.hint`)} value={source} onchange={(e) => onsource?.(e.currentTarget.value)}>
            {#each sources as s (s)}<option value={s} title={$t(`src.${s}.hint`)}>{$t(`src.${s}`)}</option>{/each}
          </select>
        {/if}
        {#if showDate && folders?.length}<FolderPicker {folders} value={folder} info={folderInfo} disabled={folderDisabled} onchange={onfolder} />{/if}
      </div>
    {/if}
    <div class="tools">
      <GlobalSearch {folder} {summary} {containers} admin={me?.role === 'admin'} />
      {#if me?.role === 'admin'}<SyncButton {onsynced} />{/if}
      <UserMenu {me} {ingest} {onlogout} {onreload} />
    </div>
  </div>
</header>
<div class="ttl">
  <h1 bind:this={titleEl} tabindex="-1"><span class:sys={sysTitle}>{title}</span></h1>
  {#if status.length}
    <p class="status">
      {#each status as s, i}{#if i}<span class="sep" aria-hidden="true">·</span>{/if}<span class="it"><span class="dot {s.tone || ''}" aria-hidden="true"></span>{#if s.n !== undefined}<b>{s.n}</b>&nbsp;{/if}{s.text}</span>{/each}
    </p>
  {/if}
  {#if lead}<p class="status lead">{lead}</p>{/if}
</div>

<style>
  .top { position: sticky; top: 0; z-index: 20; background: var(--sheet); border-bottom: 1px solid var(--line); border-radius: 13px 13px 0 0; }
  .bar { display: flex; align-items: center; gap: 8px; padding: 8px calc(var(--pad) / 2) 8px var(--pad); min-width: 0; }
  .burger {
    display: none; flex: none; width: 44px; height: 44px; place-items: center; border: 0; border-radius: var(--r-ctl); background: transparent; color: var(--fg); cursor: pointer; padding: 0;
  }
  .burger:hover { background: var(--nav-hover); }
  .crumb { flex: 1 1 0; min-width: 0; display: flex; align-items: center; gap: 10px; font-size: 0.875rem; white-space: nowrap; container-type: inline-size; min-height: 44px; }
  .grp, .slash { color: var(--muted); flex: none; }
  .up { flex: none; display: inline-flex; align-items: center; min-height: 44px; color: var(--muted); text-decoration: none; }
  .up:hover { color: var(--accent); text-decoration: underline; }
  .here { min-width: 0; overflow: hidden; text-overflow: ellipsis; font-weight: 600; color: var(--fg); }
  /* little room: the menu group goes before the page name is cut */
  @container (max-width: 15rem) { .grp { display: none; } }
  .where { display: flex; align-items: center; gap: 8px; min-width: 0; flex: none; }
  .tools { display: flex; align-items: center; gap: 8px; flex: none; }
  .src { height: 44px; min-height: 44px; border: 0; background-color: transparent; padding: 1px 32px 0 12px; background-position: right 12px center; font-size: 0.875rem; font-weight: 500; cursor: pointer; max-width: 12rem; field-sizing: content; }
  .src:hover { background-color: var(--nav-hover); }

  @media (min-width: 901px) and (max-width: 1000px) { .bar { gap: 4px; padding-right: 10px; } .where, .tools { gap: 4px; } }

  .ttl { padding: 36px var(--pad) 20px; min-width: 0; }
  h1 { font-size: 2rem; line-height: 2.5rem; font-weight: 600; letter-spacing: -0.03em; color: var(--heading); overflow-wrap: break-word; text-wrap: balance; }
  h1:focus { outline: none; }   /* the title is focused by code on a page change (screen readers); it is not a control, so it never shows a ring */
  .status { margin: 4px 0 0; font-size: 0.9375rem; line-height: 1.375rem; color: var(--muted); display: flex; flex-wrap: wrap; align-items: center; gap: 2px 8px; }
  .it { display: inline-flex; align-items: center; white-space: nowrap; }
  .status .it :global(b) { color: var(--fg); font-weight: 600; }
  .sep { color: var(--line-strong); }

  @media (max-width: 900px) {
    .top { border-radius: 0; }
    .bar { flex-wrap: wrap; gap: 0 4px; padding: 6px 8px; }
    .burger { display: inline-grid; }
    /* the page name alone, next to the menu button */
    .crumb { font-size: 1rem; gap: 0; }
    .crumb > :not(.here) { display: none; }
    .tools { gap: 0; }
    /* second row: source left, date right */
    .where { order: 10; flex: 1 1 100%; flex-wrap: wrap; justify-content: space-between; gap: 0 4px; }
    .where > :global(.fpw) { margin-left: auto; }
    .ttl { padding: 24px var(--pad) 6px; margin-bottom: 14px; }
    h1 { font-size: 1.75rem; line-height: 2.125rem; }
  }
</style>
