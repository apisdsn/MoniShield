# 09 — Project status and next steps

Snapshot of **2027-01-02**, written so that the work can continue on another machine (for example with Claude Code
on a local computer). Update this file whenever an item below changes. The stage-by-stage history is in
[`04-plan.md`](04-plan.md); how the code is arranged is in [`08-architecture.md`](08-architecture.md).

## Where things stand

| Area | State |
|---|---|
| Repository | `apisdsn/MoniShield` (public since 2026-10-28, started from one clean commit). Branches `dev` → `stg` → `prd`; `dev` is the default branch. Daily work happens here. The history before the public release, which still holds the client's data, is the private archive `apisdsn/MoniShield-internal`: read it if needed, never push to it or copy its history here. |
| Version | 2.0.0 + the *Unreleased* changes in `CHANGELOG.md` |
| Code | Clean architecture (domain / application / infrastructure / interfaces), enforced by `tests/test_architecture.py` |
| Language | Code, comments, docs, commit messages, server messages, API values, CLI output: English. UI: Indonesian and English. |
| Tests | pytest: every test passes on the sample lines in `tests/fixtures/` (2 skip without optional services). Web: build, `tools/check_i18n.mjs`, `tests/test_format.mjs`, `tests/test_state.mjs` (page addresses), `tests/test_calendar.mjs` (calendar logic), `tests/test_frames.mjs` (frame guard), `tests/test_lazy.mjs` (lazy pages), `tests/test_wire_browser.mjs` (encrypted answers in the browser). |
| CI | `.github/workflows/ci.yml`: commit messages, pytest, web build, Caddy configuration (`caddy validate` with the official image), browser smoke test (`tools/smoke_browser.cjs`, every page for all three sources and both languages); all must pass before the deploy job on `prd`, except that files which already passed every check (same file tree, recorded by an earlier green run) are not tested again. |
| Deploy | Automatic deploy of `prd` from this repository, first run 2026-10-28 (`2e564e4`, app healthy). Secrets in the GitHub environment `production`. |
| Server today | `/srv/MoniShield`, a checkout of this repository (compose project `monishield`, profiles `https,kafka`). The site's own values are in its `.env`; the portfolio site is `deploy/sites/portfolio.caddy` there (not in git). |

## What the owner asked for, and where it is

In order of the requests. "Plan" = section of [`04-plan.md`](04-plan.md).

**Redesign (stage 71 done, stages 73 and later next)**: the owner chose the style "Sheet" and the order menu/header/search, Overview and Availability, Security, Configuration, the other pages. Done: menu, header, user menu, the index pages `/services` and `/configuration`, and the search panel for pages, services, settings and log data ([`04-plan.md`](04-plan.md), stage 71). The pages themselves keep their contents until their own step.

**Incidents (stage 70, done, 2027-01-02)**: every switched-on alert is kept on the page **Incidents** with states, timeline and notes ([`15-incidents.md`](15-incidents.md)). Endpoints that do not answer and certificates that expire (stage 69) are recorded there too.

