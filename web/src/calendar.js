// Pure logic of the calendar (lib/Calendar.svelte): month matrix (Monday first), moving by day and month, and the index of the
// log days of a folder list (stage 65). Days are 'YYYY-MM-DD', months 'YYYY-MM'; all arithmetic is in UTC, so no time zone applies.
// Tested in tests/test_calendar.mjs.
import { logDay, SPARSE_LINES } from './format.js';

const iso = (d) => d.toISOString().slice(0, 10);
const parse = (s) => new Date(`${s}T00:00:00Z`);

export const monthOf = (day) => day.slice(0, 7);
export const addDays = (day, n) => { const d = parse(day); d.setUTCDate(d.getUTCDate() + n); return iso(d); };
export const shiftMonth = (ym, n) => { const d = parse(`${ym}-01`); d.setUTCMonth(d.getUTCMonth() + n); return iso(d).slice(0, 7); };
export const daysIn = (ym) => +addDays(`${shiftMonth(ym, 1)}-01`, -1).slice(8);
/** The same day of the month n months away, or that month's last day when it is shorter. */
export const addMonths = (day, n) => { const ym = shiftMonth(monthOf(day), n); return `${ym}-${String(Math.min(+day.slice(8), daysIn(ym))).padStart(2, '0')}`; };
/** 0 = Monday … 6 = Sunday. */
export const weekday = (day) => (parse(day).getUTCDay() + 6) % 7;

/** The 42 cells of a month, Monday first: its days, and null before and after them (days of other months stay blank). */
export function monthCells(ym) {
  const lead = weekday(`${ym}-01`), len = daysIn(ym);
  return Array.from({ length: 42 }, (_, i) => (i >= lead && i < lead + len ? `${ym}-${String(i - lead + 1).padStart(2, '0')}` : null));
}

/** Keyboard of the day grid: the day a key leads to (not yet clamped), or null when the key does not move. */
export function moveDay(day, key) {
  if (key === 'ArrowLeft') return addDays(day, -1);
  if (key === 'ArrowRight') return addDays(day, 1);
  if (key === 'ArrowUp') return addDays(day, -7);
  if (key === 'ArrowDown') return addDays(day, 7);
  if (key === 'PageUp') return addMonths(day, -1);
  if (key === 'PageDown') return addMonths(day, 1);
  if (key === 'Home') return addDays(day, -weekday(day));
  if (key === 'End') return addDays(day, 6 - weekday(day));
  return null;
}

/** Keep a day inside the months from `min`'s to `max`'s (either may be null): the calendar does not show months outside them. */
export function clampDay(day, min, max) {
  if (min && monthOf(day) < monthOf(min)) return `${monthOf(min)}-01`;
  if (max && monthOf(day) > monthOf(max)) return `${monthOf(max)}-${String(daysIn(monthOf(max))).padStart(2, '0')}`;
  return day;
}

/** The log days of a folder list (API shape, any order). `days` ascending; `months` = 'YYYY-MM' -> days with logs in it. */
export function logIndex(folders) {
  const byDay = new Map();
  for (const f of folders) if (/^\d{4}-\d{2}-\d{2}$/.test(f.folder)) byDay.set(logDay(f.folder), f);
  const days = [...byDay.keys()].sort();
  const months = new Map();
  for (const d of days) months.set(monthOf(d), (months.get(monthOf(d)) || 0) + 1);
  return { byDay, days, months, first: days[0] ?? null, last: days.at(-1) ?? null };
}

/** The nearest day with logs before (-1) or after (+1) `day`, or null. */
export function stepDay(index, day, dir) {
  const { days } = index;
  let lo = 0, hi = days.length;   // lo: first position with days[lo] >= day
  while (lo < hi) { const mid = (lo + hi) >> 1; if (days[mid] < day) lo = mid + 1; else hi = mid; }
  return (dir < 0 ? days[lo - 1] : days[days[lo] === day ? lo + 1 : lo]) ?? null;
}

/** Share of corrupt files from which a day counts as incomplete: full folders often have 1-3 files with corrupt lines (SPARSE_LINES). */
export const CORRUPT_SHARE = 0.2;

/** What a folder's day is: 'incomplete' (corrupt files and hardly any lines, or many corrupt files) | 'empty' (no lines, nothing corrupt) |
 *  'latest' | 'complete'. */
export function dayState(folder, latest) {
  const { lines = 0, files = 0, files_corrupt: corrupt = 0 } = folder;
  if (corrupt > 0 && (lines < SPARSE_LINES || corrupt >= CORRUPT_SHARE * files)) return 'incomplete';
  if (!folder.lines) return 'empty';
  return latest ? 'latest' : 'complete';
}
