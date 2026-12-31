<!-- Configuration pop-ups (owner request 2026-10-08): every part of the former Configuration page opens from the
     sidebar group "Configuration" as a dialog over the current page, instead of one long page. openConfig(section)
     with section = storage | kafka | maxmind | smtp | notif | blocklist | retention | public | server. The old addresses
     #/admin/konfigurasi and #/admin/notifikasi open the matching dialog (App.svelte). Admin only. -->
<script module>
  import { writable } from 'svelte/store';
  import { pages } from '../pages.js';
  export const CONFIG = [
    { id: 'storage', icon: 'bucket' }, { id: 'kafka', icon: 'broker' }, { id: 'maxmind', icon: 'globe' }, { id: 'smtp', icon: 'mail' },
    { id: 'notif', icon: 'bell' }, { id: 'blocklist', icon: 'ban' }, { id: 'retention', icon: 'archive' }, { id: 'public', icon: 'globe' }, { id: 'server', icon: 'key' },
  ];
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
