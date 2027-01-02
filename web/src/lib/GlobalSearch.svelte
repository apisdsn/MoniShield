<!-- Search (stage 71, DRD §2.4): the Search button of the header and Ctrl+K / ⌘K open a panel over the page ("/" stays with
     the page's own filter). It lists pages, services of the chosen day and, for admins, settings (searchLocal.js, no server)
     and below them what the logs hold: POST /api/v1/search from 2 characters (IPs, accounts, request IDs, URLs). The text
     never goes into a URL before "#". All result text = plain text. -->
<script>
  import { tick } from 'svelte';
  import { get } from 'svelte/store';
  import { errText } from '../srv.js';
  import { lang, t, translate } from '../i18n.js';
  import { api } from '../api.js';
  import { num } from '../format.js';
  import { go, route } from '../state.js';
  import { localGroups } from '../searchLocal.js';
  import { restoreFocus } from './focus.js';
  import { openConfig } from './ConfigDialogs.svelte';
  import Icon from './Icon.svelte';

  let { folder = null, summary = null, admin = false, containers = false } = $props();
  const KEYS = /Mac|iPhone|iPad/.test(globalThis.navigator?.platform || '') ? '⌘K' : 'Ctrl K';
  const SERVER = ['ip', 'account', 'request', 'url'];
  const ICON = { ip: 'globe', account: 'users', request: 'route', url: 'terminal' };

  let open = $state(false), q = $state(''), res = $state(null), error = $state(null), chosen = $state(null);
  let el = $state(), input = $state(), list = $state(), btn = $state();
  let timer, seq = 0, trigger = null, moved = false, outside = false;

  const text = $derived(q.trim());
  const answer = $derived(res && res.text === text ? res : null);   // never the answer to an older text
  const pending = $derived(text.length >= 2 && !answer && !error);

  const local = $derived(open ? localGroups({
    q: text, admin, containers, list: summary && summary.folder === folder ? summary.services : [],
    tr: (key) => $t(key), en: (key) => translate('en', key),
  }) : []);
  const remote = $derived(SERVER.map((kind) => [kind, (answer?.results || []).filter((r) => r.type === kind).map((r) => ({ ...r, id: r.label + (r.sub || '') }))])
    .filter(([, rows]) => rows.length));
  const groups = $derived.by(() => {
    let i = 0;
    return [...local, ...remote].map(([kind, rows]) => [kind, rows.map((r) => ({ ...r, kind, key: `${kind} ${r.id}`, i: i++ }))]);
  });
  const flat = $derived(groups.flatMap(([, rows]) => rows));
  // the chosen row is kept by what it is, so that groups arriving later do not move it
  const active = $derived(Math.max(0, flat.findIndex((r) => r.key === chosen)));

  function show() {
    if (el.open) return;
    trigger = document.activeElement;
    stop(); q = ''; res = null; error = null; chosen = null; moved = false; open = true;
    el.showModal();
    tick().then(() => { input.focus(); list.scrollTop = 0; });
  }
  function stop() { clearTimeout(timer); seq += 1; }
  function closed() {
    if (el.open) return;   // opened again before the browser reported the closing
    open = false; stop();
    if (!moved) restoreFocus(trigger?.isConnected && trigger !== document.body ? trigger : btn);
    moved = false; trigger = null;
  }
  function onKey(e) {   // Ctrl+K / ⌘K anywhere opens search
    if (e.altKey || e.shiftKey || !(e.ctrlKey || e.metaKey) || e.key.toLowerCase() !== 'k') return;
    e.preventDefault(); show();
  }
  function onInput() {
    stop(); error = null; chosen = null;
    const asked = q.trim(), my = seq;
    if (asked.length < 2) { res = null; return; }
    timer = setTimeout(async () => {
      try {
        const j = await api.post('/api/v1/search', folder ? { q: asked, folder } : { q: asked });   // POST: the text stays out of URLs
        if (my === seq) res = { ...j, text: asked };
      } catch (e) { if (my === seq) error = e; }
    }, 250);
  }

  function pick(r) {
    const from = get(route);
    const patch = r.kind === 'page' || (r.kind === 'setting' && r.tab) ? { tab: r.tab, service: null, q: null }
      : r.kind === 'setting' ? { tab: 'configuration', service: null, q: null }
      : r.kind === 'service' ? { tab: 'service', service: r.service, folder, module: null, q: null }
      : { tab: r.target.tab, service: r.target.service ?? null, folder: res?.folder || folder, module: null, q: r.target.q ?? null };
    // another page gets the focus on its title (App.svelte), not back on the Search button
    moved = patch.tab !== from.tab || (patch.service ?? null) !== (from.service ?? null);
    el.close();
    go(patch);
    if (r.dialog) openConfig(r.dialog);
  }
  async function step(by) {
    chosen = flat[(active + by + flat.length) % flat.length].key;
    await tick();
    list.querySelector('[aria-selected="true"]')?.scrollIntoView({ block: 'nearest' });
  }
  function nav(e) {
    if (!flat.length || e.isComposing) return;
    if (e.key === 'ArrowDown') { e.preventDefault(); step(1); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); step(-1); }
    else if (e.key === 'Enter') { e.preventDefault(); pick(flat[active]); }
  }

  const count = (key, n) => `${num(n, $lang)} ${$t(n === 1 ? `status.${key}_one` : `status.${key}`)}`;
  const side = (r) => r.kind === 'page' || r.kind === 'setting' ? r.group
    : r.kind === 'service' ? (r.errors ? count('errors', r.errors) : $t('gs.no_errors_text'))
    : r.kind === 'ip' ? [r.sub, $t('gs.n_req', { n: num(r.n, $lang) })].filter(Boolean).join(' · ')
    : r.kind === 'account' ? $t('gs.acc', { fail: num(r.n, $lang), ok: num(r.ok, $lang) })
    : r.kind === 'request' ? `${r.sub} · ${r.ip}`
    : `${r.sub} · ${$t('gs.n_req', { n: num(r.n, $lang) })}`;
