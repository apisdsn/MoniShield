<!-- Add or edit an endpoint (pages/Endpoints.svelte). Test Now checks once from this server without storing. Edit also deletes,
     after a second step that says the history goes too. Errors of the server show at their field. -->
<script>
  import { untrack } from 'svelte';
  import { lang, t } from '../i18n.js';
  import { api } from '../api.js';
  import { errText } from '../srv.js';
  import { num } from '../format.js';
  import { errorField, testText } from '../endpoints.js';
  import Dialog from './Dialog.svelte';
  import { toast } from './Toast.svelte';

  /** endpoint: the detail of GET /api/v1/endpoints/{id} to edit, null for a new one; places: [{id, name}] that can be chosen. */
  let { endpoint = null, places = [], onsaved, onclose } = $props();
  const first = untrack(() => endpoint);
  const known = untrack(() => new Set(places.map((p) => p.id)));

  let open = $state(true), confirming = $state(false), busy = $state(false), testing = $state(false);
  let name = $state(first?.name ?? ''), url = $state(first?.url ?? '');
  let chosen = $state(first ? first.places.filter((p) => known.has(p)) : ['monishield']);
  let every = $state(first?.interval_min ?? 1), after = $state(first?.alert_after ?? 2);
  let expect = $state(String(first?.expect_status ?? 200)), contains = $state(first?.must_contain ?? '');
  let days = $state(first?.cert_days ?? [14, 3]);
  let error = $state(null), result = $state.raw(null);

  const title = $derived($t(first ? 'ep.dlg.edit' : 'ep.add'));
  const at = $derived(error ? errorField(error) : null);
  const self = $derived(chosen.includes('monishield'));
  const toggle = (list, x) => (list.includes(x) ? list.filter((y) => y !== x) : [...list, x]);
  const body = () => ({ name, url: url.trim(), places: chosen, interval_min: every, alert_after: after, expect_status: Number(expect) || 0, must_contain: contains || null, cert_days: days });
  // a result belongs to what was tested
  $effect(() => { void [url, expect, contains, chosen]; untrack(() => { result = null; }); });

  async function test() {
    testing = true; error = null; result = null;
    try { result = await api.post('/api/v1/endpoints/test', body()); }
    catch (e) { error = e; }
    testing = false;
  }
  async function save(e) {
    e?.preventDefault();
    busy = true; error = null;
    try {
      const out = first ? await api.put(`/api/v1/endpoints/${first.id}`, body()) : await api.post('/api/v1/endpoints', body());
      toast($t('ep.saved_text', { name }));
      onsaved(out.id);
    } catch (err) { error = err; }
    busy = false;
  }
  async function remove() {
    busy = true; error = null;
    try {
      await api.del(`/api/v1/endpoints/${first.id}`);
      toast($t('ep.deleted_text', { name: first.name }));
      onsaved(null);
    } catch (err) { error = err; confirming = false; }
    busy = false;
  }
  const line = $derived(result ? testText(result, $t, $lang) : null);
</script>