| # | Request | Result | Where |
|--:|---|---|---|
| 1 | Replace the static HTML dashboard with an application (ingest once a day, data per tab) | FastAPI + DuckDB + Svelte, stages 1–22 | PRD, DRD, TRD, plan |
| 2 | JWT sessions, PostgreSQL through an ORM | SQLAlchemy accounts, sessions, audit | plan stage 10 |
| 3 | Attack detection with OWASP CRS + CAPEC | `domain/detect.py`, paranoia levels | plan stage 21, [`04c-crs-detection.md`](04c-crs-detection.md) |
| 4 | Command Center, extra presentation (suggestions 1–9), Sync data button, MoniShield name and logo | | plan stages 22, 24, 25 |
| 5 | Import from S3, automatic S3 sync from a parent folder, folder upload from the browser, delete/restore folders | | plan deviations 25 (g), (h), (k), (l) |
| 6 | Swagger behind the same login; server text translated in English mode | `/api/docs` | plan deviation 25 (l) |
| 7 | Notifications (Telegram/Discord/email), 7-folder baseline, ready-made block list | | plan deviation 25 (n) |
| 8 | One Configuration page for all credentials, and all settings in `.env` | Configuration page writes `.env` | plan deviations 25 (o), (p) |
| 9 | Map flow animation towards the destination IP | `web/src/lib/mapFlow.js` | plan deviation 25 (q) |
| 10 | Logs from Rancher through Kafka, checkable like the existing logs | Consumer writes S3-style folders; LIVE map | plan deviation 25 (r), [`10-user-guide.md`](10-user-guide.md) |
| 11 | Docker Compose with pgAdmin and DbGate; a guide for a new VPS with a domain and automatic HTTPS | | [`06-docker.md`](06-docker.md), [`07-deploy-vps.md`](07-deploy-vps.md) |
| 12 | Own repository with dev/stg/prd branches and Conventional Commits | | plan stage 26, `CONTRIBUTING.md` |
| 13 | Clean architecture | | plan stage 27, [`08-architecture.md`](08-architecture.md) |
| 14 | English for commits, comments, docs, error messages, responses, CLI, GitHub Actions | | plan stage 28 |
| 15 | Kafka folders recognisable by name | "YYYY-MM-DD (Kafka)" | plan stage 29 |
| 16 | Rewrite the old commit history to English Conventional Commits, without `Co-Authored-By` | Done and force-pushed | plan stage 26 |
| 17 | GitHub Actions, then automatic deploy to the server without typing commands; remove `master` from the workflow | | plan stage 30, [`07-deploy-vps.md`](07-deploy-vps.md) §13 |
| 18 | A step-by-step release guide (which merge deploys, which merge button) | | [`07-deploy-vps.md`](07-deploy-vps.md) §13 |
| 19 | English documents including their titles, updated for local hand-over | This file, [`README.md`](README.md), `CLAUDE.md` | plan stage 31 |
| 20 | A README in the style of Best-README-Template | `README.md`; the detailed how-to moved to [`10-user-guide.md`](10-user-guide.md) | plan stage 31 |
| 21 | Encrypt the credentials in `.env` | Built, then **rolled back at the owner's request** before it was committed | — |
| 22 | Encrypt / obfuscate API responses and request payloads without loading the server | ECDH + AES-GCM bodies for the web UI | plan stage 32, [`10-user-guide.md`](10-user-guide.md) |
| 23 | Data retention (database, inbox) | Daily cleanup, Configuration → *Data retention* | plan stage 33 |
| 24 | Notification thresholds per service | Configuration → Notifications → *Spike thresholds* | plan stage 34 |
| 25 | Forgot password by email (unique temporary password), user emails, MoniShield letter for every email (also OTP), mail server settings | Sign-in page → *Forgot password?*; Manage users; Configuration → *Mail server (SMTP)* | plan stage 35, [`10-user-guide.md`](10-user-guide.md) |
| 26 | Users change their own email, verified through the old address | User menu → *Account email*; password + code to the old email + code to the new email | plan stage 36, [`10-user-guide.md`](10-user-guide.md) |
| 27 | Configuration in the sidebar as pop-ups, folding sidebar groups, object storage with a choice of providers (S3, R2, MinIO, Wasabi, GCS, Spaces, Azure), free-text region, `example.com` placeholders | Sidebar → *Configuration* | plan stage 37, [`10-user-guide.md`](10-user-guide.md) |
| 28 | Manage users must not change emails without a code (option B) | Admin enters a new address with own password; it counts once the user confirms the code; own email only via Account email | plan stage 38, [`10-user-guide.md`](10-user-guide.md) |
| 29 | English endpoints and web addresses, REST best practices, no `#` in web addresses | Renamed API paths (old ones removed), plain web paths served by the server, `monishield sync` command for scripts | [`03-trd.md`](03-trd.md) §5 |
| 30 | One date per folder: every screen and notification shows the day the logs cover (S3 and Kafka folders alike), not the folder name; a folder holds one source (S3 or Kafka), marked `(S3)` / `(Kafka)` | Folder picker, Trends, IP profile, Command Center, notifications; `logDay`/`fLabel` in `web/src/format.js` | [`10-user-guide.md`](10-user-guide.md) |
| 31 | S3 and Kafka are two separate data sources, each with its own database and folders; source switch in the header, `?source=` in the API, notifications from both | Header → *S3 \| Kafka*; `monishield ingest --source kafka` | [`10-user-guide.md`](10-user-guide.md) |
| 32 | Ingest 18× faster (59 MB folder 207 s → 11.6 s; 237 MB: 27 s); seconds per derive step reported | `monishield ingest`; status API `last.timings`; `db.insert_rows`, `rules.accounts` | plan stage 40 |
| 33 | Daily backup of both databases and the accounts, kept 7 days, optional copy to object storage, notified when it fails; restore command | Ingest & import → *Backup*; `monishield backup`, `monishield restore`; `S4_BACKUP_*` | plan stage 41, [`10-user-guide.md`](10-user-guide.md) |
| 34 | Redesign: one-row header, date shown once, Overview status card, neutral zeros, "not compared" once, service search in the sidebar, phone layout | Mockup artifact "Overview MoniShield — sebelum & sesudah" | plan stage 43 |
| 35 | Daily summary notification as a daily report (status, vs 7-day average, needs a look, ingest result, system), emoji on Telegram/Discord, no emoji in email, id/en | Configuration → Notifications → *Daily summary* | plan stage 46 |
| 36 | Total log lines and HTTP requests visible at once on every page (volume band with 7-day bars) | top of every analysis page | plan stage 47 |
| 37 | Daily report every day at a set hour, send the report of any older folder or every one not sent yet; sign-in page at `/login?next=…` | Configuration → Notifications; `/login` | plan stage 48 |
| 38 | Public home page at `/` (dashboard preview with sample data, traffic map without IPs, architecture, privacy, sign in) | `/`; Configuration → Home page | plan stage 49 |
| 39 | Home page: link preview card in ID/EN, dashboard preview with tabs (Overview, Security, Command Center), map loaded only near the screen, `robots.txt`; language from the browser on a first visit | `/`, `/?lang=en`; `monishield/interfaces/api/home_meta.py` | mockups "Saran 1" and "Saran 3" on the design canvas |
| 40 | No client data in the code: service names, event tag, business endpoints, hosts, server IP, upstream prefix, own network and the source link come from `.env`; tests, fixtures, examples and docs use example names, `example.com` and synthetic IPs; old-system comparison tools removed | `.env.example` §9, [`10-user-guide.md`](10-user-guide.md) *Site profile* | plan stage 50 |
| 41 | Every function, variable, file, i18n key and stored key in the code in English, following common naming practice | Renamed tools and tests; business metric keys migrated in place; `S4_ATTACK_RULES=legacy` | plan stage 50 |
| 42 | Real visitor IPs behind Cloudflare; WIB as configuration | `S4_TRUST_CLOUDFLARE`; `S4_TIMEZONE_OFFSET` / `S4_TIMEZONE_LABEL` ([`10-user-guide.md`](10-user-guide.md) *Time zone*) | plan stage 51 |
| 43 | Raw log lines of every service, searchable (all users for now; role per module later), no masking, audited | Raw Logs page in Analysis: text / regex / request ID / IP search over the folder's log files, follow a request across services, lines around an entry, `.log` download; `raw.search` / `raw.download` in the audit log | plan stage 53 |
| 44 | Scrolling pop-ups cut their own rounded corners | Dialog body scrolls, title and buttons stay | plan stage 53 |
| 45 | Code still had Indonesian (test data, comments) | Translated; `tests/test_language.py` guards it | CHANGELOG *Maintenance* |
| 46 | Search texts and IPs visible in request URLs (network panel, server and CDN logs) | Those reads are POSTed with an encrypted body; IP and search text in page addresses after `#` | [`10-user-guide.md`](10-user-guide.md) *Encrypted API traffic* |
| 47 | Home page and README up to date: four preview tabs including Servers, six feature cards, *Connect a Server in Two Commands*, updated How It Works and Privacy and Security, link preview with servers | `/`; `web/src/pages/Landing.svelte`, `web/src/lib/AppPreview.svelte`, `README.md` | plan stage 60 |
| 48 | Command Center: 2D/3D map with country flags and the flow of a request, like the approved mockup | 2D | 3D switch, flag labels and country list, Path of a Request, layer / country filter, source IPs and latest findings | [`10-user-guide.md`](10-user-guide.md) *The Command Center map*; plan stage 64 |
| 49 | A calendar for the log date in the header (the system list grew down the whole screen on macOS), like the approved mockup | Calendar of the days with logs, month view, Latest Logs; the same calendar in the upload card | [`10-user-guide.md`](10-user-guide.md) *Choosing a date*; plan stage 65 |
| 50 | A faster REST API (would a rewrite in Rust or Go help?) | The time is in the database queries, so improved in place: no look-ups for a missing pandas, page answers kept until data or settings change, encrypted answers compressed | [`08-architecture.md`](08-architecture.md); plan stage 67 |
| 51 | The Security page is slow to draw because of its tables; make them light and uniform, like the approved mockup | One row height, one value per cell, the rest in a details dialog; 50 rows first (5 on phones): 78,000 elements to about 7,000 | [`10-user-guide.md`](10-user-guide.md) *The Security tables*; plan stage 68 |
| 52 | Endpoints & SSL: know when an address stops answering or a certificate is about to expire, like the approved mockup | Page **Endpoints**: checks from MoniShield and from collectors, 30 days, outages, certificates, notifications | [`14-endpoints.md`](14-endpoints.md) |
| 53 | Incidents: what is still open, who is handling it and what was done, like the approved mockup | Page **Incidents**: states, timeline, notes, what helped last time, count in the sidebar | [`15-incidents.md`](15-incidents.md) |
| 54 | A calmer, more modern look and a shorter menu, like the approved mockups (style "Sheet") | In steps; the menu, the header and two index pages first | [`10-user-guide.md`](10-user-guide.md) *Menu and header*; plan stage 71 |

