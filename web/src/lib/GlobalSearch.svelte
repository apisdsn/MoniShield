<!-- Global search (Stage 24 item 6): the Search button in the header (also Ctrl+K / ⌘K; "/" is already used for the table filter) opens a dialog; type an IP,
     account, requestId, or a URL fragment -> GET /api/v1/search?q=…&folder=… (the currently selected folder). Results grouped
     by kind; Enter / click opens the target page with its table filter filled in (?cari=…). All result text = plain text. -->
<script>
  import { srv, errText } from '../srv.js';
  import { lang, t } from '../i18n.js';
  import { api } from '../api.js';
  import { num } from '../format.js';
  import { go } from '../state.js';
  import Dialog from './Dialog.svelte';
  import Icon from './Icon.svelte';

  let { folder = null } = $props();
  const KEYS = /Mac|iPhone|iPad/.test(globalThis.navigator?.platform || '') ? '⌘K' : 'Ctrl K';
  let open = $state(false), q = $state(''), res = $state(null), busy = $state(false), error = $state(null), active = $state(0);
  let timer, seq = 0, btn = $state();

  function show() { open = true; q = ''; res = null; error = null; active = 0; }
  function onKey(e) {   // Ctrl+K / ⌘K anywhere opens search
    if (open || e.altKey || e.shiftKey || !(e.ctrlKey || e.metaKey) || e.key.toLowerCase() !== 'k') return;
    e.preventDefault(); show();
  }
  function onInput() {
    clearTimeout(timer);
    const text = q.trim();
    if (text.length < 2) { res = null; error = null; return; }
    timer = setTimeout(async () => {
      const my = ++seq;
      busy = true; error = null;
      try {
        const j = await api.post('/api/v1/search', folder ? { q: text, folder } : { q: text });   // POST: the text stays out of URLs
        if (my === seq) { res = j; active = 0; }
      } catch (e) { if (my === seq) error = e; }
      finally { if (my === seq) busy = false; }
    }, 250);
  }
  const ORDER = ['ip', 'account', 'request', 'url'];
  const groups = $derived(ORDER.map((k) => [k, (res?.results || []).filter((r) => r.type === k)]).filter(([, l]) => l.length));
  const flat = $derived(groups.flatMap(([, l]) => l));
  function pick(r) {
    open = false;
    go({ tab: r.target.tab, service: r.target.service ?? null, folder: res?.folder || folder, module: null, q: r.target.q ?? null });
  }
  function nav(e) {
    if (!flat.length) return;
    if (e.key === 'ArrowDown') { e.preventDefault(); active = (active + 1) % flat.length; }
    else if (e.key === 'ArrowUp') { e.preventDefault(); active = (active + flat.length - 1) % flat.length; }
    else if (e.key === 'Enter') { e.preventDefault(); pick(flat[active]); }
  }
  const sub = (r) => r.type === 'ip' ? [r.sub, $t('gs.n_req', { n: num(r.n, $lang) })].filter(Boolean).join(' · ')
    : r.type === 'account' ? $t('gs.acc', { fail: num(r.n, $lang), ok: num(r.ok, $lang) })
    : r.type === 'request' ? `${r.sub} · ${r.ip}`
    : `${r.sub} · ${$t('gs.n_req', { n: num(r.n, $lang) })}`;
</script>

<svelte:window onkeydown={onKey} />
<button bind:this={btn} class="sbtn" onclick={show} aria-label={$t('gs.open')} title={$t('gs.open')} aria-keyshortcuts="Control+K Meta+K">
  <Icon name="search" size={17} /><span class="word">{$t('gs.button')}</span><span class="keys" aria-hidden="true">{KEYS}</span>
</button>

<Dialog bind:open title={$t('gs.title')} returnFocus={btn}>
  <label for="gs-q" class="sr-only">{$t('gs.title')}</label>
  <input id="gs-q" type="search" autocomplete="off" spellcheck="false" placeholder={$t('gs.placeholder')} bind:value={q} oninput={onInput} onkeydown={nav}
    role="combobox" aria-expanded={!!flat.length} aria-controls="gs-list" aria-activedescendant={flat.length ? `gs-${active}` : undefined} />
  <p class="muted hint">{$t('gs.hint')}</p>
  <div id="gs-list" role="listbox" aria-label={$t('gs.results')} aria-busy={busy}>
    {#if error}<p class="err">{$errText(error)}</p>
    {:else if res && !flat.length}<p class="muted">{$t('gs.none', { q: res.q })}</p>{/if}
    {#each groups as [kind, list]}
      <p class="grp">{$t(`gs.type.${kind}`)}</p>
      {#each list as r}
        {@const i = flat.indexOf(r)}
        <div id="gs-{i}" role="option" tabindex="-1" aria-selected={i === active} class="opt" class:on={i === active}
          onclick={() => pick(r)} onkeydown={(e) => e.key === 'Enter' && pick(r)} onmousemove={() => (active = i)}>
          <span class="lbl">{r.label}</span>
          <span class="muted small">{sub(r)}</span>
        </div>
      {/each}
    {/each}
  </div>
</Dialog>

<style>
  .sbtn {
    display: inline-flex; align-items: center; justify-content: center; gap: 8px; height: var(--touch); min-width: var(--touch); padding: 0 12px;
    border: 0; border-radius: var(--r-ctl); background: transparent; color: var(--fg); font-size: 0.875rem; font-weight: 500; white-space: nowrap; cursor: pointer;
  }
  .sbtn:hover { background: var(--nav-hover); }
  .keys { font-size: 0.75rem; font-weight: 400; color: var(--muted); }
  @media (max-width: 1100px) { .keys { display: none; } }
  @media (max-width: 1000px) { .word { display: none; } .sbtn { padding: 0; } }
  input { width: 100%; }
  .hint { margin: 6px 0 10px; font-size: 0.75rem; }
  .grp { margin: 12px 0 4px; font-size: 0.75rem; font-weight: 600; color: var(--th-fg); }
  .opt { display: flex; flex-direction: column; gap: 2px; padding: 8px 10px; border-radius: 10px; cursor: pointer; min-height: 36px; }
  .opt.on { background: var(--row-hover); box-shadow: inset 3px 0 0 var(--accent); }
  .lbl { font-family: var(--mono); font-size: 0.8125rem; overflow-wrap: anywhere; color: var(--fg); }
  .small { font-size: 0.75rem; overflow-wrap: anywhere; }
  .err { color: var(--err-text, var(--err)); }
</style>
