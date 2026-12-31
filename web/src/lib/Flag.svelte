<!-- Country flag (Stage 64): a fixed box, 20x15 or 24x18, with a 1 px ring. The SVG files come from our own server (/flags,
     copied from flag-icons at build time). Next to a country name the image has no alternative text; alone, `name` is it.
     An unknown country (or a missing file) is an empty box of the same size, so rows stay aligned. -->
<script>
  let { cc = null, size = 20, name = '' } = $props();
  const code = $derived(/^[A-Za-z]{2}$/.test(cc || '') && cc.toUpperCase() !== 'XX' ? cc.toLowerCase() : null);
  let missing = $state(null);
</script>

<span class="flag" class:big={size === 24} title={name || undefined} role={name && (!code || missing === code) ? 'img' : undefined} aria-label={name && (!code || missing === code) ? name : undefined}>
  {#if code && missing !== code}<img src="/flags/{code}.svg" alt={name} width={size} height={size === 24 ? 18 : 15} loading="lazy" onerror={() => (missing = code)} />{/if}
</span>

<style>
  .flag { display: inline-block; flex: none; width: 20px; height: 15px; border-radius: 2px; overflow: hidden; vertical-align: middle; }
  .flag:has(img) { box-shadow: 0 0 0 1px color-mix(in srgb, var(--fg) 18%, transparent); }
  .flag.big { width: 24px; height: 18px; border-radius: 3px; }
  img { display: block; width: 100%; height: 100%; object-fit: cover; }
</style>
