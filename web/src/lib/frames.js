// Frame time of the animations (stage 66): an animation gives every animation frame to its guard, which lowers the rate the
// animation draws at when the page cannot keep up, instead of blocking the page. The pure parts are tested in
// tests/test_frames.mjs.

export const FLOW_RATES = [30, 15, 0];   // steps per second; 0 = static
export const SPIN_RATES = [30, 0];

/** `sample(now)` takes the time of each animation frame and returns true when the rate changed. A window of `windowMs`
 *  with an average frame longer than `slowMs` lowers the rate one level. The first `warmMs` are not judged (the page is
 *  still loading), nor is a gap longer than `gapMs` (hidden tab, sleeping computer). `pause()` forgets the window: call
 *  it when the animation stops for a while. `force()` is the user's own choice: full rate, never lowered again. */
export function frameGuard({ rates = FLOW_RATES, slowMs = 1000 / 24, windowMs = 2000, warmMs = 0, gapMs = 1000 } = {}) {
  let level = 0, forced = false, last = null, born = null, sum = 0, n = 0;
  const forget = () => { sum = 0; n = 0; };
  return {
    get rate() { return rates[level]; },
    sample(now) {
      const dt = last === null ? null : now - last;
      last = now;
      born ??= now;
      if (forced || dt === null || level >= rates.length - 1) return false;
      if (dt > gapMs || now - born < warmMs) { forget(); return false; }
      sum += dt; n++;
      if (sum < windowMs) return false;
      const slow = sum / n > slowMs;
      forget();
      if (slow) level++;
      return slow;
    },
    pause() { last = null; forget(); },
    force() { level = 0; forced = true; forget(); },
  };
}

// While a globe turns, the whole map is drawn again for every step: frames are long because of that, not because of the
// small animations, which are not judged then (their guards must not freeze them for it).
const turning = new Set();
export const setTurning = (who, on) => (on ? turning.add(who) : turning.delete(who));
export const globeTurns = () => turning.size > 0;

/** Is a step due? `rate` steps per second, with a little slack for the jitter of animation frames. */
export const due = (now, last, rate) => rate > 0 && now - last >= 1000 / rate - 4;

// what lies over the page and makes a turning globe wasted work
const OVERLAYS = 'dialog[open], [role="dialog"], [role="menu"], [role="combobox"][aria-expanded="true"], .backdrop';
export const overlayOpen = () => !!document.querySelector(OVERLAYS);

/** Holds while the user scrolls, zooms, presses or types: `busy(now)` is true until `ms` after the last such event.
 *  -> {busy, stop} */
export function userActivity(ms = 300) {
  const events = ['scroll', 'wheel', 'resize', 'pointerdown', 'keydown', 'touchmove'];
  let until = 0;
  const mark = () => { until = performance.now() + ms; };
  for (const e of events) window.addEventListener(e, mark, { capture: true, passive: true });
  return {
    busy: (now) => now < until,
    stop: () => { for (const e of events) window.removeEventListener(e, mark, { capture: true }); },
  };
}
