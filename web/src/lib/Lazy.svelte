<!-- A page loaded when first needed (stage 66; pages.js): the skeleton until its file is there, the error state when it
     cannot be loaded (after one reload, which picks up a new release). A loaded page is drawn at once, without a skeleton.
     `bare`: no skeleton (sign-in screens and dialogs). Other props are passed on to the page. -->
<script>
  import { onMount, untrack } from 'svelte';
  import { pages } from '../pages.js';
  import { shouldReload } from './lazy.js';
  import Skeleton from './Skeleton.svelte';
  import ErrorState from './ErrorState.svelte';

  let { of, bare = false, ...rest } = $props();
  const name = untrack(() => of);
  let Page = $state.raw(pages.cached(name)), failed = $state(false);

  onMount(() => {
    if (Page) return;
    let alive = true;
    rest.onready?.(false);
    pages.load(name).then((c) => {
      if (!alive) return;
      rest.onready?.(true);   // a page that loads data says so again itself
      Page = c;
    }, () => {
      if (!alive) return;
      let last = null;
      try { last = sessionStorage.getItem('reload_at'); sessionStorage.setItem('reload_at', String(Date.now())); } catch { last = Date.now(); }
      if (shouldReload(last, Date.now())) location.reload();
      else { failed = true; rest.onready?.(true); }
    });
    return () => { alive = false; };
  });
</script>

{#if Page}<Page {...rest} />
{:else if failed}<ErrorState onretry={() => location.reload()} />
{:else if !bare}<Skeleton />{/if}
