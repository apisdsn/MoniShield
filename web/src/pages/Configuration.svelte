<!-- Configuration index (/configuration, admins; stage 71): every setting in five groups (menu.js). An item is a page (link)
     or a dialog (lib/ConfigDialogs.svelte), which opens over this page and gives the focus back to its item. -->
<script>
  import { onMount } from 'svelte';
  import { t } from '../i18n.js';
  import { build, route } from '../state.js';
  import { CONFIG_GROUPS } from '../menu.js';
  import { openConfig } from '../lib/ConfigDialogs.svelte';
  import Icon from '../lib/Icon.svelte';

  let { onready = null } = $props();
  onMount(() => onready?.(true));
</script>

{#snippet body(i)}
  <span class="ic" aria-hidden="true"><Icon name={i.icon} size={17} /></span>
  <span class="nm">{$t(i.key)}</span>
  <span class="ds">{$t(`cfg.item.${i.id}_desc`)}</span>
  <span class="go" aria-hidden="true"><Icon name="next" size={17} /></span>
{/snippet}

<div class="cfg">
  {#each CONFIG_GROUPS as g (g.id)}
    <section aria-labelledby="cfg-{g.id}">
      <div class="gh">
        <h2 id="cfg-{g.id}">{$t(`cfg.group.${g.id}`)}</h2>
        <p>{$t(`cfg.group.${g.id}_text`)}</p>
      </div>
      <ul>
        {#each g.items as i (i.id)}
          <li>
            {#if i.tab}
              <a href={build({ ...$route, tab: i.tab, service: null, q: null })}>{@render body(i)}</a>
            {:else}
              <button type="button" aria-haspopup="dialog" onclick={() => openConfig(i.dialog)}>{@render body(i)}</button>
            {/if}
          </li>
        {/each}
      </ul>
    </section>
  {/each}
</div>

<style>
  .cfg { margin: 0 calc(-1 * var(--pad)); }
  section { display: grid; grid-template-columns: 232px minmax(0, 1fr); gap: 16px; padding: 12px var(--pad); border-top: 1px solid var(--line); }
  .gh { padding-top: 12px; }
  h2 { font-size: 0.9375rem; font-weight: 600; color: var(--heading); }
  p { margin: 2px 0 0; font-size: 0.8125rem; line-height: 1.125rem; color: var(--muted); }
  ul { list-style: none; margin: 0; padding: 0; }
  li + li { border-top: 1px solid var(--line); }
  a, button {
    display: grid; grid-template-columns: 17px 190px minmax(0, 1fr) 17px; align-items: center; gap: 2px 15px; width: 100%; min-height: 45px; padding: 4px 0;
    border: 0; background: transparent; color: var(--fg); font-size: 0.875rem; text-align: left; text-decoration: none; cursor: pointer;
  }
  a:hover, button:hover { background: var(--row-hover); }
  a:focus-visible, button:focus-visible { outline-offset: -2px; }
  .ic, .go { color: var(--muted); display: grid; }
  .nm { font-weight: 600; }
  .ds { color: var(--muted); }
  @media (max-width: 1100px) {
    section { grid-template-columns: minmax(0, 1fr); gap: 0; }
  }
  @media (max-width: 900px) {
    section { padding: 14px var(--pad) 6px; }
    .gh { padding: 0; }
  }
  @media (max-width: 600px) {
    a, button { grid-template-columns: 17px minmax(0, 1fr) 17px; min-height: 64px; padding: 10px 0; }
    .ic { grid-column: 1; grid-row: 1 / span 2; }
    .nm { grid-column: 2; grid-row: 1; }
    .ds { grid-column: 2; grid-row: 2; }
    .go { grid-column: 3; grid-row: 1 / span 2; }
  }
</style>
