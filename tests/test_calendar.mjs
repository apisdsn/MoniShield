// Pure logic of the calendar (web/src/calendar.js, stage 65).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { addDays, addMonths, clampDay, dayState, daysIn, logIndex, monthCells, moveDay, shiftMonth, stepDay, weekday } from '../web/src/calendar.js';
import { folderOfDay } from '../web/src/format.js';

const folder = (day, extra = {}) => ({ folder: folderOfDay(day), lines: 100, files_corrupt: 0, ...extra });

test('month matrix: Monday first, always 42 cells, other months blank', () => {
  const dec = monthCells('2026-12');                    // 1 Dec 2026 is a Tuesday
  assert.equal(dec.length, 42);
  assert.deepEqual(dec.slice(0, 3), [null, '2026-12-01', '2026-12-02']);
  assert.equal(dec.filter(Boolean).length, 31);
  assert.equal(dec.indexOf('2026-12-31'), 31);
  assert.ok(dec.slice(32).every((d) => d === null));
  assert.equal(monthCells('2026-02').filter(Boolean).length, 28);   // starts on a Sunday
  assert.equal(monthCells('2026-02').indexOf('2026-02-01'), 6);
  assert.equal(monthCells('2028-02').filter(Boolean).length, 29);
  assert.equal(monthCells('2027-02').length, 42);       // four full weeks still take six rows
});

test('days and months', () => {
  assert.equal(addDays('2026-12-31', 1), '2027-01-01');
  assert.equal(shiftMonth('2026-12', 1), '2027-01');
  assert.equal(shiftMonth('2026-01', -1), '2025-12');
  assert.equal(daysIn('2026-12'), 31);
  assert.equal(addMonths('2026-01-31', 1), '2026-02-28');
  assert.equal(addMonths('2026-03-31', -1), '2026-02-28');
  assert.equal(weekday('2026-12-07'), 0);
  assert.equal(weekday('2026-12-13'), 6);
});

test('keyboard moves', () => {
  const d = '2026-12-16';                               // a Wednesday
  const to = (k) => moveDay(d, k);
  assert.deepEqual(['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown'].map(to), ['2026-12-15', '2026-12-17', '2026-12-09', '2026-12-23']);
  assert.deepEqual(['PageUp', 'PageDown', 'Home', 'End'].map(to), ['2026-11-16', '2027-01-16', '2026-12-14', '2026-12-20']);
  assert.equal(to('a'), null);
});

test('the focus stays in the months that can be shown', () => {
  assert.equal(clampDay('2026-07-31', '2026-08-10', '2026-12-29'), '2026-08-01');
  assert.equal(clampDay('2027-01-05', '2026-08-10', '2026-12-29'), '2026-12-31');
  assert.equal(clampDay('2026-08-02', '2026-08-10', '2026-12-29'), '2026-08-02');
  assert.equal(clampDay('1990-01-01', null, null), '1990-01-01');
});

test('index of log days: none and one folder', () => {
  const none = logIndex([]);
  assert.deepEqual([none.first, none.last, none.days.length, none.months.size], [null, null, 0, 0]);
  assert.equal(stepDay(none, '2026-12-29', -1), null);
  assert.equal(stepDay(none, '2026-12-29', 1), null);
  const one = logIndex([folder('2026-12-29')]);
  assert.deepEqual([one.first, one.last, one.days.length], ['2026-12-29', '2026-12-29', 1]);
  assert.equal(stepDay(one, '2026-12-29', -1), null);
  assert.equal(stepDay(one, '2026-12-29', 1), null);
});

test('index of log days: 800 folders over three years, with gaps', () => {
  const days = [];
  for (let d = '2024-01-01', i = 0; days.length < 800; d = addDays(d, 1), i++) if (i % 9 !== 4 && i % 31 !== 0) days.push(d);
  const index = logIndex([...days].reverse().map((d) => folder(d)));
  assert.deepEqual(index.days, days);
  assert.deepEqual([index.first, index.last], [days[0], days[799]]);
  assert.ok(index.last > '2026-01-01');
  assert.equal([...index.months.values()].reduce((a, n) => a + n, 0), 800);
  assert.equal(index.months.get('2024-02'), days.filter((d) => d.startsWith('2024-02')).length);
  assert.equal(stepDay(index, days[10], -1), days[9]);
  assert.equal(stepDay(index, days[10], 1), days[11]);
  const gap = addDays(days[0], -1);                     // a day without logs: the nearest ones around it
  assert.equal(stepDay(index, gap, 1), days[0]);
  assert.equal(stepDay(index, gap, -1), null);
  const missing = addDays(days[2], 1);
  assert.ok(!index.byDay.has(missing));
  assert.deepEqual([stepDay(index, missing, -1), stepDay(index, missing, 1)], [days[2], days[3]]);
});

test('states of a day', () => {
  assert.equal(dayState({ lines: 10, files_corrupt: 0 }, false), 'complete');
  assert.equal(dayState({ lines: 10, files_corrupt: 0 }, true), 'latest');
  assert.equal(dayState({ lines: 10, files: 18, files_corrupt: 2 }, true), 'incomplete');
  assert.equal(dayState({ lines: 312480, files: 18, files_corrupt: 3 }, false), 'complete');     // a few corrupt files are normal in a full folder
  assert.equal(dayState({ lines: 312480, files: 18, files_corrupt: 4 }, false), 'incomplete');
  assert.equal(dayState({ lines: 0, files_corrupt: 2 }, false), 'incomplete');
  assert.equal(dayState({ lines: 0, files_corrupt: 0 }, true), 'empty');
});
