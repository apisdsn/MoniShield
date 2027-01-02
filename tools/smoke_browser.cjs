// Browser smoke test (CI job "Browser smoke test"): signs in to the server of tools/smoke_server.py, changes the forced
// first password, then opens every page for all data sources (S3, Kafka, collector) and both languages. A page fails when the
// browser throws a script error, the server answers 5xx, the page shows its error card, or it does not finish loading.
//
//   node tools/smoke_browser.cjs [base URL, default http://127.0.0.1:8777] [folder for failure screenshots]
const { chromium } = require('playwright');

const BASE = process.argv[2] || 'http://127.0.0.1:8777';
const SHOTS = process.argv[3] || '';
const PW0 = 'smoke-test-first-password', PW1 = 'Smoke-Test-Second-Password-2026!';
const PAGES = ['services', 'configuration', 'overview', 'command-center', 'incidents', 'trends', 'security', 'root-causes', 'availability', 'pods', 'business', 'tracing', 'raw-logs',
  'services/event-api', 'servers', 'endpoints', 'collectors', 'admin/log-formats', 'admin/analysis', 'admin/users', 'admin/ingest', 'admin/configuration', 'admin/notifications'];
const RUNS = [{ lang: 'id', source: '' }, { lang: 'id', source: 'kafka' }, { lang: 'id', source: 'collector' }, { lang: 'en', source: '' }];