{#snippet problem(field)}
  {#if error && at === field}<span class="bad" role="alert">{$errText(error)}</span>{/if}
{/snippet}

<Dialog bind:open {title} {onclose} mid>
  {#if confirming}
    <p class="confirm">{$t('ep.dlg.delete_text', { name: first.name })}</p>
  {:else}
    <form id="ep-form" onsubmit={save} novalidate>
      <div class="two">
        <div class="f"><label for="ep-name">{$t('ep.f.name')}</label><input id="ep-name" type="text" bind:value={name} maxlength="60" autocomplete="off" data-autofocus />{@render problem('name')}</div>
        <div class="f"><label for="ep-url">{$t('ep.f.url')}</label><input id="ep-url" class="addr" type="url" bind:value={url} maxlength="500" autocomplete="off" spellcheck="false" placeholder="https://www.example.com/" />{@render problem('url')}</div>
      </div>
      <div class="f">
        <span id="ep-from">{$t('ep.f.from_cap')}</span>
        <div class="chips" role="group" aria-labelledby="ep-from">
          {#each places as p (p.id)}<button type="button" aria-pressed={chosen.includes(p.id)} onclick={() => (chosen = toggle(chosen, p.id))}>{p.name}</button>{/each}
        </div>
        <small class="muted">{$t('ep.f.from_hint')}</small>
        {@render problem('places')}
      </div>
      <div class="two">
        <div class="f"><span id="ep-every">{$t('ep.set.interval')}</span>
          <div class="seg" role="group" aria-labelledby="ep-every">{#each [1, 5, 15] as m}<button type="button" aria-pressed={every === m} onclick={() => (every = m)}>{$t('ep.dur.m', { m: num(m, $lang) })}</button>{/each}</div></div>
        <div class="f"><span id="ep-after">{$t('ep.f.after')}</span>
          <div class="seg" role="group" aria-labelledby="ep-after">{#each [1, 2, 3] as n}<button type="button" aria-pressed={after === n} onclick={() => (after = n)}>{num(n, $lang)}</button>{/each}</div></div>
      </div>
      <div class="two">
        <div class="f"><label for="ep-expect">{$t('ep.f.expect')}</label><input id="ep-expect" type="text" inputmode="numeric" bind:value={expect} maxlength="3" />{@render problem('expect')}</div>
        <div class="f"><label for="ep-contains">{$t('ep.f.contains')}</label><input id="ep-contains" type="text" bind:value={contains} maxlength="200" placeholder={$t('ep.f.contains_ph')} />{@render problem('contains')}</div>
      </div>
      <div class="f">
        <span id="ep-days">{$t('ep.f.cert_days')}</span>
        <div class="chips" role="group" aria-labelledby="ep-days">
          {#each [30, 14, 7, 3] as n}<button type="button" aria-pressed={days.includes(n)} onclick={() => (days = toggle(days, n))}>{$t('ep.f.days', { n: num(n, $lang) })}</button>{/each}
        </div>
      </div>
      <div class="test">
        <button type="button" class="btn" disabled={!self || testing || !url.trim()} onclick={test}>{$t(testing ? 'ep.dlg.testing' : 'ep.dlg.test')}</button>
        {#if !self}<span class="muted">{$t('ep.dlg.test_off_hint')}</span>
        {:else if line}<span class="res" class:ok={line.ok} class:no={!line.ok} role="status">{line.text}</span>{/if}
      </div>
    </form>
  {/if}
  {#if error && !at}<p class="bad" role="alert">{$errText(error)}</p>{/if}

  {#snippet footer()}
    <div class="foot">
      {#if confirming}
        <button type="button" class="btn" disabled={busy} onclick={() => (confirming = false)}>{$t('action.cancel')}</button>
        <button type="button" class="btn danger" disabled={busy} onclick={remove}>{$t('ep.dlg.delete')}</button>
      {:else}
        {#if first}<button type="button" class="btn danger left" onclick={() => { error = null; confirming = true; }}>{$t('ep.dlg.delete')}</button>{/if}
        <button type="button" class="btn" onclick={() => (open = false)}>{$t('action.cancel')}</button>
        <button type="submit" form="ep-form" class="btn primary" disabled={busy}>{$t('ep.dlg.save')}</button>
      {/if}
    </div>
  {/snippet}
</Dialog>

<style>
  form { display: flex; flex-direction: column; gap: 16px; }
  .two { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px 14px; align-items: start; }
  .f { display: flex; flex-direction: column; gap: 6px; min-width: 0; font-size: 0.8125rem; }
  .f > label, .f > span { font-weight: 500; }
  input { width: 100%; min-height: var(--touch); }
  input.addr { font-family: var(--mono); }
  .chips { display: flex; flex-wrap: wrap; gap: 8px; }
  .chips button { min-height: var(--touch); padding: 0 16px; border: 1px solid var(--line-strong); border-radius: var(--r-ctl); background: none; font-size: 0.875rem; cursor: pointer; overflow-wrap: anywhere; }
  .chips button[aria-pressed='true'] { background: var(--seg-on); border-color: var(--accent); color: var(--accent-text); font-weight: 600; }
  .seg { display: flex; min-height: var(--touch); }
  .seg button { flex: 1 1 0; }
  small { font-size: 0.8125rem; line-height: 1.2rem; }
  .test { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; min-height: var(--touch); font-size: 0.875rem; }
  .btn { min-height: var(--touch); }
  .res { font-weight: 500; min-width: 0; overflow-wrap: anywhere; }
  .res.ok { color: var(--ok-text); }
  .res.no, .bad { color: var(--err); }
  .bad { font-size: 0.8125rem; margin: 0; }
  .confirm { margin: 0; font-size: 0.875rem; }
  .foot { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 10px; width: 100%; }
  .left { margin-right: auto; }
  .btn.danger { border-color: var(--err); color: var(--err); }
  @media (max-width: 560px) { .two { grid-template-columns: minmax(0, 1fr); } }
</style>
