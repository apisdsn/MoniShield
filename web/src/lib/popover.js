// Placement of a calendar popover (stage 65). The popover is position: absolute inside the box of its control, so it moves with
// it; this action only sets `left`, `width` and `max-height` so that it never leaves the window. Rectangles come in screen pixels
// and styles are CSS pixels: the two differ by the app's zoom (scale.js).
import { uiZoom } from '../scale.js';

const EDGE = 8;                  // gap kept to the window edges (CSS px)
const WIDTH = 344;
const PHONE = 480;               // up to here the popover is as wide as the header row

/** options: { anchor: () => element, row?: () => element (phones: take its width), align: 'center' | 'start', fit: boolean }.
 *  `fit`: the control stays on screen while the page scrolls (header), so the popover ends at the window's bottom edge;
 *  otherwise the page scrolls to it and only the window's height limits it. */
export function place(node, options) {
  const run = () => {
    const anchor = options.anchor?.();
    if (!anchor) return;
    const z = uiZoom();
    const view = document.documentElement.getBoundingClientRect().width || window.innerWidth;
    const row = window.innerWidth <= PHONE ? options.row?.() : null;
    const a = (row || anchor).getBoundingClientRect();
    node.style.left = '0px';
    node.style.width = `${row ? a.width / z : Math.min(WIDTH, view / z - 2 * EDGE)}px`;
    node.style.maxHeight = '';
    const r = node.getBoundingClientRect();
    const wanted = row ? a.left : options.align === 'start' ? a.left : a.left + (a.width - r.width) / 2;
    const left = row ? wanted : Math.max(EDGE * z, Math.min(wanted, view - EDGE * z - r.width));
    node.style.left = `${(left - r.left) / z}px`;
    const room = options.fit ? window.innerHeight - r.top : window.innerHeight;
    node.style.maxHeight = `${Math.max(200, room / z - EDGE)}px`;
  };
  run();
  // a popover in the page (not in the sticky header) may reach below the window: bring it into view once
  if (!options.fit) node.scrollIntoView({ block: 'nearest' });
  window.addEventListener('resize', run);
  return { destroy: () => window.removeEventListener('resize', run) };
}