(async () => {
  // software WebGL (bundled SwiftShader): the maps draw in a headless browser too, so a broken map shows up here
  const browser = await chromium.launch({ args: ['--use-gl=angle', '--use-angle=swiftshader', '--ignore-gpu-blocklist'] });
  const page = await (await browser.newContext({ viewport: { width: 1280, height: 900 } })).newPage();
  let problems = [];
  const apiUrls = [];   // every /api request of the signed-in page: no host, service or namespace may stand in one
  page.on('request', (r) => { if (r.url().includes('/api/')) apiUrls.push(r.url()); });
  page.on('pageerror', (e) => problems.push(`script error: ${e.message}`));
  page.on('response', (r) => { if (r.status() >= 500) problems.push(`${r.status()} ${r.request().method()} ${r.url().replace(BASE, '')}`); });

  // public home page (no sign-in), on a wide screen and on a phone: renders, reads the public map, no sideways scroll
  // the Servers tab of the home page preview: one server on show (its card beside the Server Details card), eight tiles, six charts, nothing cut or sideways
  for (const width of [1440, 1280, 390]) {
    const pp = await (await browser.newContext({ viewport: { width, height: 900 }, isMobile: width < 800, hasTouch: width < 800 })).newPage();
    await pp.goto(BASE + '/');
    await pp.waitForSelector('#pv-tab-servers');
    await pp.locator('#pv-tab-servers').click();
    await pp.waitForTimeout(500);
    const root = width < 760 ? '.phone' : '.win';
    const r = await pp.evaluate((root) => {
      const q = (s) => [...document.querySelectorAll(`${root} ${s}`)].filter((e) => e.getClientRects().length);
      const h = (els) => els.map((e) => Math.round(e.getBoundingClientRect().height));
      const cut = q('.tile > span').filter((e) => e.scrollWidth > e.clientWidth).map((e) => `${e.textContent} (${e.scrollWidth} > ${e.clientWidth})`);
      const card = q('.hc')[0], dtc = q('.dtc')[0];
      return { tiles: h(q('.tile')), charts: q('.chart').length, chartH: h(q('.chart')), cut, over: document.documentElement.scrollWidth - document.documentElement.clientWidth,
               beside: card && dtc ? Math.abs(card.getBoundingClientRect().top - dtc.getBoundingClientRect().top) < 2 : null, cardH: card && Math.round(card.getBoundingClientRect().height), dtcH: dtc && Math.round(dtc.getBoundingClientRect().height) };
    }, root);
    const want = width < 760 ? 2 : 6;
    if (r.tiles.length !== 8 || new Set(r.tiles).size !== 1) throw new Error(`home preview Servers at ${width}: tiles ${JSON.stringify(r.tiles)}`);
    if (r.charts !== want || new Set(r.chartH).size !== 1) throw new Error(`home preview Servers at ${width}: charts ${r.charts} (want ${want}), heights ${JSON.stringify(r.chartH)}`);
    if (r.cut.length) throw new Error(`home preview Servers at ${width}: tile text is cut: ${r.cut.join('; ')}`);
    if (r.over > 0) throw new Error(`home preview Servers at ${width}: sideways scroll by ${r.over}px`);
    if (width >= 1101 && (!r.beside || Math.abs(r.cardH - r.dtcH) > 1)) throw new Error(`home preview Servers at ${width}: the host card (${r.cardH}px) and the details card (${r.dtcH}px) are not side by side at one height`);
    await pp.close();
  }
  console.log('ok   home page preview, Servers tab: host card beside the details card, 8 tiles, six charts (two on a phone), nothing cut, no sideways scroll at 1440, 1280 and 390 px');
  for (const width of [1280, 360]) {
    const hp = await (await browser.newContext({ viewport: { width, height: 800 }, isMobile: width < 800, hasTouch: width < 800 })).newPage();
    const errs = [];
    hp.on('pageerror', (e) => errs.push(e.message));
    // console errors too (a map worker that fails to load is only logged). "Failed to load resource" lines are left out: server
    // errors are caught as 5xx answers above, the 401 is the page asking whether you are signed in, and CI has no map files (404)
    hp.on('console', (m) => { if (m.type() === 'error' && !/^Failed to load resource/.test(m.text())) errs.push(m.text().slice(0, 200)); });
    const mapAnswer = hp.waitForResponse((r) => r.url().endsWith('/api/v1/public/map'));
    await hp.goto(BASE + '/');
    await hp.waitForSelector('#home-h1');
    const st = (await mapAnswer).status();
    await hp.waitForTimeout(800);
    const wide = await hp.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    // the map loads only near the screen (and not before): scroll to it, then it really draws (MapLibre loaded, WebGL canvas)
    let drawn = true;
    if (await hp.locator('#home-map').count()) {
      const early = await hp.locator('#home-map canvas').count();
      await hp.locator('#home-map').scrollIntoViewIfNeeded();
      drawn = await hp.locator('#home-map canvas').first().waitFor({ timeout: 15000 }).then(() => true, () => false);
      if (early && width >= 800) errs.push('the map loaded before it came near the screen');
    }
    // the dashboard preview tabs switch the page shown (Security, Command Center, back to Overview)
    for (const id of ['security', 'command-center', 'servers', 'overview']) {
      await hp.locator(`#pv-tab-${id}`).click();
      if ((await hp.locator(`#pv-tab-${id}`).getAttribute('aria-selected')) !== 'true') errs.push(`preview tab ${id} not selected`);
    }
    await hp.locator('#pv-tab-overview').press('ArrowRight');
    if ((await hp.locator('#pv-tab-security').getAttribute('aria-selected')) !== 'true') errs.push('preview tabs: the arrow key does not move to the next tab');
    // "Connect a server": the platform tabs switch the commands (from collectors.js), arrow keys move, and only the command box scrolls
    await hp.locator('#home-collector').scrollIntoViewIfNeeded();
    for (const [id, want] of [['windows', 'install.ps1'], ['kubernetes', 'helm upgrade --install'], ['docker', 'install.sh'], ['linux', 'install.sh']]) {
      await hp.locator(`#col-tab-${id}`).click();
      const txt = await hp.locator('#col-panel').innerText();
      if ((await hp.locator(`#col-tab-${id}`).getAttribute('aria-selected')) !== 'true' || !txt.includes(want) || (id !== 'kubernetes' && !txt.includes('ingest.example.com'))) errs.push(`collector tab ${id}: selected or commands wrong`);
    }
    await hp.locator('#col-tab-linux').press('ArrowRight');
    if ((await hp.locator('#col-tab-docker').getAttribute('aria-selected')) !== 'true') errs.push('collector tabs: the arrow key does not move to the next tab');
    await hp.locator('#col-tab-windows').click();
    // "Getting Started": five tabs switch the step shown, arrow keys move, the buttons are disabled at the ends
    await hp.locator('#home-start').scrollIntoViewIfNeeded();
    for (const i of [3, 5, 1]) {
      await hp.locator(`#gs-tab-${i}`).click();
      if ((await hp.locator(`#gs-tab-${i}`).getAttribute('aria-selected')) !== 'true' || !(await hp.locator('#gs-panel h3').innerText()).trim()) errs.push(`getting started tab ${i} not selected`);
    }
    if (!(await hp.locator('#gs-panel .gact .btn').first().isDisabled())) errs.push('getting started: Previous Step is not disabled at the first step');
    await hp.locator('#gs-tab-1').press('ArrowRight');
    if ((await hp.locator('#gs-tab-2').getAttribute('aria-selected')) !== 'true') errs.push('getting started: the arrow key does not move to the next tab');
    await hp.locator('#gs-panel .gact .btn.primary').click();
    if ((await hp.locator('#gs-tab-3').getAttribute('aria-selected')) !== 'true') errs.push('getting started: Next Step does not move on');
    // one height and centre line per row of controls: preview tabs, platform tabs and the preview header (wide); 44 px targets on a phone
    const rows = await hp.evaluate((phone) => {
      const out = [], vis = (e) => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
      for (const sel of ['.pv .tabs', '.plats', '.pv .hd .tools', '.gact']) for (const bar of document.querySelectorAll(sel)) {
        const kids = [...bar.children].filter(vis).map((e) => e.getBoundingClientRect());
        const top = Math.min(...kids.map((r) => r.top)), line = kids.filter((r) => Math.abs(r.top - top) < 8);
        const hs = line.map((r) => r.height), cs = line.map((r) => r.top + r.height / 2);
        if (Math.max(...hs) - Math.min(...hs) > 1.01 || Math.max(...cs) - Math.min(...cs) > 1.01) out.push(`${sel}: heights ${hs.map(Math.round)}`);
      }
      if (phone) for (const e of document.querySelectorAll('.pv .tabs button, .plats button, .gsteps button, .gact .btn, .guide, .top a.btn, .menubtn, .top .icon-btn')) { const r = e.getBoundingClientRect(); if (vis(e) && (r.width < 43.5 || r.height < 43.5)) out.push(`target ${e.className || e.textContent.trim()} ${Math.round(r.width)}x${Math.round(r.height)}`); }
      const glyph = [...document.querySelectorAll('.pv .tabs button, .plats button, .menubtn, .top .icon-btn')].filter((e) => /^[×✕✖▲▼◀▶⌄☰]+$/u.test(e.innerText.trim()));
      if (glyph.length) out.push('glyph used as an icon');
      const box = document.querySelector('#col-panel');
      if (box && box.scrollWidth <= box.clientWidth && phone) out.push('the command box does not scroll inside itself on a phone');
      return out;
    }, width < 800);
    if (rows.length) errs.push(`home page consistency: ${rows.join(' | ')}`);
    if (errs.length || st !== 200 || wide > 0 || !drawn) throw new Error(`home page at ${width}px: errors ${errs.join('; ')} map ${st} overflow ${wide}px drawn ${drawn}`);
    await hp.context().close();
    console.log(`ok   home page at ${width}px`);
  }

  // robots.txt: the home page may be indexed, the dashboard and the API not
  const robots = await (await browser.newContext()).request.get(BASE + '/robots.txt');
  if (robots.status() !== 200 || !/Disallow: \/api\//.test(await robots.text())) throw new Error(`robots.txt: ${robots.status()}`);
  console.log('ok   robots.txt');

  // sign-in page and home page: a language menu and a theme button (44 x 44, line icons, no emoji),
  // the menu stays on the screen on a phone, Esc closes it and the focus returns to its button
  for (const [path, width] of [['/login', 1280], ['/login', 320], ['/', 390]]) {
    const lp = await (await browser.newContext({ viewport: { width, height: 800 } })).newPage();
    await lp.goto(BASE + path);
    await lp.waitForSelector('.lbtn');
    const m = await lp.evaluate(() => {
      const l = document.querySelector('.lbtn').getBoundingClientRect(), t = document.querySelector('.icon-btn[aria-pressed]').getBoundingClientRect();
      const text = document.querySelector('.lbtn').parentElement.parentElement.innerText + document.querySelector('.icon-btn[aria-pressed]').innerText;
      return { l: [l.width, l.height], t: [t.width, t.height], seg: !!document.querySelector('.seg[role=radiogroup]'), emoji: /\p{Extended_Pictographic}/u.test(text), over: document.documentElement.scrollWidth - innerWidth };
    });
    if (m.t[0] !== 44 || m.t[1] !== 44 || m.l[1] !== 44 || m.seg || m.emoji || m.over > 0) throw new Error(`${path} at ${width}px: controls ${JSON.stringify(m)}`);
    await lp.locator('.lbtn').click();
    const r = await lp.locator('#lang-menu').boundingBox();
    if (r.x < 0 || r.x + r.width > width) throw new Error(`${path} at ${width}px: the language menu leaves the screen (${r.x}, ${r.width})`);
    await lp.keyboard.press('Escape');
    if (await lp.locator('#lang-menu').count() || !(await lp.locator('.lbtn').evaluate((b) => document.activeElement === b))) throw new Error(`${path}: Esc did not close the language menu and return the focus`);
    const was = await lp.evaluate(() => document.documentElement.dataset.theme);
    await lp.locator('.icon-btn[aria-pressed]').click();
    if ((await lp.evaluate(() => document.documentElement.dataset.theme)) === was) throw new Error(`${path}: the theme button did not switch the theme`);
    await lp.context().close();
  }
  console.log('ok   sign-in and home page: language menu and theme button');

  // link preview tags of the home page, per language (?lang=, else Accept-Language), and their images
  const req = (await browser.newContext()).request;
  for (const [q, hdr, want] of [['/', 'id-ID', 'id'], ['/?lang=en', 'id-ID', 'en'], ['/', 'en-US,en;q=0.9', 'en']]) {
    const body = await (await req.get(BASE + q, { headers: { 'Accept-Language': hdr } })).text();
    if (!body.includes(`og-${want}.png`) || !body.includes(`<html lang="${want}"`)) throw new Error(`link preview of ${q} (${hdr}) is not "${want}"`);
  }
  for (const l of ['id', 'en']) {
    const img = await req.get(BASE + `/og-${l}.png`);
    if (img.status() !== 200 || img.headers()['content-type'] !== 'image/png') throw new Error(`og-${l}.png: ${img.status()}`);
  }
  console.log('ok   link preview tags (id, en) and images');

  // signed out: the sign-in page has its own address and returns to the page that was asked for
  await page.goto(BASE + '/security');
  await page.waitForSelector('#u');
  const atLogin = new URL(page.url());
  if (atLogin.pathname + atLogin.search !== '/login?next=%2Fsecurity') throw new Error(`sign-in address is ${atLogin.pathname + atLogin.search}`);
  await page.fill('#u', 'admin'); await page.fill('#p', PW0); await page.click('button[type=submit]');
  await page.waitForSelector('#pw-old');
  await page.fill('#pw-old', PW0); await page.fill('#pw-new', PW1); await page.fill('#pw-again', PW1); await page.click('button[type=submit]');
  await page.waitForSelector('#folder-select');
  if (new URL(page.url()).pathname !== '/security') throw new Error(`after sign-in the address is ${page.url()}`);
  console.log('ok   sign-in at /login?next=… returns to the page asked for');

  // the open list of a select (Raw Logs filters): a solid background and readable text in both themes (Chrome/Edge on
  // Windows draw it with the option colours; a transparent background fell back to white under light text)
  await page.goto(BASE + '/raw-logs');
  await page.waitForSelector('main#main[aria-busy="false"]');
  await page.waitForSelector('main select option', { state: 'attached' });
  for (const th of ['dark', 'light']) {
    const bad = await page.evaluate((th) => {
      document.documentElement.dataset.theme = th;
      const rgb = (s) => (s.match(/[\d.]+/g) || []).map(Number);
      const lum = ([r, g, b]) => { const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }; return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b); };
      const out = [];
      for (const o of document.querySelectorAll('select option:not(:disabled)')) {
        const cs = getComputedStyle(o), bg = rgb(cs.backgroundColor), fg = rgb(cs.color);
        if (bg.length === 4 && bg[3] < 1) { out.push(`${o.textContent}: transparent background`); break; }
        const [a, b] = [lum(fg), lum(bg)].sort((x, y) => y - x);
        if ((a + 0.05) / (b + 0.05) < 4.5) { out.push(`${o.textContent}: contrast ${((a + 0.05) / (b + 0.05)).toFixed(1)}`); break; }
      }
      return out;
    }, th);
    if (bad.length) throw new Error(`select list in the ${th} theme: ${bad.join('; ')}`);
  }
  await page.evaluate(() => { document.documentElement.dataset.theme = localStorage.getItem('theme') === 'light' ? 'light' : 'dark'; });
  console.log('ok   select lists readable in the dark and light themes');

  // user menu (language and theme live here): opens, Esc closes and returns the focus, arrows move from row to row, left/right
  // choose inside a group, a choice switches the language or the theme and keeps the panel open, a click outside closes
  await page.goto(BASE + '/overview');
  await page.waitForSelector('main#main[aria-busy="false"]');
  if (await page.locator('header.top .lbtn, header.top button[aria-pressed]').count()) throw new Error('a language or theme button is left in the header');
  const who = page.locator('button[aria-controls="user-menu"]'), um = page.locator('#user-menu');
  const size = await who.boundingBox();
  if (Math.round(size.width) !== 44 || Math.round(size.height) !== 44 || !(await who.getAttribute('aria-label'))) throw new Error(`user menu button is ${size.width} x ${size.height} or has no name`);
  await who.click();
  if ((await who.getAttribute('aria-expanded')) !== 'true') throw new Error('the user menu did not open');
  await page.keyboard.press('Escape');
  if (await um.count()) throw new Error('Esc did not close the user menu');
  if (!(await who.evaluate((b) => document.activeElement === b))) throw new Error('focus did not return to the user menu button');
  for (const key of ['Enter', ' ', 'ArrowDown', 'ArrowUp']) {
    await who.press(key);
    await um.waitFor();
    if (!(await um.evaluate((m) => m.contains(document.activeElement)))) throw new Error(`user menu opened with "${key}": the focus is not inside`);
    await page.keyboard.press('Escape');
    await um.waitFor({ state: 'detached' });
  }
  await who.click();
  const small = await um.locator('button, a').evaluateAll((es) => es.map((e) => e.getBoundingClientRect()).filter((r) => r.height < 43.5 || r.width < 43.5).length);
  if (small) throw new Error(`user menu: ${small} targets under 44 px`);
  const gone = await um.locator('a[href^="/admin/"]').count();
  if (gone) throw new Error('the settings pages are still in the user menu');
  const want = (await page.evaluate(() => document.documentElement.lang)) === 'en' ? 'id' : 'en';
  await um.locator(`[role=radio][data-v="${want}"]`).click();
  if (await page.evaluate(() => document.documentElement.lang) !== want) throw new Error('the language choice did not switch the language');
  if (!(await um.count())) throw new Error('the user menu closed after a language choice');
  await page.keyboard.press('ArrowLeft');
  if (await page.evaluate(() => document.documentElement.lang) === want) throw new Error('the arrow keys do not choose the language');
  await page.keyboard.press('ArrowDown');
  if (!(await page.evaluate(() => ['light', 'dark'].includes(document.activeElement?.dataset.v)))) throw new Error('the down arrow does not move to the theme row');
  await page.mouse.click(600, 500);
  if (await um.count()) throw new Error('a click outside did not close the user menu');
  await page.evaluate((l) => localStorage.setItem('lang', l), want);
  console.log('ok   user menu (open with Enter, Space and arrows, Esc, language and theme choices, outside click, 44 px)');

  // header controls are one family (44 px, no border, one radius), and a dialog closed with the mouse gives the focus back
  // to its button without a ring (with the keyboard it keeps one)
  await page.goto(BASE + '/overview');
  await page.waitForSelector('main#main[aria-busy="false"]');
  const family = await page.evaluate(() => ['select.src', '.fp .date', 'button[aria-keyshortcuts]', 'header.top .sync', '.who'].map((s) => {
    const e = document.querySelector(s), c = e && getComputedStyle(e), r = e && e.getBoundingClientRect();
    return e && `${s}: ${Math.round(r.height)}px ${c.borderTopWidth === '0px' || c.borderTopColor === 'rgba(0, 0, 0, 0)' ? 'no border' : c.borderTopWidth} ${c.borderTopLeftRadius}`;
  }));
  const kinds = new Set(family.filter(Boolean).map((x) => x.replace(/^[^:]*: /, '')));
  if (kinds.size !== 1 || family.filter(Boolean).length < 4 || ![...kinds][0].startsWith('44px no border')) throw new Error(`header controls differ: ${family.join(' | ')}`);
  const searchBtn = page.locator('button[aria-keyshortcuts]');
  await searchBtn.click();
  await page.keyboard.type('ab');
  await page.locator('dialog[open] button.x').click();
  const ring = () => searchBtn.evaluate((b) => ({ on: document.activeElement === b, ring: getComputedStyle(b).outlineStyle !== 'none' }));
  let st = await ring();
  if (!st.on || st.ring) throw new Error(`search button after closing the dialog with the mouse: focused ${st.on}, ring ${st.ring}`);
  await searchBtn.press('Enter');
  await page.keyboard.press('Escape');
  st = await ring();
  if (!st.on || !st.ring) throw new Error(`search button after closing the dialog with Esc: focused ${st.on}, ring ${st.ring}`);
  console.log('ok   header controls look alike; focus ring only after the keyboard');

  // search: pages and services at once, the server's groups below without moving the chosen row, settings for admins,
  // a dialog setting opens over Configuration, the text stays out of the address
  {
    const dlg = page.locator('dialog.gs'), field = page.locator('#gs-q');
    const groups = () => dlg.locator('.grp').allInnerTexts();
    const chosen = () => dlg.locator('[role=option][aria-selected=true] .lbl').innerText();
    for (let i = 0; i < 3; i++) {   // Ctrl+K right after Esc opens it again
      await page.keyboard.press('Control+k');
      await field.waitFor();
      await page.keyboard.press('Escape');
    }
    await page.keyboard.press('Control+k');
    await field.waitFor();
    const empty = await dlg.locator('[role=option]').count();
    if ((await groups()).length !== 2 || empty < 4 || empty > 6) throw new Error(`search, empty: ${await groups()}, ${empty} rows`);
    const box = await dlg.boundingBox();
    if (Math.round(box.y) !== 72 || box.width > 620) throw new Error(`search panel: ${box.width} px wide at ${box.y} px from the top`);
    await field.fill('in');
    await field.press('ArrowDown');
    const before = await chosen();
    await page.waitForSelector('#gs-list[aria-busy="false"]');
    if ((await chosen()) !== before) throw new Error(`search: the chosen row moved from ${before} to ${await chosen()}`);
    await field.fill('zzzzzz');
    await page.waitForFunction(() => document.querySelector('dialog.gs [role=status]').textContent.trim());
    await field.fill('notif');
    await dlg.locator('[role=option]', { hasText: /Notif/ }).click();
    await page.locator('dialog.dlg[open]').waitFor();
    if (!page.url().includes('/configuration') || page.url().includes('notif')) throw new Error(`search: a setting opened at ${page.url()}`);
    await page.keyboard.press('Escape');
    await page.waitForFunction(() => !document.querySelector('dialog[open]'));
    await page.keyboard.press('Control+k');
    await field.fill('security');
    await field.press('Enter');
    await page.waitForURL(/\/security/);
    if (await page.locator('dialog.gs[open]').count()) throw new Error('search stayed open after Enter');
    await page.waitForFunction(() => document.activeElement?.tagName === 'H1');
    console.log('ok   search (local and server groups, chosen row, settings dialog, focus)');
  }

  // both themes, chosen in the user menu, render the Overview without script errors; the look belongs to the signed-in app only
  const errsBefore = problems.length;
  for (let i = 0; i < 2; i++) {
    const was = await page.evaluate(() => document.documentElement.dataset.theme), next = was === 'dark' ? 'light' : 'dark';
    await who.click();
    await um.locator(`[role=radio][data-v="${next}"]`).click();
    if ((await page.evaluate(() => document.documentElement.dataset.theme)) !== next || (await um.locator(`[data-v="${next}"]`).getAttribute('aria-checked')) !== 'true') throw new Error(`theme choice: ${was} -> ${next}`);
    await page.keyboard.press('Escape');
    await page.waitForTimeout(400);
    await page.locator('main#main[aria-busy="false"]').waitFor();
  }
  if (problems.length !== errsBefore) throw new Error(`errors while switching themes: ${problems.slice(errsBefore).join('; ')}`);
  if ((await page.evaluate(() => document.documentElement.dataset.look)) !== 'sheet' || !(await page.evaluate(() => getComputedStyle(document.body).fontFamily.includes('Geist')))) throw new Error('the signed-in app does not have the sheet look');
  console.log('ok   theme choice (both themes render the Overview)');

  // the shell: menu groups, every menu link opens and is marked, breadcrumb, collapsed rail, drawer, Services and Configuration;
  // no sideways scroll, a one-line header of 44 px controls at every width, in both languages and both themes
  {
    const marked = () => page.locator('#side a[aria-current="page"]').getAttribute('href').then((h) => h.split('?')[0]);
    const open = async (path) => { await page.goto(BASE + path); await page.waitForSelector('main#main[aria-busy="false"]'); };
    await open('/overview');
    if ((await page.locator('#side h2').count()) !== 4 || (await page.locator('#side nav a').count()) !== 15) throw new Error('menu: not four groups and fifteen entries');
    const links = await page.$$eval('#side nav a', (as) => as.map((a) => a.getAttribute('href')));
    for (const href of links) {
      await page.locator(`#side a[href="${href}"]`).click();
      await page.waitForSelector('main#main[aria-busy="false"]');
      if (new URL(page.url()).pathname !== href.split('?')[0] || (await marked()) !== href.split('?')[0]) throw new Error(`menu link ${href}: at ${page.url()}, marked ${await marked()}`);
      if (await page.locator('main [role=alert].box').count()) throw new Error(`error card at ${href}`);
    }
    await open('/services');
    await page.locator('main .tbl a:text-is("event-api")').click();
    await page.waitForSelector('main#main[aria-busy="false"]');
    if (new URL(page.url()).pathname !== '/services/event-api' || (await marked()) !== '/services' || (await page.locator('.crumb .up').getAttribute('href')).split('?')[0] !== '/services'
      || (await page.locator('.crumb .here').innerText()) !== 'event-api') throw new Error('one service: address, marked entry or breadcrumb');
    await open('/services/no-such-service');
    await page.waitForFunction(() => location.pathname === '/services');
    await open('/configuration');
    if ((await page.locator('main .cfg section').count()) !== 5 || (await page.locator('main .cfg a').count()) !== 5 || (await page.locator('main .cfg button').count()) !== 9) throw new Error('Configuration: not five groups, five pages and nine dialogs');
    if (await page.locator('#folder-select, header.top select').count()) throw new Error('Configuration: date picker or source shown');
    const item = page.locator('main .cfg button:has-text("GeoIP")');
    await item.click();
    await page.waitForSelector('dialog[open] #cf-mmid');
    await page.keyboard.press('Escape');
    await page.locator('dialog[open]').waitFor({ state: 'hidden' });
    if (!(await item.evaluate((b) => document.activeElement === b))) throw new Error('Configuration: the focus did not return to the item');
    await page.locator('main .cfg a:has-text("Log Formats"), main .cfg a[href^="/admin/log-formats"]').first().click();
    await page.waitForSelector('main#main[aria-busy="false"]');
    if ((await marked()) !== '/configuration' || (await page.locator('.crumb .up').getAttribute('href')).split('?')[0] !== '/configuration') throw new Error('a settings page does not mark Configuration');
    await open('/admin/notifications');
    await page.waitForSelector('dialog[open]');
    if (new URL(page.url()).pathname !== '/configuration') throw new Error(`/admin/notifications opens over ${page.url()}`);
    await page.keyboard.press('Escape');

    // collapsed rail: icons only, tooltips, remembered
    await open('/overview');
    await page.locator('#side .tog').click();
    await page.waitForTimeout(400);
    await page.reload();
    await page.waitForSelector('main#main[aria-busy="false"]');
    const rail = await page.evaluate(() => ({ w: document.querySelector('#side').getBoundingClientRect().width, untitled: [...document.querySelectorAll('#side nav a')].filter((a) => !a.title).length,
      labels: [...document.querySelectorAll('#side .lbl')].filter((e) => e.getClientRects().length).length, folds: localStorage.getItem('nav-groups') }));
    if (rail.w !== 64 || rail.untitled || rail.labels || rail.folds) throw new Error(`collapsed rail: ${JSON.stringify(rail)}`);
    await page.locator('#side .tog').click();
    await page.waitForTimeout(400);
    if ((await page.evaluate(() => document.querySelector('#side').getBoundingClientRect().width)) !== 232) throw new Error('the menu did not open again');

    // phone drawer: focus goes in, the rest is inert, Esc and the close button bring the focus back
    await page.setViewportSize({ width: 390, height: 844 });
    await open('/overview');
    const burger = page.locator('header.top .burger');
    for (const how of ['esc', 'button']) {
      await burger.click();
      await page.waitForFunction(() => document.querySelector('#side').contains(document.activeElement));
      if ((await page.locator('.wrap').getAttribute('inert')) === null) throw new Error('drawer: the content is not inert');
      const low = await page.locator('#side a, #side button').evaluateAll((es) => es.map((e) => e.getBoundingClientRect()).filter((r) => r.width && r.height < 43.5).length);
      if (low) throw new Error(`drawer: ${low} targets under 44 px`);
      if (how === 'esc') await page.keyboard.press('Escape'); else await page.locator('#side .shut').click();
      await page.waitForFunction(() => document.activeElement?.classList.contains('burger'));
    }

    const paths = ['/overview', '/tracing?source=collector', '/services', '/services/event-api', '/configuration', '/admin/users'];
    for (const [lang, theme] of [['en', 'dark'], ['id', 'light']]) {
      await page.evaluate(([l, t]) => { localStorage.setItem('lang', l); localStorage.setItem('theme', t); }, [lang, theme]);
      for (const width of [1440, 1280, 1024, 901, 768, 390, 320]) {
        await page.setViewportSize({ width, height: 900 });
        for (const path of paths) {
          await open(path);
          await page.waitForTimeout(250);
          const m = await page.evaluate((desktop) => {
            const vis = (e) => e.getClientRects().length && e.getBoundingClientRect().width > 0;
            const out = [], over = document.documentElement.scrollWidth - document.documentElement.clientWidth;
            if (over > 0) out.push(`sideways scroll by ${over}px`);
            const head = document.querySelector('header.top').getBoundingClientRect();
            if (desktop && Math.round(head.height) !== 61) out.push(`the header is ${Math.round(head.height)}px high (it wraps)`);
            for (const e of document.querySelectorAll('header.top button, header.top select, header.top a')) {
              if (!vis(e)) continue;
              const r = e.getBoundingClientRect();
              if (r.height < 43.5 || (e.tagName !== 'A' && r.width < 43.5)) out.push(`target ${e.className} ${Math.round(r.width)}x${Math.round(r.height)}`);
              if (r.left < head.left - 0.5 || r.right > head.right + 0.5) out.push(`${e.className} leaves the header`);
            }
            if (!vis(document.querySelector('.crumb .here'))) out.push('no page name in the header');
            if (desktop !== !vis(document.querySelector('header.top .burger'))) out.push('menu button wrong for this width');
            return out;
          }, width > 900);
          if (m.length) throw new Error(`shell ${lang} ${theme} ${width}px ${path}: ${[...new Set(m)].slice(0, 6).join(' | ')}`);
        }
      }
    }
    await page.evaluate(() => { localStorage.setItem('lang', 'id'); localStorage.setItem('theme', 'dark'); });
    await page.setViewportSize({ width: 1280, height: 900 });
    console.log('ok   shell: menu links, breadcrumb, Services, Configuration and its old addresses, collapsed rail, drawer, no sideways scroll and a one-line header from 320 to 1440 px (both languages, both themes)');
  }

  // wide and narrow screens: at 3840 x 2160 the Overview fills the width (scaled up, no empty right side, no sideways scroll);
  // at 390 px nothing scrolls sideways
  for (const [w, h] of [[3840, 2160], [390, 844]]) {
    await page.setViewportSize({ width: w, height: h });
    await page.goto(BASE + '/overview');
    await page.waitForSelector('main#main[aria-busy="false"]');
    await page.waitForTimeout(600);
    const m = await page.evaluate(() => ({ right: document.querySelector('main').getBoundingClientRect().right, over: document.documentElement.scrollWidth - document.documentElement.clientWidth, wide: [...document.querySelectorAll('body *')].filter((e) => e.getBoundingClientRect().right > innerWidth + 2).slice(0, 3).map((e) => `${e.tagName}.${e.className}`).join(', '), w: innerWidth, zoom: document.documentElement.style.zoom }));
    if (m.over > 0) throw new Error(`horizontal scroll of ${m.over}px at ${w}px (${m.wide})`);
    if (w >= 3000 && (m.w - m.right > 40 || m.zoom !== '1.6')) throw new Error(`Overview main ends ${m.w - m.right}px before the right edge (zoom "${m.zoom}") at ${w}px`);
    console.log(`ok   Overview at ${w}px (right gap ${Math.round(m.w - m.right)}px, zoom ${m.zoom || '1'}, no sideways scroll)`);
  }
  // narrow phone: the date button shows the whole date (its text is not cut) and no sideways scroll
  for (const w of [320, 360]) {
    await page.setViewportSize({ width: w, height: 800 });
    await page.goto(BASE + '/overview');
    await page.waitForSelector('main#main[aria-busy="false"]');
    const d = await page.evaluate(() => {
      const b = document.querySelector('#folder-select'), v = b.querySelector('.val').getBoundingClientRect(), r = b.getBoundingClientRect();
      return { cut: b.scrollWidth > b.clientWidth + 1 || v.left < r.left || v.right > r.right, over: document.documentElement.scrollWidth - innerWidth };
    });
    if (d.cut || d.over > 0) throw new Error(`date picker at ${w}px: date cut ${d.cut}, overflow ${d.over}px`);
    console.log(`ok   date picker shows the whole date at ${w}px`);
  }

  // the calendar of the header (stage 65): six rows, the days with logs are those of the folders, a day changes address and page,
  // the month grid, Latest Logs, Esc, the popover inside the window; the upload card opens the same calendar
  {
    const pop = page.locator('.cal-pop'), btn = page.locator('#folder-select');
    const folderInUrl = () => new URL(page.url()).searchParams.get('folder');
    const open = async () => { await btn.click(); await pop.waitFor(); };
    const inside = async (what) => {
      const m = await page.evaluate(() => {
        const r = document.querySelector('.cal-pop').getBoundingClientRect();
        return { left: r.left, right: r.right, top: r.top, bottom: r.bottom, w: document.documentElement.clientWidth, h: innerHeight, over: document.documentElement.scrollWidth - document.documentElement.clientWidth };
      });
      if (m.left < 0 || m.right > m.w + 0.5 || m.top < 0 || m.bottom > m.h + 0.5 || m.over > 0) throw new Error(`${what}: the calendar leaves the window ${JSON.stringify(m)}`);
    };
    const enabled = () => page.locator('.cal-pop [data-day][aria-disabled="false"]');
    for (const width of [1440, 1280, 390]) {
      const at = `calendar at ${width}px`;
      await page.setViewportSize({ width, height: 900 });
      await page.goto(BASE + '/overview');
      await page.waitForSelector('main#main[aria-busy="false"]');
      await page.waitForFunction(() => new URL(location.href).searchParams.get('folder'));
      const latest = folderInUrl();
      await open();
      await inside(at);
      if ((await pop.locator('tbody tr').count()) !== 6) throw new Error(`${at}: not six rows`);
      if ((await pill()) !== 44) throw new Error(`${at}: the header pill is not 44 px high`);
      const small = await pop.locator('button').evaluateAll((bs) => bs.map((b) => b.getBoundingClientRect()).filter((r) => r.height < 43.5).length);
      if (small) throw new Error(`${at}: ${small} buttons under 44 px`);
      await page.keyboard.press('[');
      if (folderInUrl() !== latest) throw new Error(`${at}: the [ shortcut works while the calendar is open`);
      // the month grids of all years: their day counts add up to the footer's total
      const shown = await enabled().count();
      await pop.locator('button.title').click();
      const back = pop.locator('button.nav').first(), fwd = pop.locator('button.nav').last();
      while ((await back.getAttribute('aria-disabled')) === 'false') await back.click();
      const months = [];
      for (;;) {
        if ((await pop.locator('[data-month]').count()) !== 12) throw new Error(`${at}: not twelve months`);
        months.push(...await pop.locator('[data-month]:not(:disabled)').evaluateAll((bs) => bs.map((b) => ({ m: b.dataset.month, n: parseInt(b.querySelector('.mi').textContent, 10), on: b.classList.contains('on') }))));
        if ((await fwd.getAttribute('aria-disabled')) === 'true') break;
        await fwd.click();
      }
      const total = parseInt(await pop.locator('.total').innerText(), 10);
      const current = months.find((m) => m.on);
      if (months.reduce((a, m) => a + m.n, 0) !== total || !current || current.n !== shown || months.length < 2) throw new Error(`${at}: months ${JSON.stringify(months)}, total ${total}, days shown ${shown}`);
      // another month, a day in it: the address and the page follow, the calendar closes, the focus returns to the button
      const other = months.find((m) => !m.on);
      while (!(await pop.locator(`[data-month="${other.m}"]`).count())) await back.click();
      await pop.locator(`[data-month="${other.m}"]`).click();
      await page.waitForFunction((m) => document.querySelector('.cal-pop [data-day]')?.dataset.day.startsWith(m), other.m);
      if ((await enabled().count()) !== other.n) throw new Error(`${at}: ${other.m} has ${await enabled().count()} days with logs, the month grid says ${other.n}`);
      const day = await enabled().first().getAttribute('data-day');
      const want = new Date(Date.parse(`${day}T00:00:00Z`) + 864e5).toISOString().slice(0, 10);
      await enabled().first().click();
      await page.waitForFunction((f) => new URL(location.href).searchParams.get('folder') === f, want);
      await page.waitForSelector('main#main[aria-busy="false"]');
      if (await pop.count()) throw new Error(`${at}: the calendar stayed open after a choice`);
      if (!(await btn.evaluate((b) => document.activeElement === b))) throw new Error(`${at}: the focus did not return to the date button`);
      await open();
      if ((await pop.locator('[data-day][tabindex="0"]').getAttribute('data-day')) !== day) throw new Error(`${at}: the calendar did not open on the chosen day`);
      await pop.locator('button.latest').click();
      await page.waitForFunction((f) => new URL(location.href).searchParams.get('folder') === f, latest);
      if (await pop.count()) throw new Error(`${at}: the calendar stayed open after Latest Logs`);
      await open();
      if (!(await pop.locator('button.latest').isDisabled())) throw new Error(`${at}: Latest Logs is not disabled on the latest day`);
      await page.waitForFunction(() => document.activeElement?.hasAttribute('data-day'));
      await page.keyboard.press('Escape');
      await pop.waitFor({ state: 'detached' });
      await page.waitForFunction(() => document.activeElement?.id === 'folder-select');

      await page.goto(BASE + '/admin/ingest');
      await page.waitForSelector('#up-date');
      await page.waitForSelector('main#main[aria-busy="false"]');
      await page.click('#up-date');
      await pop.waitFor();
      await page.waitForFunction(() => document.activeElement?.hasAttribute('data-day'));
      const up = await page.evaluate(() => { const r = document.querySelector('.cal-pop').getBoundingClientRect(); return { left: r.left, right: r.right, w: document.documentElement.clientWidth, rows: document.querySelectorAll('.cal-pop tbody tr').length }; });
      if (up.left < 0 || up.right > up.w + 0.5 || up.rows !== 6) throw new Error(`${at}: upload card calendar ${JSON.stringify(up)}`);
      await page.keyboard.press('Escape');
      await pop.waitFor({ state: 'detached' });
      console.log(`ok   ${at}: days of the folders, choose a day, month grid, Latest Logs, Esc; upload card calendar`);
    }
    async function pill() { return Math.round((await page.locator('.fp').boundingBox()).height); }
  }
  await page.setViewportSize({ width: 1280, height: 900 });

  // Incidents (the sample incidents of tools/seed_incidents.py): the first is chosen, acknowledge, add a note, resolve, the tiles filter,
  // no sideways scroll and 44 px targets on a phone; the sidebar counts the new ones
  await page.evaluate(() => { localStorage.setItem('lang', 'en'); });
  await page.goto(BASE + '/incidents');
  await page.waitForSelector('main .det h2');
  const badge = async () => Number(await page.evaluate(() => document.querySelector('a[href^="/incidents"] .b')?.textContent ?? 0));
  const tileNumber = async (i) => Number(await page.locator('main .tile b').nth(i).innerText());
  await page.waitForFunction(() => document.querySelector('a[href^="/incidents"] .b'));
  const newBefore = await tileNumber(0);
  if (newBefore < 3 || (await badge()) !== newBefore) throw new Error(`Incidents: ${newBefore} new, badge ${await badge()}`);
  await page.locator('main .row:has-text("Payments does not answer")').click();
  await page.waitForSelector('main .det h2:text-is("Payments does not answer")');
  await page.locator('main .det button:text-is("Acknowledge")').click();
  await page.waitForSelector('main .det .log li:has-text("acknowledged this incident")');
  await page.waitForFunction((n) => Number(document.querySelector('a[href^="/incidents"] .b')?.textContent) === n, newBefore - 1);
  await page.fill('main .note input', 'Looking at the <b>payment</b> container');
  await page.locator('main .note button').click();
  await page.waitForSelector('main .det .log li:has-text("wrote: Looking at the <b>payment</b> container")');
  await page.locator('main .det button:text-is("Resolve")').click();
  await page.waitForSelector('main .det button:text-is("Reopen")');
  await page.locator('main .det button:text-is("Reopen")').click();
  await page.waitForSelector('main .det button:text-is("Acknowledge")');
  await page.locator('main .tile').nth(2).click();
  await page.waitForSelector('main .list h2:text-is("Resolved")');
  if ((await page.locator('main .row').count()) < 4) throw new Error('Incidents: the resolved filter shows too few');
  await page.locator('main .tile').nth(2).click();
  await page.waitForSelector('main .list h2:text-is("Open Incidents")');
  for (const width of [1440, 390, 320]) {
    await page.setViewportSize({ width, height: 900 });
    await page.waitForTimeout(300);
    const m = await page.evaluate(() => ({ over: document.documentElement.scrollWidth - document.documentElement.clientWidth,
      small: [...document.querySelectorAll('main button, main a.btn, main input')].filter((e) => e.getClientRects().length && e.getBoundingClientRect().height < 43.5).map((e) => e.textContent.trim() || e.tagName) }));
    if (m.over > 0 || m.small.length) throw new Error(`Incidents at ${width}px: sideways by ${m.over}px, small targets ${m.small}`);
  }
  await page.setViewportSize({ width: 1280, height: 900 });
  console.log('ok   Incidents: badge, acknowledge, note as text, resolve, reopen, filter tiles, phone');

  // Collectors page: the add dialog opens and closes with Esc, creating a collector shows the token and the install command,
  // the new collector is listed and its panel opens (no sideways scroll on a phone either)
  await page.goto(BASE + '/collectors');
  await page.waitForSelector('main#main[aria-busy="false"]');
  await page.click('button.add');
  await page.waitForSelector('dialog[open] #cl-name');
  await page.keyboard.press('Escape');
  if (await page.locator('dialog[open]').count()) throw new Error('Esc did not close the add collector dialog');
  await page.click('button.add');
  await page.fill('#cl-name', 'smoke-web-01');
  await page.click('dialog .addf');
  await page.fill('#add-p0', '/var/log/app/*.log'); await page.fill('#add-s0', 'app');
  await page.click('dialog button[type=submit]');
  await page.waitForSelector('dialog code.tok');
  const token = await page.locator('dialog code.tok').first().innerText();
  const cmd = await page.locator('dialog pre').allInnerTexts();
  if (!/^mse_\d+_/.test(token) || !cmd.join('\n').includes(`--token ${token}`) || !cmd.join('\n').includes('/collector/install.sh')) throw new Error(`token / command not shown: ${token} ${cmd}`);
  await page.click('dialog .acts button.primary');
  await page.waitForSelector('tr:has-text("smoke-web-01")');
  if (!(await page.locator('#cl-panel').count())) throw new Error('the new collector was not selected');
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(BASE + '/collectors');
  await page.waitForSelector('tr:has-text("smoke-web-01")');
  const over = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  if (over > 0) throw new Error(`Collectors page scrolls sideways by ${over}px at 390px`);
  await page.setViewportSize({ width: 1280, height: 900 });
  console.log('ok   Collectors: add dialog (Esc), token and command, list, no sideways scroll at 390px');

  // Collector groups and the Servers page (the sample servers of tools/seed_metrics.py: three groups and one collector without a group).
  // Every /api answer these pages read must be encrypted (X-MS-Enc, application/octet-stream); only the public key exchange and /api/health are plain JSON.
  const plain = [];
  const watch = (r) => {
    const u = new URL(r.url());
    if (u.pathname.startsWith('/api/') && !/^\/api\/(v1\/crypto\/handshake|health)$/.test(u.pathname) && (r.headers()['content-type'] || '').startsWith('application/json')) plain.push(`${r.request().method()} ${u.pathname}`);
  };
  page.on('response', watch);
  await page.evaluate(() => { localStorage.setItem('lang', 'en'); localStorage.removeItem('cl-closed'); });
  await page.goto(BASE + '/collectors');
  await page.waitForSelector('h2.gh');
  const heads = await page.locator('h2.gh .gn').allInnerTexts();
  if (heads.join('|') !== 'Client A|Client B|Internal|No Group') throw new Error(`collector sections: ${heads.join('|')}`);
  const hb = page.locator('h2.gh button').first();
  if ((await hb.getAttribute('aria-expanded')) !== 'true' || (await hb.evaluate((b) => b.getBoundingClientRect().height)) < 56) throw new Error('section header: not open or under 56 px');
  await hb.click();
  if ((await hb.getAttribute('aria-expanded')) !== 'false' || (await page.locator('tr:has-text("db-01")').count()) !== 0) throw new Error('a section did not fold');
  await page.reload();
  await page.waitForSelector('h2.gh');
  if ((await page.locator('h2.gh button').first().getAttribute('aria-expanded')) !== 'false') throw new Error('the folded section was not remembered');
  await page.fill('.find input', 'web-01');          // a search opens every matching section
  if ((await page.locator('h2.gh button').first().getAttribute('aria-expanded')) !== 'true' || (await page.locator('tbody tr').count()) < 1) throw new Error('a search did not open the matching section');
  await page.fill('.find input', 'no-such-collector');
  if (!(await page.locator('.nomatch').count())) throw new Error('no "nothing matches" line');
  await page.fill('.find input', '');
  await page.click('.tiles .tile:has(.tl:text-is("Offline"))');
  if ((await page.locator('.tiles .tile[aria-pressed=true]').count()) !== 1 || (await page.locator('h2.gh .gn').allInnerTexts()).join('|') !== 'No Group') throw new Error('status filter Offline');
  await page.click('.tiles .tile:has(.tl:text-is("Offline"))');
  await page.click('button.all');
  if ((await page.locator('h2.gh button[aria-expanded=true]').count()) !== 0) throw new Error('Collapse All');
  await page.click('button.all');
  if ((await page.locator('h2.gh button[aria-expanded=false]').count()) !== 0) throw new Error('Expand All');
  await page.click('tr:has-text("web-02") .rowbtn');         // the panel: change the group, the metric options and the upgrade note
  await page.click('#cl-panel button:has-text("Change Group")');
  await page.waitForSelector('dialog[open] #cl-gr-in');
  await page.fill('#cl-gr-in', 'client b');
  if (!(await page.locator('dialog .note:has-text("Joins the existing group Client B")').count())) throw new Error('group note');
  await page.click('dialog button[type=submit]');
  await page.waitForSelector('tr:has-text("web-02")');
  await page.waitForFunction(() => [...document.querySelectorAll('h2.gh')].some((h) => h.textContent.includes('Client B') && h.textContent.includes('3 collectors')));
  await page.waitForSelector('#cl-panel');                  // still selected: the panel stays open after the group changed
  await page.click('#cl-panel button:has-text("Change Inputs")');
  await page.waitForSelector('dialog[open] fieldset.met');
  await page.click('dialog fieldset.met label:has-text("Server Metrics") input');
  await page.click('dialog button[type=submit]');
  await page.waitForSelector('dialog:has-text("Run the upgrade command on the server to apply this")');
  if (!(await page.locator('dialog pre:has-text("install.sh --upgrade")').count())) throw new Error('upgrade command not shown after a metrics change');
  await page.keyboard.press('Escape');
  console.log('ok   Collectors: sections per group, fold (remembered), search, status filter, change group, metric options and the upgrade command');

  // pages that do not depend on a date have no date picker; the data pages keep it, and the header controls stay at the right edge
  for (const path of ['/servers', '/endpoints', '/collectors']) {
    await page.goto(BASE + path);
    await page.waitForSelector('header.top');
    if (await page.locator('#folder-select').count()) throw new Error(`the date picker is shown on ${path}`);
  }
  await page.goto(BASE + '/overview');
  await page.waitForSelector('#folder-select');
  for (const w of [1440, 390]) {
    await page.setViewportSize({ width: w, height: 900 });
    await page.goto(BASE + '/servers');
    await page.waitForSelector('header.top .bar');
    const gap = await page.evaluate(() => {
      const bar = document.querySelector('header.top .bar').getBoundingClientRect();
      const last = [...document.querySelectorAll('header.top .bar > *, header.top .bar .tools > *')].map((e) => e.getBoundingClientRect()).filter((r) => r.width).reduce((m, r) => Math.max(m, r.right), 0);
      return bar.right - last;
    });
    if (gap > 24) throw new Error(`header controls are not at the right edge at ${w} px (gap ${gap})`);
  }
  await page.setViewportSize({ width: 1440, height: 900 });
  console.log('ok   no date picker on Servers and Collectors, still on the Overview; header controls right-aligned at 1440 and 390 px');

  // Collectors: a row keeps its height when the detail panel opens and narrows the table (chips stay on one line)
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(BASE + '/collectors');
  await page.waitForSelector('.list tbody tr');
  const rowHeights = () => page.$$eval('.list tbody tr', (rs) => rs.map((r) => Math.round(r.getBoundingClientRect().height)));
  const closedRows = await rowHeights();
  await page.locator('.rowbtn').first().click();
  await page.waitForSelector('#cl-panel');
  const openRows = await rowHeights();
  if (JSON.stringify(closedRows) !== JSON.stringify(openRows)) throw new Error(`Collectors: row heights change when the panel opens (${closedRows} -> ${openRows})`);
  console.log('ok   Collectors: row heights are the same with the detail panel closed and open');

  // Collectors: the status tiles are the filter (no segmented filter next to the search box)
  await page.goto(BASE + '/collectors');
  await page.waitForSelector('.tiles .tile');
  if (await page.locator('.seg.flt, .tools .seg').count()) throw new Error('Collectors: a segmented status filter is left next to the search box');
  if ((await page.locator('.tiles[role=group]').count()) !== 1) throw new Error('Collectors: the tiles are not a group');
  if (await page.locator('button.all:has-text("Expand All")').count()) await page.click('button.all:has-text("Expand All")');
  const tileInfo = await page.$$eval('.tiles .tile', (ts) => ts.map((t) => ({ name: t.querySelector('.tl').textContent, n: Number(t.querySelector('b').textContent.replace(/\D/g, '')), h: t.getBoundingClientRect().height, pressed: t.getAttribute('aria-pressed') })));
  if (tileInfo.length !== 4 || tileInfo.some((t) => t.h < 44 || t.pressed !== 'false')) throw new Error(`Collectors: tiles ${JSON.stringify(tileInfo)}`);
  const allRows = await page.locator('.list tbody tr').count();
  const pick = tileInfo.find((t) => t.n > 0 && t.n < allRows);
  if (!pick) throw new Error(`Collectors: no status with some but not all collectors (${JSON.stringify(tileInfo)})`);
  const tile = page.locator(`.tiles .tile:has(.tl:text-is("${pick.name}"))`);
  await tile.click();
  if ((await tile.getAttribute('aria-pressed')) !== 'true' || (await page.locator('.list tbody tr').count()) !== pick.n) throw new Error(`Collectors: filter ${pick.name} shows ${await page.locator('.list tbody tr').count()} rows, expected ${pick.n}`);
  if (!(await tile.innerText()).includes('Filtered') || !(await tile.getAttribute('title')).startsWith('Show all')) throw new Error('Collectors: the active tile has no tag or title');
  if (!(await page.locator('.fnote').innerText()).includes(`only. Click the tile again or Show All`) || !(await page.locator('button.all:has-text("Show All")').count())) throw new Error('Collectors: filter note or Show All missing');
  await tile.click();
  if ((await page.locator('.list tbody tr').count()) !== allRows || (await page.locator('button.all:has-text("Show All")').count())) throw new Error('Collectors: the same tile again does not show all');
  await tile.click();
  await page.click('button.all:has-text("Show All")');
  if ((await page.locator('.list tbody tr').count()) !== allRows || (await tile.getAttribute('aria-pressed')) !== 'false') throw new Error('Collectors: Show All does not show all');
  console.log('ok   Collectors: status tiles filter the list, the same tile or Show All shows all, no segmented filter');

  await page.goto(BASE + '/servers');
  await page.waitForSelector('.hc');
  await page.waitForSelector('.charts canvas');
  if ((await page.locator('.hc').count()) < 6 || (await page.locator('section.banner li').count()) < 1) throw new Error('Servers: cards or banner missing');
  if ((await page.locator('.seg[role=radiogroup]').count()) !== 0) throw new Error('the source switch is shown on the Servers page');
  const groupBtns = await page.locator('.gfilter .gb').allInnerTexts();
  if (groupBtns[0] !== 'All Groups' || groupBtns.length < 4) throw new Error(`group filter: ${groupBtns.join('|')}`);
  await page.click('.gfilter .gb:text-is("Client B")');
  if ((await page.locator('.hc').count()) !== 3 || (await page.locator('.gfilter .gb[aria-pressed=true]').count()) !== 1) throw new Error('Servers: group filter Client B');
  await page.click('.gfilter .gb:text-is("All Groups")');
  await page.click('.hc:has-text("docker-host-01")');
  await page.waitForSelector('.ct tbody tr');
  if ((await page.locator('.ct tbody tr').count()) !== 4 || !(await page.locator('.ct tr.off').count())) throw new Error('Servers: containers table');
  // Server Details, Load Average and Disk I/O at 1440 and 1280: six charts in two rows of three with one height, tiles of one height,
  // the details card as high as the host card when one server is on show, the upgrade line on the older server only
  const rects = async (sel) => page.$$eval(sel, (els) => els.map((e) => { const r = e.getBoundingClientRect(); return { top: Math.round(r.top + scrollY), h: Math.round(r.height), w: Math.round(r.width), left: Math.round(r.left) }; }));
  const near = (a, b) => Math.abs(a - b) <= 1;
  const settle = async (sel) => { await page.waitForSelector(sel); await page.waitForTimeout(700); };
  // the plot areas of the six charts share their left edge and width (the same y-axis width), and no tile text is cut
  const areas = async () => page.$$eval('.charts canvas', (cs) => cs.map((c) => [c.dataset.left, c.dataset.width].join('/')));
  const cut = async () => page.$$eval('.dt .tile > span', (els) => els.filter((e) => e.scrollWidth > e.clientWidth).map((e) => `${e.textContent} (${e.scrollWidth} > ${e.clientWidth})`));
  for (const w of [1100, 700]) {      // two columns, one column
    await page.setViewportSize({ width: w, height: 1000 });
    await page.click('.gfilter .gb:text-is("All Groups")');
    await page.click('.hc:has-text("docker-host-01")');
    await settle('.charts canvas[data-left]');
    const a = await areas();
    if (a.length !== 6 || new Set(a).size !== 1) throw new Error(`Servers ${w}: the plot areas of the charts differ (left/width): ${a.join(' ')}`);
  }
  for (const w of [1440, 1366, 1280]) {
    await page.setViewportSize({ width: w, height: 1000 });
    await page.click('.gfilter .gb:text-is("All Groups")');
    await page.click('.hc:has-text("docker-host-01")');
    await settle('.dt .tile:not(.blk) .tv');
    const charts = await rects('.charts > section.card');
    if (charts.length !== 6) throw new Error(`Servers ${w}: ${charts.length} charts, expected 6`);
    if (!(near(charts[0].top, charts[1].top) && near(charts[1].top, charts[2].top) && near(charts[3].top, charts[4].top) && near(charts[4].top, charts[5].top) && charts[3].top > charts[0].top))
      throw new Error(`Servers ${w}: the charts are not two rows of three`);
    if (!charts.every((c) => near(c.h, charts[0].h) && near(c.w, charts[0].w))) throw new Error(`Servers ${w}: chart cards differ in size: ${JSON.stringify(charts.map((c) => [c.w, c.h]))}`);
    const titles = await page.locator('.charts > section.card h2').allInnerTexts();
    if (titles.join('|') !== 'CPU|Memory|Disk|Network|Load Average|Disk I/O') throw new Error(`Servers ${w}: chart order ${titles.join('|')}`);
    const tiles = await rects('.dt .tile');
    if (tiles.length !== 8 || !tiles.every((t) => near(t.h, tiles[0].h))) throw new Error(`Servers ${w}: tiles ${JSON.stringify(tiles.map((t) => t.h))}`);
    if ((await page.locator('.dt .up').count()) !== 0) throw new Error('Servers: the upgrade line is shown on a server that sends the new numbers');
    const a = await areas();
    if (a.length !== 6 || new Set(a).size !== 1 || a[0].startsWith('undefined')) throw new Error(`Servers ${w}: the plot areas of the charts differ (left/width): ${a.join(' ')}`);
    const clipped = await page.$$eval('.charts canvas', (cs) => cs.filter((c) => c.dataset.width === undefined).length);
    if (clipped) throw new Error(`Servers ${w}: chart areas not measured`);
    if ((await cut()).length) throw new Error(`Servers ${w} (several servers): tile text is cut: ${(await cut()).join('; ')}`);
    // one server on show: its card and the details card side by side, one height
    await page.click('.gfilter .gb:text-is("Internal")');
    await settle('.first .dt .tile:not(.blk) .tv');
    const [hc] = await rects('.first .hc'), [dt] = await rects('.first .dt'), [row] = await rects('.first');
    if (!hc || !dt) throw new Error(`Servers ${w}: no host card or details card`);
    if (row.w >= 1200) {      // beside each other, one height
      if (!near(hc.h, dt.h) || !near(hc.top, dt.top) || dt.w < hc.w * 1.5) throw new Error(`Servers ${w}: the details card (${dt.h}px) is not as high as the host card (${hc.h}px)`);
    } else if (dt.top < hc.top + hc.h) throw new Error(`Servers ${w}: the row is ${row.w}px wide, so the details card should sit under the host card`);
    if ((await cut()).length) throw new Error(`Servers ${w} (one server, row ${row.w}px): tile text is cut: ${(await cut()).join('; ')}`);
    console.log(`     ${w}: one server on show, row ${row.w}px: ${row.w >= 1200 ? 'side by side' : 'stacked'}, no tile text cut; chart areas ${a[0]}`);
    if (!/Ubuntu 24\.04 LTS/.test(await page.locator('.first .hc .nm small').innerText()) || /Linux 6\./.test(await page.locator('.first .hc .nm small').innerText())) throw new Error('Servers: the host card should show the short OS name');
    if (!/Last data/.test(await page.locator('.first .hc .ft').innerText())) throw new Error('Servers: no "Last data" line on the host card');
    // a Linux host has no Containers tile; the older collector shows the upgrade line, the others do not
    await page.click('.gfilter .gb:text-is("All Groups")');
    await page.click('.hc:has-text("web-02")');
    await settle('.dt .up');
    if (!/install\.sh --upgrade/.test(await page.locator('.dt .up').innerText())) throw new Error('Servers: the upgrade line of the older server');
    const old = await rects('.dt .tile');
    if (old.length !== 7 || !old.every((t) => near(t.h, old[0].h))) throw new Error(`Servers ${w}: tiles of a Linux host ${JSON.stringify(old.map((t) => t.h))}`);
    await page.click('.hc:has-text("web-01")');
    await settle('.dt .tile:not(.blk) .tv');
    await page.waitForTimeout(300);
    if ((await page.locator('.dt .up').count()) !== 0) throw new Error('Servers: the upgrade line on web-01');
    await page.click('.gfilter .gb:text-is("All Groups")');
  }
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.click('.hc:has-text("docker-host-01")');
  console.log('ok   Servers: Server Details and six charts at 1440 and 1280 (rows, heights, tiles, upgrade line)');
  await page.click('.rng button:text-is("7 d")');
  await page.waitForSelector('.charts canvas');
  for (const w of [390, 1280]) {
    await page.setViewportSize({ width: w, height: 900 });
    // charts resize after the window does: wait up to 2 s for the layout to settle, then name what sticks out
    let o = 0, wide = [];
    for (let i = 0; i < 10; i++) {
      await page.waitForTimeout(200);
      [o, wide] = await page.evaluate(() => {
        const cw = document.documentElement.clientWidth;
        const out = [...document.querySelectorAll('main *')].filter((el) => el.getBoundingClientRect().right > cw + 1 && !el.closest('.scroll'))
          .slice(0, 3).map((el) => `${el.tagName.toLowerCase()}.${String(el.className?.baseVal ?? el.className).split(' ')[0]} +${Math.round(el.getBoundingClientRect().right - cw)}px`);
        return [document.documentElement.scrollWidth - cw, out];
      });
      if (o <= 0) break;
    }
    if (o > 0) throw new Error(`Servers page scrolls sideways by ${o}px at ${w}px (${wide.join(', ') || 'no element found'})`);
  }
  // a quiet page asks for nothing: the next refresh is 30 s away (a loop once asked for the host without end)
  let asked = 0;
  const count = (r) => { if (r.url().includes('/servers')) asked++; };
  page.on('request', count);
  await page.waitForTimeout(4000);
  page.off('request', count);
  if (asked > 2) throw new Error(`Servers page sent ${asked} requests in 4 s while nothing changed`);
  console.log('ok   Servers: cards, banner, group filter, charts, containers, ranges, no sideways scroll, no request loop');
  page.off('response', watch);
  if (plain.length) throw new Error(`these /api answers were plain JSON, not encrypted: ${[...new Set(plain)].join(', ')}`);
  console.log('ok   Collectors and Servers read only encrypted /api answers');

  // Log Formats: services with a suggestion, change a format, test lines, save, the banner, the rules list
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(BASE + '/admin/log-formats');
  await page.waitForSelector('.lf .tbl .r:not(.h)');
  const lfNames = await page.$$eval('.tbl .svc b', (es) => es.map((e) => e.textContent));
  if (!lfNames.includes('monishield-https-1') || !lfNames.includes('monishield-postgres-1')) throw new Error(`Log Formats: services ${lfNames}`);
  const appRow = page.locator('.tbl .r:has-text("monishield-postgres-1")');
  // the suggestion box is always there (its height is kept); wait for the text the suggestion request fills in
  try { await appRow.locator('.sug', { hasText: 'Suggested: plain' }).waitFor({ timeout: 15000 }); }
  catch { throw new Error(`Log Formats: no "Suggested: plain" for monishield-postgres-1 (shows "${await appRow.locator('.sug').innerText()}")`); }
  if ((await page.locator('#folder-select').count()) || (await page.locator('.seg[role=radiogroup]').count())) throw new Error('Log Formats: date picker or source switch shown');
  await appRow.locator('select').selectOption('plain');
  await page.waitForSelector('.testp .tr.mono');
  if (!(await page.locator('.warn').innerText()).includes('1 change not saved')) throw new Error('Log Formats: unsaved note missing');
  await page.click('button:has-text("Save Rules")');
  await page.waitForSelector('.ok');
  if (!(await page.locator('.ok').innerText()).includes('Rules saved and in use')) throw new Error('Log Formats: banner text');
  await page.click('.ok button:has-text("Read Today Again")');
  await page.click('[role=tab]:has-text("Rules (Advanced)")');
  await page.waitForSelector('.rule.last');
  const ruleNames = await page.$$eval('.rule .who .mono', (es) => es.map((e) => e.textContent));
  if (!ruleNames.includes('docker-host-01/monishield-postgres-1') || ruleNames[ruleNames.length - 1] !== '*') throw new Error(`Log Formats: rules ${ruleNames}`);
  if (await page.locator('.rule.last [aria-label="Delete rule"]').count()) throw new Error('Log Formats: the catch-all rule can be deleted');
  await page.locator('.rule').first().locator('button:has-text("Edit")').click();
  await page.waitForSelector('dialog[open] #lf-match');
  await page.keyboard.press('Escape');
  console.log('ok   Log Formats: services, suggestion, change a format, test lines, save, banner, rules list, edit dialog');

  // Consistency of boxes, heights and icons on the pages with their own toolbars and tables: one height and centre line per toolbar row,
  // no text glyph as an icon, 44 px targets on a phone, one height per table row, no coloured dash
  const CHECKS = [
    { path: '/collectors', toolbars: ['.tools'], rows: ['.list tbody'], open: '.rowbtn' },
    { path: '/servers', toolbars: ['.gfilter'], rows: [], rowsWide: ['.ct tbody'], open: null },
    { path: '/admin/log-formats', toolbars: ['.bar', '.tools'], rows: ['.tbl'], open: null },
    { path: '/command-center', toolbars: ['.ccbar'], rows: [], open: null },
  ];
  const consistency = (arg) => page.evaluate((arg) => {
    const out = [], vis = (e) => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0 && getComputedStyle(e).visibility !== 'hidden'; };
    const name = (e) => `${e.tagName.toLowerCase()}.${[...e.classList].join('.')}"${(e.getAttribute('aria-label') || e.innerText || '').trim().slice(0, 24)}"`;
    for (const sel of arg.toolbars) for (const bar of document.querySelectorAll(sel)) {
      const ctl = [...bar.querySelectorAll(':scope > button, :scope > a, :scope > select, :scope > .seg, :scope > .find, :scope > .acts > .btn, :scope > .cmp .seg')].filter(vis);
      if (ctl.length < 2) continue;
      const rects = ctl.map((e) => e.getBoundingClientRect());
      const top = Math.min(...rects.map((r) => r.top)), line = rects.filter((r) => Math.abs(r.top - top) < 8);   // the first line of a wrapping toolbar
      const hs = line.map((r) => r.height), cs = line.map((r) => r.top + r.height / 2);
      if (Math.max(...hs) - Math.min(...hs) > 1.01 || Math.max(...cs) - Math.min(...cs) > 1.01) out.push(`toolbar ${sel}: heights ${hs.map(Math.round)} centres ${cs.map(Math.round)}`);
    }
    for (const e of document.querySelectorAll('main button, main a.btn, main a.icon-btn, dialog button, dialog a')) {
      if (!vis(e)) continue;
      const t = (e.innerText || '').trim();
      if (/^[×✕✖▲▼△▽⌕☼☀☾◀▶⌄⌃⟳]+$/u.test(t) || (!t && !e.querySelector('svg, img') && !e.hasAttribute('aria-hidden'))) out.push(`glyph or empty icon button ${name(e)}`);
    }
    if (arg.phone) for (const e of document.querySelectorAll('main button, main a[href], main input:not([type=hidden]), main select, main textarea, [role=tab]')) {
      if (!vis(e) || e.closest('.sr-only, .skip, p, li > a, .tl') || e.classList.contains('sr-only')) continue;
      const r = e.getBoundingClientRect();
      if (r.width < 43.5 || r.height < 43.5) out.push(`target ${name(e)} ${Math.round(r.width)}x${Math.round(r.height)}`);
    }
    for (const sel of arg.rows.concat(arg.phone ? [] : arg.rowsWide || [])) for (const tb of document.querySelectorAll(sel)) {
      const hs = [...tb.querySelectorAll(':scope > tr, :scope > .r:not(.h)')].filter(vis).map((r) => r.getBoundingClientRect().height);
      if (hs.length > 1 && Math.max(...hs) - Math.min(...hs) > 1.01) out.push(`table rows ${sel}: ${hs.map(Math.round)}`);
    }
    const probe = document.createElement('span'); probe.className = 'muted'; document.body.appendChild(probe);
    const muted = getComputedStyle(probe).color; probe.remove();
    for (const e of document.querySelectorAll('main *')) if (!e.children.length && /^[–-]$/.test((e.textContent || '').trim()) && vis(e) && getComputedStyle(e).color !== muted) out.push(`coloured dash ${name(e.parentElement)} ${getComputedStyle(e).color}`);
    return out;
  }, arg);
  for (const [width, phone] of [[1440, false], [1280, false], [390, true]]) {
    await page.setViewportSize({ width, height: 1000 });
    for (const c of CHECKS) {
      await page.goto(BASE + c.path);
      await page.waitForSelector('main#main[aria-busy="false"]');
      await page.waitForTimeout(1200);
      let found = await consistency({ ...c, phone });
      if (c.open && !phone) {
        await page.locator(c.open).first().click();
        await page.waitForSelector('#cl-panel');
        found = found.concat(await consistency({ ...c, phone: false }));
      }
      if (found.length) throw new Error(`consistency at ${width} px on ${c.path}: ${[...new Set(found)].slice(0, 8).join(' | ')}`);
    }
  }
  await page.setViewportSize({ width: 1440, height: 900 });
  console.log('ok   consistency: toolbar heights and centres, no glyph icons, 44 px targets at 390 px, one row height, no coloured dash');

  // Endpoints (stage 69, sample data of tools/seed_endpoints.py): tiles filter, search, details of a chosen row and of #e=<id>,
  // Check Now, add, edit and delete through the dialog; at 1440, 1100, 390 and 320 px no sideways scroll and 44 px targets
  {
    await page.evaluate(() => localStorage.setItem('lang', 'en'));
    await page.setViewportSize({ width: 1440, height: 1000 });
    await page.goto(BASE + '/endpoints');
    await page.waitForSelector('.detail h2');
    const rows = () => page.locator('.list tbody tr').count();
    const total = await rows();
    if (total !== 7 || (await page.locator('.detail h2').innerText()) !== 'Payments') throw new Error(`Endpoints: ${total} rows, the endpoint that is down is not chosen first`);
    await page.click('.tiles .tile:has-text("Down")');
    if ((await rows()) !== 1) throw new Error('Endpoints: the Down tile does not filter');
    await page.click('button:has-text("Show All")');
    await page.fill('.find input', 'reports.example');
    if ((await rows()) !== 1) throw new Error('Endpoints: the search does not filter by address');
    await page.click('.list tbody tr');
    await page.waitForSelector('.detail h2:text-is("Reports")');
    await page.waitForSelector('.detail canvas');
    await page.click('button:has-text("Check Now")');
    await page.waitForSelector('button:has-text("Checked Just Now")');
    await page.click('button:has-text("Show All")');
    await page.click('button:has-text("Add Endpoint")');
    await page.fill('#ep-name', 'Shop');
    await page.fill('#ep-url', 'http://169.254.169.254/');
    await page.click('button:has-text("Save Endpoint")');
    await page.waitForSelector('dialog[open] [role=alert]:has-text("cannot be checked")');
    await page.fill('#ep-url', 'https://shop.example.com/');
    await page.click('button:has-text("Test Now")');
    await page.waitForSelector('dialog[open] .res.ok:has-text("certificate valid for 61 days")');
    await page.click('button:has-text("Save Endpoint")');
    await page.waitForSelector('.detail h2:text-is("Shop")');
    await page.click('.detail button:has-text("Edit")');
    await page.click('dialog[open] button:has-text("Delete Endpoint")');
    await page.waitForSelector('dialog[open] .confirm:has-text("history are deleted too")');
    await page.click('dialog[open] button:has-text("Delete Endpoint")');
    await page.waitForFunction(() => document.querySelectorAll('.list tbody tr').length === 7);
    const id = await page.evaluate(async () => (await (await fetch('/api/v1/endpoints')).json()).items.find((x) => x.name === 'Website').id);
    await page.goto(`${BASE}/endpoints#e=${id}`);
    await page.waitForSelector('.detail h2:text-is("Website")');
    for (const width of [1440, 1100, 390, 320]) {
      await page.setViewportSize({ width, height: 900 });
      await page.waitForTimeout(500);
      const bad = await page.evaluate(() => {
        const out = [];
        if (document.documentElement.scrollWidth > document.documentElement.clientWidth) out.push('sideways scroll');
        for (const e of document.querySelectorAll('main button, main input')) { const r = e.getBoundingClientRect(); if (r.height && r.height < 43.5) out.push(`target ${e.textContent.slice(0, 20)} ${Math.round(r.height)}`); }
        return out;
      });
      if (bad.length) throw new Error(`Endpoints at ${width}px: ${bad.slice(0, 5).join(' | ')}`);
    }
    await page.setViewportSize({ width: 1440, height: 900 });
    console.log('ok   Endpoints: filter, search, details, Check Now, add (refused address, Test Now), delete, #e=<id>, no sideways scroll and 44 px targets down to 320 px');
  }

  // Analysis pages of the Collector source (stage 62): the state each page shows for a Caddy JSON access log and a JSON application log without a
  // request ID, then the Analysis Settings page (add a business metric from the suggestions, save) and the Business page with that metric.
  // At 1440, 1280 and 390 px: nothing scrolls sideways, the cards of one row of KPIs have one height, no glyph icons, 44 px targets on a phone.
  await page.evaluate(() => localStorage.setItem('lang', 'en'));
  const ANALYSIS = [
    { path: '/availability', has: ['.strip:has-text("monishield-https-1")', '.kpis.four .kpi >> nth=3', '.sb li >> nth=3', 'table, [role=table]'] },
    { path: '/root-causes', has: ['.strip:has-text("monishield-app-1")', '.kpis.four .kpi >> nth=3', 'text=Most Frequent Error Messages', 'text=Upstream Errors >> nth=1'] },
    { path: '/pods', has: ['.ttl h1:has-text("Containers")', '.kpis.four .kpi >> nth=3', 'text=Containers on docker-host-01', 'nav a:has-text("Containers")'] },
    { path: '/tracing', has: ['.strip:has-text("not found in both logs")', '.setup .tile >> nth=2', '.preview', 'text=request_header X-Request-ID'] },
    { path: '/business', has: ['.strip:has-text("No business metrics")', '.empty a:text-is("Set Up Business Metrics")', 'text=Suggested from This Folder'] },
    { path: '/admin/analysis', has: ['.as .bar', '.roles .row >> nth=3', 'text=Business Metrics'] },
  ];
  const layout = () => page.evaluate(() => {
    const out = [], vis = (e) => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
    const over = document.documentElement.scrollWidth - document.documentElement.clientWidth;
    if (over > 0) out.push(`sideways scroll by ${over}px`);
    for (const box of document.querySelectorAll('.kpis')) {
      const rows = new Map();
      for (const k of box.querySelectorAll(':scope > .kpi')) if (vis(k)) { const top = Math.round(k.getBoundingClientRect().top / 4); (rows.get(top) || rows.set(top, []).get(top)).push(k); }
      for (const row of rows.values()) { const hs = row.map((k) => k.getBoundingClientRect().height); if (Math.max(...hs) - Math.min(...hs) > 1.01 && innerWidth > 900) out.push(`KPI cards of one row have heights ${hs.map(Math.round)}`); }
    }
    for (const e of document.querySelectorAll('main button, main a.btn, dialog button')) {
      const t = (e.innerText || '').trim();
      if (vis(e) && (/^[×✕✖▲▼△▽⌕☼☀☾◀▶⌄⌃⟳]+$/u.test(t) || (!t && !e.querySelector('svg, img') && !e.hasAttribute('aria-hidden')))) out.push(`glyph or empty icon button "${t}"`);
    }
    if (innerWidth < 800) for (const e of document.querySelectorAll('main button, main a.btn, main input:not([type=hidden]), main select')) {
      if (!vis(e) || e.closest('.sr-only')) continue;
      const r = e.getBoundingClientRect();
      if (r.height < 43.5) out.push(`target ${e.tagName.toLowerCase()}"${(e.innerText || e.getAttribute('aria-label') || '').trim().slice(0, 20)}" ${Math.round(r.width)}x${Math.round(r.height)}`);
    }
    return out;
  });
  for (const [width, phone] of [[1440, false], [1280, false], [390, true]]) {
    await page.setViewportSize({ width, height: 1000 });
    for (const a of ANALYSIS) {
      await page.goto(BASE + a.path + '?source=collector');
      await page.waitForSelector('main#main[aria-busy="false"]');
      await page.waitForTimeout(900);
      for (const sel of a.has) if (!(await page.locator(sel).first().count())) throw new Error(`${a.path} at ${width}px: nothing matches ${sel}`);
      const found = await layout();
      if (found.length) throw new Error(`${a.path} at ${width}px: ${[...new Set(found)].slice(0, 6).join(' | ')}`);
    }
  }
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto(BASE + '/business?source=collector');
  await page.waitForSelector('main#main[aria-busy="false"]');
  await page.locator('tr:has-text("/api/v1/auth/login") button:text-is("Add")').click();
  await page.waitForSelector('dialog[open] #as-name');
  if ((await page.inputValue('#as-path')) !== '/api/v1/auth/login' || (await page.inputValue('#as-name')) !== 'Auth Login') throw new Error('Analysis Settings: the suggestion did not fill the dialog');
  await page.fill('#as-name', 'Sign-ins');
  await page.click('dialog button[type=submit]');
  await page.click('button:has-text("Test on This Folder")');
  await page.waitForSelector('text=nothing was saved');
  if (!(await page.locator('.tbl .r:has-text("Sign-ins") .n').innerText()).match(/^\d+$/)) throw new Error('Analysis Settings: the test did not count the rule');
  await page.click('button:has-text("Save Settings")');
  await page.waitForSelector('text=Settings saved');
  await page.goto(BASE + '/business?source=collector');
  await page.waitForSelector('main#main[aria-busy="false"]');
  await page.waitForSelector('.kpis .kpi:has-text("Sign-ins")');
  if (!(await page.locator('.strip').innerText()).includes('1 business metric ')) throw new Error('Business: the info strip does not count the rule');
  const rf = await layout();
  if (rf.length) throw new Error(`Business with a metric: ${rf.join(' | ')}`);
  console.log('ok   Analysis pages (Collector): states, no sideways scroll, one card height per row, no glyph icons, 44 px targets, add a metric from a suggestion, test, save, Business card');

  // The header keeps its controls on one row above the page title; the numbers of one row of KPI cards share a top at 1440 and 1280 px
  for (const width of [1440, 1280]) {
    await page.setViewportSize({ width, height: 1000 });
    for (const path of ['/overview', '/command-center', '/security', '/servers']) {
      await page.goto(BASE + path);
      await page.waitForSelector('main#main[aria-busy="false"]');
      await page.waitForTimeout(800);
      const r = await page.evaluate((wide) => {
        const out = [], t = document.querySelector('.ttl h1').getBoundingClientRect(), h = document.querySelector('header.top').getBoundingClientRect();
        document.querySelector('.ttl h1').focus();   // focused by code on a page change: no ring (it is not a control)
        if (getComputedStyle(document.querySelector('.ttl h1')).outlineStyle !== 'none') out.push('the page title shows a focus ring');
        const line = ['.crumb', 'header.top .tools', '.where'].map((s) => document.querySelector(s)?.getBoundingClientRect()).filter(Boolean).map((r) => Math.round(r.top + r.height / 2));
        if (Math.max(...line) - Math.min(...line) > 1) out.push(`header controls are not on one row: centres ${line}`);
        if (t.top < h.bottom) out.push('the page title is not below the header');
        for (const box of document.querySelectorAll('.kpis')) {
          const cards = [...box.querySelectorAll(':scope > .kpi')].filter((k) => k.getBoundingClientRect().height > 0);
          const rows = new Map();
          for (const k of cards) { const top = Math.round(k.getBoundingClientRect().top / 4); (rows.get(top) || rows.set(top, []).get(top)).push(k); }
          for (const row of rows.values()) {
            const off = row.map((k) => k.querySelector('.vrow').getBoundingClientRect().top - k.getBoundingClientRect().top);
            if (row.length > 1 && Math.max(...off) - Math.min(...off) > 2) out.push(`KPI numbers in one row start at different heights: ${off.map(Math.round)}`);
          }
        }
        return out;
      }, width === 1440);
      if (r.length) throw new Error(`${path} at ${width} px: ${r.join(' | ')}`);
    }
  }
  await page.setViewportSize({ width: 1440, height: 900 });
  console.log('ok   header controls on one row above the title and KPI numbers on one line (1440 and 1280 px)');

  // nothing site-specific stands in a URL: no host, cid, service or namespace parameter and no host name, on any request so far
  await page.goto(BASE + '/servers');
  await page.waitForSelector('.hc');
  const hostNames = await page.$$eval('.hc .hn, .hc h3, .hc h2', (es) => es.map((e) => e.textContent.trim()).filter(Boolean));
  const leaks = apiUrls.filter((u) => /[?&](host|cid|service|namespace)=/.test(u) || ['docker-host-01', ...hostNames].some((h) => h.length > 3 && u.includes(encodeURIComponent(h))));
  if (leaks.length) throw new Error(`site data in a URL: ${[...new Set(leaks)].slice(0, 3).join(' ')}`);
  console.log(`ok   no host, service or namespace in any /api URL (${apiUrls.length} requests, ${hostNames.length} host names checked)`);

  // Command Center, map filter and Path of a Request (collector source: sample places in eight countries, a few attacks and a limit)
  {
    const errs = [];
    const onError = (m) => { if (m.type() === 'error' && !/^Failed to load resource/.test(m.text())) errs.push(m.text().slice(0, 200)); };
    page.on('console', onError);
    problems = [];
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.evaluate(() => { localStorage.setItem('lang', 'en'); localStorage.removeItem('map_type'); });
    await page.goto(BASE + '/command-center?source=collector');
    await page.waitForSelector('main#main[aria-busy="false"]');
    await page.waitForSelector('.fm canvas', { timeout: 20000 });
    const pressed = () => page.getAttribute('.fm .segs button[aria-pressed="true"]', 'aria-pressed').then(() => page.locator('.fm .segs button[aria-pressed="true"]').first().innerText());
    if ((await pressed()) !== '3D') throw new Error('the Command Center map does not start in 3D');
    if (!(await page.locator('.mapwrap .rot').count())) throw new Error('no rotation button on the globe');
    for (const type of ['2D', '3D']) {
      await page.locator('.fm .segs button', { hasText: type }).click();
      await page.waitForTimeout(700);
      if ((await page.locator('.mapwrap .rot').count()) !== (type === '3D' ? 1 : 0)) throw new Error(`rotation button wrong in ${type}`);
    }
    if ((await page.locator('.path [data-layer]').count()) !== 6) throw new Error('the path does not show six layers');
    const number = (text) => Number(text.replace(/[^\d]/g, ''));
    const shown = async () => number(await page.innerText('.showing .shown'));
    const listSum = async () => (await page.$$eval('.countries .row b', (bs) => bs.map((b) => b.textContent))).map(number).reduce((a, b) => a + b, 0);
    const all = await shown();
    if (!all || (await listSum()) !== all) throw new Error(`country list ${await listSum()} against shown ${all}`);
    const sameHeight = async (what, selector) => {
      const hs = await page.$$eval(selector, (es) => es.map((e) => Math.round(e.getBoundingClientRect().height)));
      if (!hs.length || Math.max(...hs) - Math.min(...hs) > 1) throw new Error(`${what}: heights ${hs.join(' ')}`);
    };
    await sameHeight('layers', '.path .layer');
    await sameHeight('country boxes', '.path .chip-c');
    await sameHeight('country rows', '.countries .row');
    await sameHeight('path and lists columns', '.pathgrid > *');
    await sameHeight('filter bar', '.modsel select, .modsel .clear');
    // a layer, then a country: every number follows, the lists are read for the filter
    await page.locator('.path [data-layer="missing"]').click();
    await page.waitForTimeout(600);
    const missing = await shown();
    if (!missing || missing >= all || (await listSum()) !== missing) throw new Error(`layer filter: shown ${missing}, list ${await listSum()}`);
    if (number(await page.innerText('.path [data-layer="missing"] + .val b')) !== missing) throw new Error('the layer box and the filter disagree');
    const row = page.locator('.countries button.row:not(:has(b:text-is("0")))').first();
    await row.click();
    await page.waitForTimeout(600);
    const both = await shown();
    if (!both || both > missing || number(await page.locator('.countries .row[aria-pressed="true"] b').innerText()) !== both) throw new Error(`country filter: shown ${both}`);
    if (!/layer=missing/.test(page.url()) || !/country=[A-Z]{2}/.test(page.url())) throw new Error(`the filter is not in the address: ${page.url()}`);
    if (!(await page.locator('.lists .ips li').count()) || !(await page.locator('.lists .found li').count())) throw new Error('empty lists under the filter');
    await page.locator('.modsel .clear').click();
    await page.waitForTimeout(600);
    if ((await shown()) !== all || /layer=|country=/.test(page.url()) || (await page.locator('.modsel .clear').count())) throw new Error('Clear Filter did not restore the page');
    for (const width of [1440, 1280, 390]) {
      await page.setViewportSize({ width, height: 900 });
      await page.waitForTimeout(900);
      const over = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      if (over > 0) throw new Error(`Command Center at ${width}px: ${over}px sideways scroll`);
    }
    await page.setViewportSize({ width: 1280, height: 900 });
    // a system that asks for reduced motion: the path stands still at first, but its button works (as on the map)
    await page.evaluate(() => localStorage.removeItem('path_anim'));
    await page.emulateMedia({ reducedMotion: 'reduce' });
    await page.reload();
    const play = page.locator('.path header .icon-btn');
    await play.waitFor();
    await play.scrollIntoViewIfNeeded();
    await page.waitForTimeout(500);
    const picture = () => page.evaluate(() => document.querySelector('.path .draw canvas').toDataURL());
    const moves = async () => { const was = await picture(); await page.waitForTimeout(700); return (await picture()) !== was; };
    if (await moves()) throw new Error('reduced motion: the path animation starts by itself');
    if (await play.isDisabled()) throw new Error('reduced motion: the play button of the path is disabled');
    await play.click();
    if (!(await moves())) throw new Error('reduced motion: the path stands still after a click on play');
    await page.emulateMedia({ reducedMotion: null });
    await page.evaluate(() => localStorage.removeItem('path_anim'));
    await page.reload();
    await page.waitForSelector('.fm canvas', { timeout: 20000 });
    // stage 66: the particles are on their own canvas, so with a still camera MapLibre draws nothing while the flow runs
    await page.evaluate(() => scrollTo(0, 0));
    await page.locator('.fm .map').scrollIntoViewIfNeeded();
    const rot = page.locator('.mapwrap .rot');
    if ((await rot.getAttribute('aria-pressed')) === 'true') await rot.click();
    const flow = page.locator('.mapwrap button[aria-label*="flow animation"]');
    if ((await flow.getAttribute('aria-pressed')) === 'true') await flow.click();
    await flow.click();   // asked for by the user: it runs however slow the machine is
    const still = () => page.evaluate(() => new Promise((done) => {
      const box = document.querySelector('.fm .map'), map = box.__map, from = box.__flow.frames;
      let renders = 0;
      const count = () => renders++;
      map.on('render', count);
      setTimeout(() => { map.off('render', count); done({ renders, frames: box.__flow.frames - from }); }, 2000);
    }));
    let seen = await still();
    for (let i = 0; i < 20 && (seen.renders || !seen.frames); i++) seen = await still();   // until the last tiles are in
    if (seen.renders || !seen.frames) throw new Error(`still camera: ${seen.renders} map renders, ${seen.frames} flow frames in 2 s`);
    // every page of the sidebar is loaded when opened, and leaving the map takes its canvases with it
    const sidebar = await page.$$eval('#side a[href^="/"]', (as) => as.map((x) => x.getAttribute('href')));
    for (const href of [...sidebar, sidebar.find((h) => h.startsWith('/command-center')), sidebar.find((h) => h.startsWith('/security'))]) {
      await page.locator(`#side a[href="${href}"]`).first().click();
      await page.waitForSelector('main#main[aria-busy="false"]', { timeout: 30000 });
      await page.waitForTimeout(300);
      if (await page.locator('main [role=alert].box').count()) throw new Error(`error card at ${href}`);
    }
    const left = await page.locator('canvas.flow, .maplibregl-canvas').count();
    if (left) throw new Error(`${left} map canvases left after leaving the Command Center`);
    console.log(`ok   flow on its own canvas (no map render with a still camera), ${sidebar.length} sidebar pages load, no map canvas left behind`);
    // the home page map stays flat, without flags and without the switch
    await page.goto(BASE + '/');
    await page.locator('#home-map').scrollIntoViewIfNeeded();
    await page.locator('#home-map canvas').first().waitFor({ timeout: 15000 });
    if (await page.locator('#home-map .rot, #home-map .pin, #home-map .segs').count()) throw new Error('the home page map changed');
    await page.evaluate(() => localStorage.removeItem('map_type'));
    page.off('console', onError);
    if (errs.length || problems.length) throw new Error(`Command Center map: ${[...errs, ...problems].join('; ')}`);
    console.log('ok   Command Center: 2D and 3D, six layers, layer and country filter add up and clear, equal heights, no sideways scroll at 1440, 1280 and 390 px; home map unchanged');
  }

  // Security tables (stage 68): one row height, a "+N" button opens the details dialog with entries, Esc closes it and the
  // focus returns to the button; on a phone no sideways scroll
  for (const width of [1280, 390]) {
    await page.setViewportSize({ width, height: 900 });
    await page.goto(BASE + '/security?source=collector');   // its sample attack has two statuses, so there is a "+N"
    await page.waitForSelector('main#main[aria-busy="false"] .card.dense tbody tr');
    if (width > 560) {
      const uneven = await page.evaluate(() => [...document.querySelectorAll('.card.dense tbody')].map((t) => [...new Set([...t.rows].filter((r) => !r.querySelector('td.none')).map((r) => Math.round(r.getBoundingClientRect().height)))])
        .filter((hs) => hs.length > 1 || (hs.length && hs[0] !== 64)));
      if (uneven.length) throw new Error(`Security tables at ${width}px: row heights ${JSON.stringify(uneven)} (want 64)`);
    }
    const more = page.locator('.card.dense button.more').first();
    await more.click();
    await page.locator('dialog[open] .list li').first().waitFor();
    await page.keyboard.press('Escape');
    await page.locator('dialog[open]').waitFor({ state: 'hidden' });
    if (!(await more.evaluate((b) => document.activeElement === b))) throw new Error(`Security details at ${width}px: the focus did not return to the "+N" button`);
    const over = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    if (over > 0) throw new Error(`Security at ${width}px: sideways scroll by ${over}px`);
  }
  await page.setViewportSize({ width: 1280, height: 900 });
  console.log('ok   Security tables: rows of one height, "+N" opens the details, Esc closes and returns the focus, no sideways scroll at 1280 and 390 px');

  let failed = 0, checked = 0;
  for (const run of RUNS) {
    await page.evaluate((l) => localStorage.setItem('lang', l), run.lang);
    for (const p of PAGES) {
      const url = `/${p}${run.source ? `?source=${run.source}` : ''}`;
      problems = [];
      try {
        await page.goto(BASE + url);
        await page.waitForSelector('main#main[aria-busy="false"]', { timeout: 20000 });
        await page.waitForTimeout(800);   // late requests of the page (cards, charts)
        if (await page.locator('main [role=alert].box').count()) problems.push(`error card: ${(await page.locator('main [role=alert].box').first().innerText()).replace(/\s+/g, ' ')}`);
        const picked = await page.evaluate(() => document.querySelector('[role=radio][data-v][aria-checked=true]')?.dataset.v ?? null);
        if (picked !== null && picked !== (run.source || 's3')) problems.push(`source switch shows the wrong source: ${picked}`);
        // folder-wide volume band: on folder pages, never on a service page (its own numbers would contradict it)
        const band = await page.locator('section.vb').count();
        if (p.startsWith('services/') && band && new URL(page.url()).pathname.startsWith('/services/')) problems.push('volume band shown on a service page');   // (the collector source has no such service: its page opens the list of services)
      } catch (e) { problems.push(`did not load: ${e.message.split('\n')[0]}`); }
      checked++;
      const tag = `${run.lang} ${url}`;
      if (problems.length) {
        failed++;
        console.log(`FAIL ${tag}\n  ${problems.join('\n  ')}`);
        if (SHOTS) await page.screenshot({ path: `${SHOTS}/${run.lang}-${(run.source || 's3')}-${p.replace(/\//g, '_')}.png`, fullPage: true }).catch(() => {});
      } else console.log(`ok   ${tag}`);
    }
  }
  await browser.close();
  console.log(`${checked - failed}/${checked} pages ok`);
  process.exit(failed ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
