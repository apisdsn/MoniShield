// Loading a part of the app when it is first needed (stage 66). The pure parts are tested in tests/test_lazy.mjs.

/** A file that cannot be loaded usually means a new release replaced it: reload the page, but not twice in a minute. */
export const shouldReload = (last, now) => !(now - Number(last || 0) < 60000);

/** importers: {name: () => import(…)}. -> {cached(name): component | null, load(name): Promise<component>}; a failed
 *  import is tried again on the next call. */
export function registry(importers) {
  const done = new Map(), busy = new Map();
  return {
    cached: (name) => done.get(name) ?? null,
    load(name) {
      if (done.has(name)) return Promise.resolve(done.get(name));
      if (!busy.has(name)) busy.set(name, importers[name]().then((m) => { done.set(name, m.default); return m.default; }).finally(() => busy.delete(name)));
      return busy.get(name);
    },
  };
}
