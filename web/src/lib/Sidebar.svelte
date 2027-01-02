<!-- Menu of the app (stage 71; entries in menu.js): four named groups, then Services and Configuration (admins) at the bottom.
     Badges are plain numbers (new incidents, attack source IPs) with hidden text for screen readers. On narrow screens it is
     a drawer with its own close button (App.svelte). On wide screens it can be collapsed into an icon rail (owner request
     2026-10-07; choice stored per browser): labels become tooltips, badges dots, group names hairlines. -->
<script>
  import { onMount } from 'svelte';
  import { lang, t } from '../i18n.js';
  import { num } from '../format.js';
  import { build } from '../state.js';
  import { APP_NAME } from '../brand.js';
  import { BOTTOM, ICONS, MENU, menuKey, menuTab } from '../menu.js';
  import Logo from './Logo.svelte';
  import Icon from './Icon.svelte';
  import { newIncidents, watchNew } from './incidentCount.js';

  let { route, summary = null, onpick = null, onclose = null, collapsed = false, ontoggle = null, admin = false, containers = false } = $props();

  onMount(watchNew);   // the number of new incidents

  const marked = $derived(menuTab(route.tab));
  const href = (tab) => build({ ...route, tab, service: null, q: null });
</script>

{#snippet item(tab)}
  <li>
    <a href={href(tab)} aria-current={marked === tab ? 'page' : undefined} onclick={onpick} title={collapsed ? $t(menuKey(tab, containers)) : undefined}>
      <Icon name={ICONS[tab]} size={17} /><span class="lbl">{$t(menuKey(tab, containers))}</span>
      {#if tab === 'incidents' && $newIncidents}
        <span class="b" aria-hidden="true">{num($newIncidents, $lang)}</span><span class="pip" aria-hidden="true"></span>
        <span class="sr-only">{$t($newIncidents === 1 ? 'nav.aria.new_one' : 'nav.aria.new', { n: num($newIncidents, $lang) })}</span>
      {/if}
      {#if tab === 'security' && summary?.attack_ip_count}
        <span class="b" aria-hidden="true">{num(summary.attack_ip_count, $lang)}</span><span class="pip" aria-hidden="true"></span>
        <span class="sr-only">{$t('nav.badge_attack', { n: num(summary.attack_ip_count, $lang) })}</span>
      {/if}
    </a>
  </li>
{/snippet}

<div class="logo" class:c={collapsed}>
  <Logo size={24} /><span class="name">{APP_NAME}</span>
  {#if ontoggle}
    <button class="tog" onclick={ontoggle} aria-expanded={!collapsed} aria-controls="side"
      aria-label={$t(collapsed ? 'nav.expand' : 'nav.collapse')} title={$t(collapsed ? 'nav.expand' : 'nav.collapse')}>
      <Icon name={collapsed ? 'side-open' : 'side-close'} size={17} />
    </button>
  {/if}
  {#if onclose}
    <button class="shut" onclick={onclose} aria-label={$t('nav.close')} title={$t('nav.close')}><Icon name="close" /></button>
  {/if}
</div>
<nav aria-label={$t('nav.label')} class:c={collapsed}>
  {#each MENU as g (g.id)}
    <div class="group">
      <h2 id="nav-{g.id}">{$t(`nav.group.${g.id}`)}</h2>
      <ul aria-labelledby="nav-{g.id}">
        {#each g.tabs as tab (tab)}{@render item(tab)}{/each}
      </ul>
    </div>
  {/each}
  <ul class="bottom">
    {#each BOTTOM as b (b.tab)}{#if !b.admin || admin}{@render item(b.tab)}{/if}{/each}
  </ul>
</nav>

<style>
  .logo { display: flex; align-items: center; gap: 10px; flex: none; min-height: 44px; padding: 0 0 0 12px; font-weight: 600; font-size: 1rem; color: var(--fg); }
  .name { flex: 1; min-width: 0; white-space: nowrap; overflow: hidden; }
  .tog, .shut {
    flex: none; width: 44px; height: 44px; display: grid; place-items: center; border-radius: var(--r-ctl); cursor: pointer;
    background: transparent; border: 0; color: var(--label); padding: 0;
  }
  .tog:hover, .shut:hover { background: var(--nav-hover); color: var(--fg); }
  .shut { display: none; }
  .pip { display: none; }
  nav { display: flex; flex-direction: column; gap: 16px; flex: 1 0 auto; }
  h2 { margin: 0; padding: 0 10px 6px; font-size: 0.75rem; line-height: 1rem; font-weight: 500; color: var(--muted); }
  ul { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 1px; }
  .bottom { margin-top: auto; }
  a {
    display: flex; align-items: center; gap: 10px; min-height: 36px; padding: 0 10px; border-radius: 9px; text-decoration: none;
    font-size: 0.875rem; line-height: 1.25; color: var(--label);
  }
  a :global(svg) { color: var(--muted); }
  a:hover { background: var(--nav-hover); color: var(--fg); }
  a[aria-current='page'] { background: var(--sel); color: var(--fg); font-weight: 600; box-shadow: 0 0 0 1px var(--line), 0 1px 2px rgba(10, 20, 20, 0.06); }
  a[aria-current='page'] :global(svg) { color: var(--accent); }
  .lbl { min-width: 0; overflow-wrap: anywhere; }
  nav :focus-visible { outline-offset: -2px; }
  .b { margin-left: auto; font-size: 0.75rem; font-weight: 600; color: var(--err); white-space: nowrap; }
  @media (max-width: 900px) {
    a { min-height: var(--touch); }
    .tog { display: none; }   /* narrow screen: a drawer with a close button, never collapsed */
    .shut { display: grid; }
  }
  /* icon rail (wide screens only; width --side-w-c in theme.css) */
  @media (min-width: 901px) {
    .logo.c { flex-direction: column; padding: 0; gap: 8px; }
    .logo.c .name, nav.c .lbl, nav.c .b { display: none; }
    nav.c { gap: 8px; }
    nav.c h2 { height: 1px; margin: 0 8px 8px; padding: 0; background: var(--line); overflow: hidden; color: transparent; }
    nav.c a { justify-content: center; padding: 0; position: relative; }
    nav.c .pip { display: block; position: absolute; top: 7px; right: 9px; width: 7px; height: 7px; border-radius: 50%; background: var(--err); box-shadow: 0 0 0 2px var(--bg); }
  }
</style>