Questions answered along the way, recorded so they are not asked again:

- **Real phone test** (plan stage 12): done by the owner on 2026-10-08, no problems found.
- **Several admins** share one configuration: there is one `.env` per server and only admins can change it through
  the Configuration page. Per-admin settings do not exist.
- **Viewing Kafka logs**: Ingest & import → *Logs from Kafka* (status, counts, last 50 messages, "Check messages in
  topic"); folders appear in the folder picker as "YYYY-MM-DD (Kafka)" after the next ingest (every 5 minutes).
- **Rancher nginx logs**: configured as cluster-level logging (Cluster → Tools → Logging → Kafka output, Endpoint
  Type Broker, JSON parsing off). It needs permission on `clusterloggings`: Cluster Owner, or Project Owner of the
  `System` project. A project-level logging config only sees the namespaces of that project.

- **UI, 2026-11-04 (stage 55)**: language and theme are choices of the user menu since stage 71 (two buttons on the home and sign-in pages); wide screens are filled and
  scaled above 2200 px (`web/src/scale.js`, CSS zoom on `<html>`, so any new canvas or map code that reads pointer
  positions must be tested at 3840 px); the anti-slop rules (44 px touch targets, no looping animation, 12 px control
  radius, no text under 12 px) apply to new UI.

## Next steps (in order)

000000000. **Endpoints & SSL (stage 69, done, 2027-01-02)**: the Endpoints page, checks from this server and from collectors, notifications ([`14-endpoints.md`](14-endpoints.md)). Open: a collector resolves names and follows redirects itself, so the address rules for its checks cover literal addresses only; Kubernetes collectors cannot check; the Incidents feature will read `EndpointService.problems()`.
00000000. **Notifications for server metrics and collectors (stage 63, done, 2026-11-15)**: events *Unusual Server Values* (off by default), *Disk Almost Full* and *Collector Offline* (on by default) with counts and a link only ([`13-metrics.md`](13-metrics.md) section 9a, [`10-user-guide.md`](10-user-guide.md) *Notifications*). Open: an `.env` with an explicit `S4_ALERT_EVENTS` list needs the new events ticked on the page; no quiet period.
0000000. **Analysis pages for any log (stage 62, done, 2026-11-15)**: Availability, Root Causes, Request Tracing, Containers and Business for the Collector source, and Configuration → *Analysis Settings* ([`10-user-guide.md`](10-user-guide.md), *Analysis Settings*). The S3 and Kafka numbers are unchanged (tests/test_api.py, tests/test_http_cards.py). Open: a re-parse of lines already read when the request ID field changes (new lines only for now); log line rules for services read by the legacy Spring Boot format; the Containers page lists only containers the Servers metrics know.

000000. **Server details (stage 61, done, 2026-11-06)**: the Servers page has a details card and Load Average and Disk I/O charts ([`13-metrics.md`](13-metrics.md) sections 1, 2, 10). Existing collectors send the new numbers only after `install.sh --upgrade` (Windows `install.ps1 -Upgrade`, Kubernetes `helm upgrade`); until then the page shows the upgrade line. Not done: architecture of the server (only read from the OS text when it names one), network values on Kubernetes nodes.

00000. **Home page and README (stage 60, done, 2026-11-06)**: the home page follows the approved mockups; the preview labels "Errors" and "Warnings / App 4xx" are the mockup's wording, while the app's own Overview still says "Error" and "Warning / App 4xx" (align one of them when the owner decides).

0000. **Log Formats page (stage 59, done, 2026-11-06)**: Configuration → *Log Formats* ([`11-log-formats.md`](11-log-formats.md) section 6a). Open: step 1d (`auto` detection, a per-file re-parse when a rule changes, CLI `formats list/test`); until then *Read Today Again* is the way to apply a new rule to files already read. The HTTP cards fall back to the busiest access log when a folder has no ingress.

000. **Remove the `/api` alias** (stage 58): delete `monishield/interfaces/api/versioning.py`, its line in `app.py`, the `sent_path` use in `wire.py`, the old `/api/docs` entry in `web/src/App.svelte` and its tests, one release after the move to `/api/v1`. After the stage 58 release run `install.sh --upgrade` on every collector host (there are no aliases for the old collector paths).
00. **Live map from a collector (stage 57, done, 2026-11-05)**: owner steps for production: add the rule `match = "monishield-https-1"`, `format = "caddy-json"` to the server's log-formats file (`docs/11-log-formats.md`, section 2a), redeploy (the Caddy container is recreated and starts writing the JSON access log; `DOCKER_ACCESS_LOG=0` turns it off), then run `install.sh --upgrade` on the collector host. Needs the GeoLite2 file the ingest already downloads (MaxMind key); without it nothing is drawn. Checked with a real `otelcol-contrib` 0.163.2 reading a file of Caddy JSON lines into a local MoniShield (rule `caddy-json`, fake GeoLite2 file with five test blocks): `/api/v1/live/map?source=collector` streamed `{p: [[lat, lon, n, module], …]}` for all five locations, the Command Center showed the LIVE badge, and the old collector paths answered 404. The generated Caddy files were not run through the `caddy` binary (see the report of 2026-11-05); the text is covered by tests.
0. **Before relying on forgot password in production**: fill in Configuration → Mail server (SMTP), send the test email,
   and give every user an email address in Manage users (or let users set their own under *Account email*). Users without an email still need an admin to reset them.
1. **Archive the internal repository**: in `apisdsn/MoniShield-internal`, delete the `production` environment secrets
   (or turn Actions off) so nothing deploys from it, and keep it private. `apisdsn/dashboard-logging` private too.
2. **Rancher → Kafka for ingress-nginx**: ask a cluster owner to grant the `clusterloggings` permission, or to create
   the cluster-level Kafka output, so that nginx lines (needed for the map and attack detection) arrive.
3. **Next release**: add `S4_TRUST_CLOUDFLARE=true` to the server's `.env` right before the release reaches `prd` (the
   running version refuses unknown keys), so the audit log and login limits see visitors instead of Cloudflare servers.
