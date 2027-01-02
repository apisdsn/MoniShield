<!-- Configuration pop-ups (owner request 2026-10-08): every part of the former Configuration page opens as a dialog over the
     current page, instead of one long page. They are listed on /configuration (menu.js, stage 71). openConfig(section)
     with section = storage | kafka | maxmind | smtp | notif | blocklist | retention | public | server. The old addresses
     /admin/configuration and /admin/notifications open the matching dialog over /configuration (App.svelte). Admin only. -->
<script module>
  import { writable } from 'svelte/store';
  import { pages } from '../pages.js';
  export const configOpen = writable(null);
  // the dialog opens when its form is loaded, so that the first field can take the focus
  export function openConfig(id) { pages.load('config').finally(() => configOpen.set(id)); }
</script>

<script>
  import { t } from '../i18n.js';
  import Dialog from './Dialog.svelte';
  import Lazy from './Lazy.svelte';
  let { returnFocus = null } = $props();

  let open = $state(false), shown = $state(null);
  $effect(() => { open = !!$configOpen; if ($configOpen) shown = $configOpen; });
</script>

<Dialog bind:open title={shown ? $t(`nav.cfg.${shown}`) : ''} wide onclose={() => configOpen.set(null)} {returnFocus}>
  {#if open && shown}{#key shown}<Lazy of="config" bare only={shown} embedded />{/key}{/if}
</Dialog>