</script>

<svelte:window onkeydown={onKey} />
<button bind:this={btn} class="sbtn" onclick={show} aria-label={$t('gs.open')} title={$t('gs.open')} aria-haspopup="dialog" aria-keyshortcuts="Control+K Meta+K">
  <Icon name="search" size={17} /><span class="word">{$t('gs.button')}</span><span class="keys" aria-hidden="true">{KEYS}</span>
</button>

<!-- a press and release on the veil closes, as Esc does (the keyboard has Esc and the close button) -->
<!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_noninteractive_element_interactions -->
<dialog bind:this={el} class="gs" aria-label={$t('gs.button')} onclose={closed}
  onmousedown={(e) => (outside = e.target === el)} onclick={(e) => { if (outside && e.target === el) el.close(); }}>
  <div class="in">
    <Icon name="search" size={20} />
    <label for="gs-q" class="sr-only">{$t(admin ? 'gs.placeholder' : 'gs.placeholder_viewer')}</label>
    <input bind:this={input} id="gs-q" type="text" inputmode="search" enterkeyhint="go" autocomplete="off" autocapitalize="off" spellcheck="false" maxlength="200"
      placeholder={$t(admin ? 'gs.placeholder' : 'gs.placeholder_viewer')} bind:value={q} oninput={onInput} onkeydown={nav}
      role="combobox" aria-expanded={!!flat.length} aria-controls="gs-list" aria-autocomplete="list" aria-activedescendant={flat.length ? `gs-${active}` : undefined} />
    <button type="button" class="x" aria-label={$t('action.close')} title={$t('action.close')} onclick={() => el.close()}><Icon name="close" size={18} /></button>
  </div>
  <div bind:this={list} class="res">
    <div id="gs-list" role="listbox" aria-label={$t('gs.results')} aria-busy={pending}>
      {#each groups as [kind, rows] (kind)}
        <div role="group" aria-labelledby="gs-g-{kind}">
          <p class="grp" id="gs-g-{kind}" role="presentation">{$t(`gs.type.${kind}`)}</p>
          {#each rows as r (r.i)}
            <div id="gs-{r.i}" role="option" tabindex="-1" aria-selected={r.i === active} class="opt" class:on={r.i === active}
              onclick={() => pick(r)} onkeydown={(e) => e.key === 'Enter' && pick(r)} onmousemove={() => (chosen = r.key)}>
              <span class="ic" aria-hidden="true"><Icon name={r.icon || ICON[r.kind]} size={15} /></span>
              <span class="tx">
                <span class="lbl" class:code={r.kind === 'request' || r.kind === 'url'}>{r.label}</span>
                <span class="side" class:bad={r.kind === 'service' && r.errors > 0}>{side(r)}</span>
              </span>
            </div>
          {/each}
        </div>
      {/each}
    </div>
    <div role="status">
      {#if error}<p class="msg err">{$errText(error)}</p>
      {:else if open && !flat.length && !pending}<p class="msg">{$t(admin ? 'gs.none_text' : 'gs.none_viewer_text')}</p>{/if}
    </div>
  </div>
</dialog>

<style>
  .sbtn {
    display: inline-flex; align-items: center; justify-content: center; gap: 8px; height: var(--touch); min-width: var(--touch); padding: 0 12px;
    border: 0; border-radius: var(--r-ctl); background: transparent; color: var(--fg); font-size: 0.875rem; font-weight: 500; white-space: nowrap; cursor: pointer;
  }
  .sbtn:hover { background: var(--nav-hover); }
  .keys { font-size: 0.75rem; font-weight: 400; color: var(--muted); }
  @media (max-width: 1100px) { .keys { display: none; } }
  @media (max-width: 1000px) { .word { display: none; } .sbtn { padding: 0; } }

  /* the panel: 72 px from the top, its results scroll inside it */
  .gs {
    width: min(620px, calc(100vw - 16px)); max-width: none; max-height: calc(100dvh / var(--ui-scale, 1) - 96px); margin: 72px auto auto; padding: 0;
    border: 1px solid var(--line); border-radius: 16px; background: var(--sheet); color: var(--fg); box-shadow: var(--pop-shadow); overflow: hidden;
    white-space: normal; text-align: left;
  }
  .gs[open] { display: flex; flex-direction: column; }
  .gs::backdrop { background: var(--veil); }
  .in { flex: none; display: flex; align-items: center; gap: 12px; height: 60px; padding: 0 7px 0 19px; color: var(--muted); border-bottom: 1px solid var(--line); }
  input { flex: 1; min-width: 0; height: 44px; padding: 0; border: 0; background: transparent; color: var(--fg); font: inherit; font-size: 1rem; }
  input:focus, input:focus-visible { outline: none; box-shadow: none; }   /* the caret and the chosen row show where the keys go */
  input::placeholder { color: var(--muted); }
  .x { flex: none; display: grid; place-items: center; width: 44px; height: 44px; padding: 0; border: 0; border-radius: var(--r-ctl); background: transparent; color: var(--fg); cursor: pointer; }
  .x:hover { background: var(--nav-hover); }
  .res { flex: 0 1 auto; min-height: 0; overflow-y: auto; overscroll-behavior: contain; padding: 0 7px; scrollbar-width: thin; scrollbar-color: var(--line-strong) transparent; }
  .grp { margin: 0; padding: 16px 12px 6px; font-size: 0.75rem; line-height: 1rem; font-weight: 500; color: var(--muted); }
  [role='group']:last-child { padding-bottom: 7px; }
  .opt { display: flex; align-items: flex-start; gap: 8px; min-height: 44px; padding: 12px 12px; border-radius: var(--r-ctl); font-size: 0.875rem; line-height: 1.25rem; cursor: pointer; scroll-margin: 40px 0 8px; }
  .opt.on { background: var(--wash); }
  .ic { flex: none; display: grid; place-items: center; height: 1.25rem; color: var(--muted); }
  .tx { flex: 1; min-width: 0; display: flex; flex-wrap: wrap; align-items: baseline; column-gap: 12px; }
  .lbl { min-width: 0; overflow-wrap: anywhere; }
  .code { font-family: var(--mono); font-size: 0.8125rem; }
  .side { margin-left: auto; min-width: 0; font-size: 0.75rem; color: var(--muted); text-align: right; overflow-wrap: anywhere; }
  .bad { color: var(--err-text, var(--err)); }
  .msg { margin: 0; padding: 16px 12px 18px; font-size: 0.875rem; color: var(--muted); }
  .msg.err { color: var(--err-text, var(--err)); }
  @media (max-width: 600px) {
    .gs { margin-top: 8px; max-height: calc(100dvh / var(--ui-scale, 1) - 16px); }
    .in { gap: 8px; padding-left: 13px; }
    input { text-overflow: ellipsis; }
    input::placeholder { font-size: 0.8125rem; }
    .opt { padding-left: 10px; padding-right: 10px; }
  }
</style>