4. **Check `S4_IMPORT_REGION`** on the server: it no longer defaults to `ap-southeast-3`; set it in Configuration →
   Object storage if S3 requests should go straight to the bucket's region.
5. The old checkout `/srv/dashboard-logging/v2` on the server can be removed once nothing points to it.

6. **Configurable log formats** (stage 52, [`11-log-formats.md`](11-log-formats.md)): approved; step 1a (rules model,
   file, validation), 1b (common formats read into `http_access` / `app_line`, unread lines counted) and 1c (pages, CRS
   detection and map read the new tables, unread-line rate on the Service page; existing folders are derived once more
   after the upgrade) done. Server and container metrics (stage 56, [`13-metrics.md`](13-metrics.md)): done: receiver, store, roll-up, unusual values, the Servers page, metric options and groups on the Collectors page, the metrics database in the backup. Next: Kubernetes per-container metrics, notifications for unusual values, endpoint checks. Collector (stage 54, [`12-collector.md`](12-collector.md)): steps 1 (OTLP/JSON log records read into lines),
   2 (collector registry, enrollment tokens, keys) and 3 (the `POST /api/collector/v1/logs` receiver writing to the collector
   inbox) done; 4 (the third source `collector`: own database, ingest of `CollectorFeed.pending`, catch-up, retention, notifications, backup, header switch) done; 5 (configuration writer, `install.sh` / `install.ps1`, options per collector) done; 6 (Collectors page) and 8 (receiver subdomain `DOCKER_INGEST_DOMAIN`, optional `DOCKER_MAIN_CLOUDFLARE_ONLY` guard; owner steps in `07-deploy-vps.md`) done; step 7 (end-to-end check with a real `otelcol-contrib`) is still open (a real Docker run of 2026-11-05: container names come from name links kept by `docker-names.sh`; `docker_observer` was tried and dropped because it misses containers without an exposed port, see "Docker container names" in `12-collector.md`). Collector follow-ups of 2026-11-05 (owner test on the production Docker host): journald has one service per program, the "few lines" banner skips the folder still filling, the sidebar has no service search, and the header controls are one 44 px family with a keyboard-only focus ring. Then 1d
   (`auto` detection, per-file re-parse, CLI) and 1e (Log formats page, docs).

## Known issues

- Turning the globe redraws the whole map at every step (about 120-200 ms per frame with software WebGL, far less on a GPU); on a
  device that cannot keep up the rotation stops by itself (stage 66).
- After leaving the Command Center once, that first page stays in memory (held by a MapLibre internal); it does not grow with more
  visits (stage 66).
- Existing installations keep their `countries.geojson`; the smaller file of stage 66 comes when the map files are built again.

- Fixed 2026-10-12: the S3 sync used to skip dates that already had a Kafka folder. Now, once Kafka writes the next
  folder, the S3 copy of that date is fetched and replaces Kafka's files of the same services (services only Kafka has
  are kept); Kafka lines that arrive later for that date are dropped.
- Credentials entered on the Configuration page are stored in `.env` in plain text (encrypting them was tried and
  rolled back at the owner's request): protect the file permissions (the app writes it as group 10001, mode 660).
- HSTS includes subdomains: every subdomain of the served domains (also `apisdsn.com` through `deploy/sites/`) must work
  over https; a broken one is undone with `max-age=0` ([`07-deploy-vps.md`](07-deploy-vps.md) *HTTPS and HSTS*).
- Encrypted API bodies only keep JSON bodies out of the network panel and passive proxy/CDN logs: not a defence against
  an active man in the middle (unauthenticated handshake, downgrade to plain JSON), the tab or the server, and not an
  access control ([`10-user-guide.md`](10-user-guide.md) *Encrypted API traffic*).
- Encrypted API bodies need WebCrypto, which browsers only offer on HTTPS or `localhost`; over plain `http://` to a LAN
  address the web UI falls back to plain JSON. URLs (paths, query strings) and the live map stream stay unencrypted.
- With retention on, DuckDB reuses the space of removed folders for new data; the database file itself does not shrink.

## Continuing on a local machine

```sh
git clone https://github.com/apisdsn/MoniShield.git && cd MoniShield
git checkout dev
git config core.hooksPath .githooks              # rejects non-Conventional commit messages
cp .env.example .env && chmod 600 .env           # local values only; never commit .env
python3 -m venv .venv && .venv/bin/pip install -e ".[test,s3,kafka]"
(cd web && npm ci && npm run build)
.venv/bin/python -m pytest -q                    # expect only skips for old-system comparisons
.venv/bin/python -m monishield serve             # http://127.0.0.1:8000
```

With Claude Code, `CLAUDE.md` in the repository root is loaded automatically; it lists the working rules that were
agreed with the owner. Start a session by reading this file and asking for the next step from the list above.
