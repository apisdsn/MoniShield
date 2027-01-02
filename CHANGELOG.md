# Changelog

The format follows [Keep a Changelog](https://keepachangelog.com/id/1.1.0/); versions follow [SemVer](https://semver.org/lang/id/).
Starting with this repo, every commit uses [Conventional Commits](https://www.conventionalcommits.org/id/v1.0.0/)
(see `CONTRIBUTING.md`), so the *Unreleased* section can be assembled from the commit history.

## [Unreleased]

### Fixed
- The play button of the **Path of a Request** works when the system asks for reduced motion: the animation is paused at first instead of locked.

### Changed
- **New menu and header** (stage 71): the menu has four named groups (Monitor, Investigate, Performance, Infrastructure) with Services and Configuration at the bottom; the header shows where you are, and language, theme, time zone and ingest state are in the user menu. New pages `/services` and `/configuration` list the services and the settings; an unknown service opens the list. Search (`Ctrl+K`) also finds pages, services and settings, below them IPs, accounts, request IDs and URLs as before. The signed-in app has a flat new look with the Geist font; no function is gone.
- **Lighter Security tables** (stage 68): the five tables have one row height and one value per cell, with "+N" opening a details dialog (all entries, filter, Copy All); 50 rows first, 5 on phones, and the page answer carries 50 rows per table. With 1 million lines a day the page went from 78,000 elements to about 7,000. Three table titles are shorter.
- **Faster page answers** (stage 67): DuckDB no longer looks for a missing pandas on every query parameter, page answers are kept until the data or the settings change, and large encrypted data answers are compressed before encryption (Security about 586 KB -> 90 KB). The content of the answers is unchanged.
- **Faster CI**: files that already passed every check are not tested again in the next stage (pull request, `dev`, `stg`, `prd`), and the Python tests run on four cores (`docs/07-deploy-vps.md` §13).
- **Smoother UI** (stage 66): the Command Center map animation no longer redraws the map, the rotation and animations slow down or stop on a device that cannot keep up, filter clicks answer at once, pages load when first opened, `countries.geojson` is smaller and static files are cached. The design is unchanged.

### Added
- **AI Models, server part** (stage 72): connect AI providers, choose models and limits, and ask for a suggested log format or analysis settings; private values are masked, a preview comes before sending, and nothing is saved by a model ([`docs/16-ai.md`](docs/16-ai.md)). API only; the pages follow.
- **Incidents** (stage 70): every alert that is switched on is kept on one page with its state (new, acknowledged, resolved), a timeline, notes and what helped last time; repeats count up on the same incident and it resolves by itself when the value is back to normal. The sidebar counts the new ones ([`docs/15-incidents.md`](docs/15-incidents.md)).
- **Endpoints & SSL** (stage 69): a page that shows whether addresses answer and when their certificates expire, checked from MoniShield and from collectors, with 30 days of history, outages, and notifications for an endpoint that does not answer and for certificates that expire soon (`docs/14-endpoints.md`). Collectors that are given an endpoint need their update command once.
- **A calendar for the log date** (stage 65): the date in the header opens a calendar of the days that have logs (incomplete and empty days marked, line and request counts, a month view, Latest Logs) instead of the list the operating system drew; the upload card's date field uses the same calendar.
- **Command Center map in 2D or 3D, with country flags, and the Path of a Request** (stage 64): a globe that turns slowly in the World view, flag labels and a tint per country, a country list, the layers a request ends in (attack, limit, denied, not found, server error, answered), source IPs and latest findings, and one layer / country filter in the address (`path` in `GET /api/v1/folders/{folder}/command-center`, new `GET /api/v1/folders/{folder}/request-path`, `countries.geojson` from the next ingest). Existing numbers are unchanged; the home page map stays as it was.
- **Module names keep a container's replica number** (stage 64): only a port (2 to 5 digits, `ns-svc-8080`) is dropped from an upstream, so `web-1` stays `web-1` in the map, the flows table, the live map and its service page, which now shows its map.

### Changed
- **Servers containers table**: every row has one height (names and images stay on one line with an ellipsis and the full text in the title; Memory and Network never wrap), and a container with no log lines in today's collector folder shows "No log lines today" instead of the Raw Logs link (`logs_today` in the `POST /api/v1/servers/host` answer). The page title no longer shows a focus ring after a page change.
- The date picker is hidden (not greyed out) on the Servers, Collectors and Log Formats pages, which do not depend on a date; the source switch is hidden there too.
- Collectors list: counts in the UI font with equal-width digits, the selected row is marked by a background and a bar on its left edge.
- **Servers reads carry their parameters in the encrypted body**: `POST /api/v1/servers` with `{range}` and `POST /api/v1/servers/host` with `{cid, host, range}` replace the GET forms, so a host name never stands in a URL, a proxy log or the browser's network panel (`docs/13-metrics.md`).
- **Faster production deploys**: a merge of `stg` into `prd` whose files already passed every check (same file tree as the merged `stg` commit with a green CI run) skips the checks and deploys at once; any other change on `prd` runs every check first (`docs/07-deploy-vps.md`).
- **Breaking: every endpoint is under `/api/v1`** (stage 58). The collector machine API moved to `/api/v1/collector/enroll`, `/config`, `/logs` and `/metrics`; the collector's `otlp_http` exporter now has explicit `logs_endpoint` and `metrics_endpoint`. There are no aliases for the old collector paths: after the release run `install.sh --upgrade` (Windows `install.ps1 -Upgrade`) on every collector host. Unversioned: `/api/health`, `/collector/install.sh` and `.ps1`, the pages. For one release an unversioned browser path (`/api/me`, …) is rewritten to `/api/v1/…` with `Deprecation: true`, so an open tab keeps working (also with encrypted bodies); the collector receiver host allows only `/api/v1/collector/*` and the install scripts. Swagger is at `/api/v1/docs`. Rule (`docs/08-architecture.md`, "API versions"): additive changes stay in v1, a breaking change gets `/api/v2` and v1 answers `Deprecation` / `Sunset` until it is removed.

### Added
- **Notifications for server metrics and collectors** (stage 63): events *Unusual Server Values*, *Disk Almost Full* and *Collector Offline* (with a "back online" message), checked every 5 minutes, once per item until it clears; messages carry counts and a link only, never a host, container, collector or mount point name.
- **Analysis pages for any log, and Analysis Settings** (stage 62): Availability, Root Causes, Request Tracing, Containers and Business now work for sources without nginx-ingress or the events service (typically the Collector): requests, 5xx, P95 and the endpoints that fail or are slow from the access log; the most frequent error messages and the upstream errors; tracing by a request ID that the access log and an application log both write (with a setup card when none is found); the Pods page is *Containers* on Docker hosts; business metrics as rules. A new admin page, Configuration → *Analysis Settings* (`/admin/analysis`, file `analysis.toml`, `S4_ANALYSIS_FILE`, API `/api/v1/admin/analysis`), picks the access log and the application logs per source, names the request ID field (read for new lines only) and holds the business rules, with *Test on This Folder*. The S3 and Kafka numbers do not change.
- **Server Details, Load Average and Disk I/O on the Servers page** (stage 61): a details card (uptime, load 1 / 5 / 15 min against the cores, CPU cores, memory, disk, containers, collector version, operating system) beside the server card, and six charts in a 3-column grid with Load Average and Disk I/O added; the collector now also sends load 5 and 15 minutes, the core count, uptime and disk read/write bytes (numbers only), so existing collectors need `install.sh --upgrade` (Windows `install.ps1 -Upgrade`, Kubernetes `helm upgrade`); a server on an older configuration shows a line asking for it. The six charts share one time axis and one y-axis width, Load Average ticks are whole numbers, the details card sits under the server card below 1200 px so no tile text is cut, and the home page preview's Servers tab shows the same layout.
- **Getting Started on the home page** (stage 60): five steps as tabs (Sign In, Bring In the Logs, Check the Formats, Read the Dashboard, Get Notified), each with the place in the dashboard, four instructions and a small sample screen, between Main Features and *Connect a Server*; the navigation gets *Getting Started*.
- **Home page brought up to date** (stage 60): the dashboard preview has four tabs (Overview, Security, Command Center, Servers) with the app's sidebar and header; Main Features lists six cards (Server and Container Metrics, Raw Logs and Request Tracing added); the new section *Connect a Server in Two Commands* shows the collector commands per platform (built from `web/src/collectors.js`, so they cannot drift); How It Works and Privacy and Security describe collectors, Caddy and server metrics; the link preview texts and images mention servers. README.md rewritten for the current product.
- **Log Formats page** (stage 59, step 1e of `docs/11-log-formats.md`): Configuration → *Log Formats* (admin, `/admin/log-formats`). The *Services* tab lists every service of the last 7 days per source with its host, lines today, share of lines read and a Format select (a suggestion from the last 200 lines, *Test Lines* on the last 5); the *Rules (Advanced)* tab edits the rules in order. Saving writes `log-formats.toml` (temporary file, then rename) and puts the rules in use at once, without a restart; *Read Today Again* reads today's folder of a source anew. Changing a format of one service writes a rule `namespace/service` above the rule that reads it. API under `/api/v1/admin/log-formats` (POST for every read, because host names and log lines must not stand in a URL; audit entries `log_formats.save`, `.suggest`, `.test`, `.read_today`). Comments of a hand-written file are not kept when the page saves.
- HTTP cards from any access log (stage 59): when a folder has no `nginx-ingress-controller` lines, the Command Center ("HTTP Requests", "5xx Responses", requests per hour), the volume band, the Overview 5xx rate and Trends use the access-log service with the most requests; the label names the service ("HTTP Requests · monishield-https-1"), and "No Access Log" shows only when the folder has none. Folders with the ingress keep their numbers.
- Collectors: the four status tiles are the status filter (toggle buttons, "Show All", a line saying what is filtered); the segmented filter next to the search box is gone. The *Sends* chips stay on one line with a "+N" chip for the rest.
- Live map from collector logs (stage 57): the HTTP access lines that arrive through the collector receiver feed the Command Center live map (**LIVE** badge) like Kafka's nginx lines. One live hub per source (`application/live_map.py`); `GET /api/live/map?source=kafka|collector` serves the hub of the page's source (204 when it is not running). Lines of services whose log-formats rule is an http rule are read with that rule's reader; the location comes from the collector database or an offline GeoLite2 lookup with a bounded cache, so a new visitor shows at once; at most 2,000 lines per request go to the map and the stream carries coordinates, counts and the module only. Checked with a real `otelcol-contrib` reading a file of Caddy JSON lines.
- `caddy-json` log format: reads Caddy's JSON access log (client IP with a fallback to the socket address, the first element of header lists, seconds as milliseconds); Caddy's own lines count as unread. A `json` / `logfmt` rule may now map a list element (`request.headers.User-Agent[0]`) and set `duration_unit` (`ms`, `s`, `us`, `ns`).
- MoniShield's own Caddy writes a JSON access log to stdout (`DOCKER_ACCESS_LOG`, default 1; 0 turns it off), without cookies, authorisation headers, the encrypted-body header, answer headers or TLS details. Behind Cloudflare the visitor is `request.client_ip` (trusted proxies generated from the same range list as the origin guard by `tools/cloudflare_ips.py`). The collector receiver host is not logged. For production: add the rule `match = "monishield-https-1"`, `format = "caddy-json"` to the server's log-formats file, redeploy, and run `install.sh --upgrade` on the collector host.
- Servers page (stage 56, round 2): sidebar entry after Raw Logs, `/servers`. A banner for unusual values (container: "Open Its Logs") and almost-full disks, one card per server (CPU, memory, disk bars, status), four charts (CPU, memory, disk of `/`, network) for 1 h, 24 h, 7 d or 30 d, and a containers table with a 24-hour memory sparkline (cards on a phone). Raw Logs opens at `#pod=<host>&svc=<container>`. The Collectors Add and Change Inputs dialogs have a Metrics group (Server Metrics; Container Metrics for Docker only) with the measured storage note (about 80 MB for one server with 20 containers).
- Collector groups: an optional group per collector (`group_name`, 40 characters, a name that differs only in case joins the existing group, audit entry `collector.group`). The Collectors page lists collectors in sections per group with search, a status filter and Collapse All / Expand All (folded state kept per browser); the Servers page shows its cards under the same headings with a group filter.
- Capitalisation of the UI text: labels in Title Case, sentences in sentence case with a period, in both languages; the rule is in `docs/08-architecture.md` and checked by `tools/check_i18n.mjs` (`--fix` rewrites findings). The CSS no longer changes case.
- Backup: `metrics.duckdb` is part of the daily backup (`metrics.duckdb.gz`) and of `monishield restore`.
- Tests: the collector admin calls and the Servers reads under encrypted bodies (`tests/test_wire_collectors.py`); the smoke test checks both pages read only encrypted `/api` answers; `tools/seed_metrics.py` gives the smoke server sample servers in three groups.
- Servers read API (stage 56, part 3): `GET /api/servers` and `GET /api/servers/host` give every signed-in user the servers and containers collectors report (current values, disks, charts for 1 hour to 30 days, containers with a memory sparkline), the CPU and memory that are far above the same hour of the earlier days (`unusual`, with when it started) and mount points that are 90 % full. A background thread rolls the finished hours up and deletes points older than `S4_METRICS_RAW_DAYS` and hours older than `S4_METRICS_HOUR_DAYS`; deleting a collector deletes its metrics.
- Collector metrics (stage 56, part 2): `POST /api/collector/v1/metrics` receives the OTLP/JSON metrics of the collector (same key, gzip, size, rate, busy and free-disk rules as the log receiver) and stores server values (CPU, memory, disk per mount point, network bytes per second, load) and container values (CPU, memory and its limit, network, restarts) in their own file `metrics.duckdb`. Other metrics, process data and addresses are never kept. New settings `S4_METRICS_RAW_DAYS` (7) and `S4_METRICS_HOUR_DAYS` (90).
- Collector metrics (stage 56, part 1): the options `host_metrics` (every platform) and `container_metrics` (Docker hosts) add a `metrics` pipeline to the collector configuration: the `hostmetrics` receiver (CPU, memory, load, file systems, network traffic; never process data), the `docker_stats` receiver and the exporter's `metrics_endpoint`. New collectors have them on; existing ones stay off until an admin turns them on and runs `install.sh --upgrade`. The upgrade also recognises a Docker host that sends container metrics only.
- Collector: `install.sh --upgrade` (Windows: `install.ps1 -Upgrade`) refreshes an installed collector in place with its installed key: current configuration, Docker name helper and timer, restart. The Collectors page shows the command for every enrolled collector.
- Collector: Docker containers are named like `docker ps` instead of the first 12 characters of the id. The installer adds a small
  helper script and a systemd timer (every 15 s) that keep `<container name>.log` links to the container logs, and the collector reads
  those links, also for stopped containers, with saved offsets. An existing Docker collector gets the names with `install.sh --upgrade`.
- Collector step 8 (`docs/12-collector.md`): `DOCKER_INGEST_DOMAIN` makes Caddy serve a DNS only receiver host with its own
  Let's Encrypt certificate (only the receiver and install scripts, 404 elsewhere); the Collectors page and install scripts use it when
  `S4_COLLECTOR_PUBLIC_URL` is empty; optional `DOCKER_MAIN_CLOUDFLARE_ONLY=1` guard (`tools/cloudflare_ips.py`); a deploy
  recreates Caddy when its files change.
- Collector step 6 (`docs/12-collector.md`): the Collectors page (Configuration group, admins): status counts, table or list with
  what each collector sends, a details panel, add dialog per platform with the enrollment token and install commands, replace
  key, change inputs, revoke, delete; the list answer carries the receiver's counts; Raw Logs opens at `#pod=<host>`.
- Collector step 5 (`docs/12-collector.md`): the collector's YAML (Helm values for Kubernetes) is written per platform and
  chosen log inputs (file groups, journald, Docker, Windows Event Log), with a disk queue and the key kept out of the file;
  the choice is stored with the collector (`options`, `PUT /api/admin/collectors/{id}/options`); enrollment answers the
  configuration, `GET /api/collector/config` returns the current one; public `install.sh` (systemd) and `install.ps1`
  (Windows) with a SHA-256 check; `S4_COLLECTOR_OTEL_VERSION` (0.163.2) and `S4_COLLECTOR_PUBLIC_URL`; `tools/fetch_otelcol.py`.
- Collector step 4 (`docs/12-collector.md`): the collector is the third data source next to S3 and Kafka, with its own
  database, inbox, ingest (`S4_COLLECTOR_INGEST_SECONDS`, folders the receiver wrote, plus an ingest of the whole inbox at start), retention,
  notifications, backup and a third option "Collector" in the header switch (`?source=collector`, `--source collector`).
- Collector step 3 (`docs/12-collector.md`): `POST /api/collector/v1/logs` receives OTLP/JSON log batches (Bearer key, gzip,
  size, rate and free-disk limits, OTLP partial-success answer) and appends the lines to the collector inbox
  (`S4_COLLECTOR_INBOX_DIR`, `S4_COLLECTOR_MAX_BODY_MB`, `_MAX_RAW_MB`, `_RATE_PER_MIN`, `_MAX_CONCURRENT`, `_MIN_FREE_MB`).
- Collector step 2 (`docs/12-collector.md`): admins register collectors; a one-time enrollment token (24 h) is exchanged once
  for the collector's own key (stored as a hash); keys can be replaced (old key works 24 h more) and revoked; audited.
- Collector step 1 (`docs/12-collector.md`): OTLP/HTTP JSON log records are read into namespace, service, pod or host, line,
  time and an hourly inbox file path (Kubernetes, Windows Event Log, journald, Docker, plain files), with rejected
  records counted by reason.
- Log format rules per service (step 1a of `docs/11-log-formats.md`): `log-formats.toml` (`S4_LOG_FORMATS_FILE`, example
  `log-formats.example.toml`) lists, first match wins, which preset or format (`json`, `logfmt`, `regex`, …) reads each
  service; a file that cannot be used stops the start with the rule's position. Without the file the built-in rules
  equal today's parsers.
- Common log formats (step 1b): services whose rule names `nginx-combined`, `apache-combined`, `json`, `logfmt`, `syslog`,
  `regex` or `plain` are read into the new tables `http_access` and `app_line` (multiline stack traces, level words, time
  formats); lines a format cannot read are counted per file (`lines_unmatched`). The pages read these tables from step 1c on;
  sites without `log-formats.toml` are read exactly as before.
- Pages read the common log formats (step 1c): services read as `nginx-combined`, `json`, … now appear in the service
  numbers, hours, status codes, endpoints, IPs, the map and (access logs) OWASP CRS attack detection; the IP profile and
  search find them. The Service page shows the format in use and the share of unread lines. Existing folders are derived
  once more after the upgrade, without re-parsing.
- Raw Logs page (Analysis): search the original lines of every service in the folder's log files by text, regular
  expression, request ID or IP, filtered by service, pod, level/status and local time; follow one request across
  services, see the lines around an entry, download the matches as a `.log` file. Open to every signed-in user, text as
  written; every search and download is recorded in the audit log (`raw.search`, `raw.download`).
- Time zone of the site as configuration: `S4_TIMEZONE_OFFSET` (default `+07:00`) and `S4_TIMEZONE_LABEL` (default `WIB`) set the
  local time of pages, hours, folder dates and the daily jobs, and the label shown in the UI. Folders derived with another
  offset are derived again on the next ingest; existing data counts as +07:00, so nothing changes for current sites.

### Changed
- The sign-in page and the home page use the same language menu (globe button, ID/EN) and theme icon button as the dashboard header, 44 x 44, with line icons only (the coloured sun emoji is gone).
- The theme control in the header is an icon button (moon in the dark theme, sun in the light theme) like search and sync, instead of a switch; its tooltip says what a click does.
- Header controls (source switch, date picker, search, sync, language, theme switch, user button) look like one family: 44 px high, the same 1 px border, background and 12 px radius, on desktop and phone. The focus ring shows for keyboard focus only and is the same on every control; a dialog or menu closed with the mouse no longer leaves a ring on the button that gets the focus back.
- The sidebar no longer has the "Search services" field; the Services group lists every service as before.
- Collectors page: labels, headings, column headers and buttons use Title Case like the rest of the app (for example "Replace Key", "Last Seen", "Log Lines"); the received, stored and rejected counts say "since the server last started"; Indonesian uses "Log Mentah" for Raw Logs.
- Header: the language is a globe button with a two-row menu and the theme is a dark-theme switch, both in front of the
  user button (they left the user menu). The user menu keeps reload and the account items.
- Wide screens: the signed-in content fills the width next to the sidebar (no 1740 px cap); above 2200 px of window width
  the app is drawn larger by width / 2200, at most 1.6 (`web/src/scale.js`). Chart pointer positions and `vh` heights are
  corrected for the zoom.
- Sidebar Configuration labels are in Title Case without bracketed notes ("GeoIP", "Mail Server", "Server Keys"); the
  pop-up texts still name MaxMind, SMTP and the `.env` file.
- Anti-slop audit: 44 px touch targets on phones and coarse pointers, no endless pulse on the live dots, a flat primary
  colour, a 12 px radius for controls (pills only for chips, badges, dots and the theme switch), normal-case labels,
  font sizes in rem and none below 12 px.
- Plain section comments instead of separator lines; CSS animations `spin` and `shimmer` (English names).
- Pop-ups: only their content scrolls; the title and buttons stay in place and the scrollbar no longer cuts the rounded
  corners.
- No client data in the code: the service folder names of each log role (`S4_SERVICE_NAMES`), the events tag (`S4_EVENT_TAG`), the
  Business endpoints (`S4_BUSINESS_ENDPOINTS`), hosts, server IP, upstream prefix, DNS upstream and own network
  (`S4_BLOCKLIST_EXCLUDE_ORG`, also tags "Own network" in IP cells) come from `.env`; the defaults name nothing real. The home page
  "Source code" link is `S4_SOURCE_URL`, the preview shows the address being visited, the deploy clones the repository CI runs in,
  and extra Caddy sites live in `deploy/sites/*.caddy` on the server. `/api/meta` sends `roles` and `own_org`; the Security
  finding for failed logins from the own network is `own_network_login_ips` and the Tracing reason is `no_events_service`.
- Tests, fixtures, `.env.example`, `config.example.toml` and the docs use example names, `example.com` and synthetic IPs; the
  old-system comparison tools and tests (`tools/kesetaraan.py`, `tools/acuan_lama.py`, `tests/test_equivalence.py`,
  `docs/00-reference.json`) are removed, so no test is skipped for missing old files.
- Indonesian names in the code are English: variables, functions and test names, the tools (`tools/measure.py`,
  `simulate_year.py`, `check_commit.sh`, `check_i18n.mjs`, `check_contrast.mjs`, `fetch_crs.py`, `check_docker.cjs`),
  `tests/fake_s3.py`, i18n keys (`file.*`, `imp.ph.*`, `ingest.failed`, `biz.*`), the IP CSV columns, the business metric keys
  (`reports_created`, `otp_verified`, …; stored keys are rewritten once when the database opens) and `S4_ATTACK_RULES=legacy`
  (`lama` still accepted). The sidebar now names a failed last ingest instead of showing a raw dictionary key.

### Security
- No personal data in URLs: the global search, table filters, the IP profile and Raw Logs (search, context, download) are
  sent as POST with the parameters in the encrypted body (new POST forms of those reads; the GET forms stay for scripts),
  and page addresses carry an IP or a search text after `#` (`/ips?folder=…#ip=…`, `#search=…`), which browsers never
  send to a server. Old addresses still open.
- Behind Cloudflare the visitor's own address is used for the audit log and the login limits per IP: `S4_TRUST_CLOUDFLARE=true`
  reads `CF-Connecting-IP`, believed only from Cloudflare's ranges (`S4_CLOUDFLARE_IPS`, built-in list), so a request sent
  straight to the server cannot pick its own address.
- HSTS on the `https` profile includes subdomains (`max-age=31536000; includeSubDomains`, no `preload`); the extra sites in
  `deploy/sites/*.caddy` use the same header. Every subdomain must then work over https; `docs/07-deploy-vps.md` explains
  the `max-age=0` way back.
- Encrypted API bodies: the comments, `.env.example` and the user guide now state the real scope. They keep JSON bodies out
  of the network panel and passive proxy/CDN logs only; an active man in the middle can swap the unauthenticated keys or
  downgrade to plain JSON, the tab and the server see plain data, URLs/headers/cookies/non-JSON responses are not
  encrypted, and plain requests are still served (not an access control). Algorithm and wire format unchanged.
- MapLibre GL 5.24 -> 6.16 (GHSA-jrc7-96c5-q579, XSS sanitizer bypass); the import follows the named exports of 6.x and the
  map worker file is bundled and set with `setWorkerUrl` (6.x loads it separately); the browser smoke test (software
  WebGL) fails when the home page map does not draw or logs a console error.
- Public map: the live pulses only cover cells already shown, so a cell under the minimum never appears through its animation.
- Behind the proxy the client IP is the LAST `X-Forwarded-For` address (the one the proxy added), so the login limits per IP
  cannot be dodged with a forged header; `?next=` of the sign-in page also refuses `/\…`.

### Maintenance
- Code is English throughout: test data, assert messages, test names, comments that quoted Indonesian, the CRS skip notes
  and one variable name were translated; `tests/test_language.py` now fails on Indonesian words outside the UI copy. The
  Security API sends `Unknown` for an IP without a known owner (the UI shows its own word); the Configuration page writes
  an English marker line to `.env` and still recognises the old one.
- Plan for configurable log formats per service (`docs/11-log-formats.md`), not built yet.
- The public repository `apisdsn/MoniShield` is where work happens; `apisdsn/MoniShield-internal` keeps the earlier history
  privately. `CLAUDE.md` and `docs/09-status.md` describe the layout, the owner's commit identity and the current deploy.
- Unused code removed: the `SplitBar` component, 31 dictionary entries no screen uses, dead Python helpers
  (`detect.capec_name`, `rules.geo_scan`, `rules.DBIP_URL`, `rules.NGX_ERR_TS`, `alerts.DEFAULT`, two in `tools/kesetaraan.py`),
  unused imports and re-exports (callers now import from the domain module), and the 12 old browser scripts `tools/uji_*.cjs`
  plus `tools/server_uji_impor.py` that still used the removed `/#/` addresses (replaced by the smoke test). `pyflakes` is clean.
- CI opens every page in a real browser (both sources, both languages) before a deploy: `tools/smoke_server.py` +
  `tools/smoke_browser.cjs`, job *Browser smoke test*.
- GitHub Actions use `actions/checkout`, `setup-python` and `setup-node` v6 (Node 24; Node 20 actions are deprecated).
- `dev` carries the portfolio site on Caddy that was merged straight into `prd` (PR #10).

### Performance
- Home page: the map library loads only when the map section comes near the screen, and the map refreshes every 5 s only
  while it can be seen; before that the page asks for the map once.
- Ingest is about 18× faster on a 59 MB folder (207 s → 11.6 s) and finishes a 237 MB folder in 27 s (it did not finish in 29
  minutes). The profile showed that parsing was 1% of the time: the derive steps spent it adding rows one at a time with
  `executemany` (2-4 ms per row) and in a quadratic account analysis. Rows are now inserted in one statement (`db.insert_rows`,
  about 0.01 ms per row) and `rules.accounts` parses each time once and finds its windows by bisection. The aggregates are
  identical (47 tables, 92,000 rows compared old against new). New IP owner/location rows use the same fast insert.
- The ingest result, the status API (`last.timings`) and `monishield ingest` report the seconds per derive step, so a slow
  ingest shows where the time went.

### Fixed
- Collector metrics: the counter memory is bounded (the oldest series go when many unique device names arrive) and at most 64 network devices per server and 64 interfaces per container are rated per request (`too many devices`).
- Collector configuration: the current component names (`otlp_http`, `host_metrics`, `resource_detection`, `metrics_transform`, `file_log`, `windows_event_log`), so `otelcol-contrib` 0.163.2 logs no deprecation warning; `install.sh --upgrade` moves an older collector to them.
- Collector: no flood on the first run of a Docker collector: the file receiver skips log files not written for 24 hours, and MoniShield rejects records older than `S4_COLLECTOR_MAX_AGE_HOURS` (default 24, 0 = no limit) as "too old" (not retried, counted on the Collectors page).
- The "only N log lines" banner on the Overview and the other pages no longer shows for the folder of the Kafka or collector source that is still filling up during the day; complete folders and S3 folders keep it.
- Collector: one journald service per program: names are lower case (`CRON` and `cron` were two services), scopes such as `session-55608.scope` and `user@1000.service` use the `SYSLOG_IDENTIFIER` (else `systemd-session` / `systemd`), and `.service` and the `@instance` of template units are dropped. Data already stored keeps its old names.
- Home page map: when the newest folder has no located requests yet (empty, still arriving), the map uses the newest
  of the last 7 folders that has them instead of staying empty; with no traffic at all it shows sample dots marked
  "Sample data".
- Email: a message the mail server received but did not confirm (connection closed after the message) is shown as
  "not confirmed" instead of "failed" and is no longer sent again an hour later (that made duplicate daily reports); the
  wait for the server is 60 s instead of 15 s and a timeout is named as such; email-change and reset codes are not
  cancelled in that case.
- The open folder list (and every select list) is readable in both themes: Chrome/Edge on Windows drew it white under
  light text in the dark theme; option colours now come from the theme, and the browser smoke test checks their contrast.
- Deploy: the script makes the deploy user the owner of `.env` (group 10001, mode 660), so a `.env` replaced as root no
  longer stops the deploy with `open .env: permission denied`.
- The volume band (total log lines, HTTP requests of the whole folder) is no longer shown on a service or IP page, where it
  read as contradicting that page's own numbers; its labels now name the scope (all services, nginx-ingress).
- The daily report went out only right after an S3 ingest and only when *Daily summary* was ticked, so it often never
  arrived. It now goes out every day from the report hour (default 08:00 WIB) for the newest complete folder (Kafka when there
  is no S3 data), once per folder; a report that failed on every channel is tried again an hour later.
- The sign-in page has its own address, `/login?next=<page>`, instead of showing under `/overview`; after signing in the
  app returns to the page that was asked for. Swagger sends signed-out visitors to `/login?next=/api/docs`.
- Changes are compared with the day the previous folder's logs cover ("vs 7 Oct", was "vs 8 Oct" on the 8 Oct page); a 5xx
  rate below 5 % is no longer red; the Overview summary heading is no longer capitalised word by word ("Summary of").
- The date picker no longer shows a second rounded focus ring inside its pill, and the sidebar's service search (and the
  links in the folding sidebar groups) no longer have their focus ring cut off on the left.

### Changed
- Email layout: every email links the logo from the dashboard (notifications attached it, and the mail relay turned the
  attachment into a broken box; the codes already linked it), with a mark drawn in HTML when the dashboard has no https
  address; the daily report status is a coloured banner, numbers are a label/value table with the change as a small tag, and "Needs a look"
  items are numbered badges.
- Home page navbar: the apisdsn.com link, the divider and the arrow after "Source code" are gone.
- Home page dashboard preview: the sidebar shows the same icons as the real sidebar instead of empty squares, and its
  Configuration group; the chart grows to the sidebar height.
- Every analysis page opens with a volume band (owner choice "Volume B"): the day's total log lines and HTTP requests in large
  numbers, each with the last 7 days as small bars, plus files, services and the 4xx/5xx rates. It replaces Overview's compact
  number row; `/api/meta` now gives the HTTP requests per folder.
- The *Daily summary* notification is now a daily report (owner template 2026-10-28): status line (🟢 / 🟡 / 🔴), the main
  numbers against the 7-day average, what needs a look, the ingest result (files, lines, seconds, completeness, Kafka side) and
  the system (backup, S3 sync, Kafka); a short version when all is clear. Emoji and bold section titles on Telegram (now sent as
  HTML) and Discord; the email letter drops the emoji and shows each part as a heading with a list. Indonesian and English.
- Colour palette C "Grafit netral" (owner choice from five mockups): neutral graphite backgrounds with cards a few steps
  lighter, teal brand used sparingly, and red/amber/green kept for status only: chart series use teal, blue, violet, pink,
  grey and other non-status hues, in both the dark and the light theme. All pairs pass `tools/check_contrast.mjs`.
- New look (mockup approved 2026-10-27): the header is one row (source, date, search, Sync, avatar menu that now holds
  language, theme and reload); the date is shown once, in the picker, with the log period in its tooltip. Overview opens
  with a status card (*Critical* / *Needs a look* / *All clear* with up to three reasons and links), four large numbers, the
  other numbers in one row and a *Services to check* card. A zero is never red or yellow, the "not compared" note appears
  once per page, and the sidebar's service list has a search box. On phones the header has a
  second row for source and date (they no longer overlap) and KPIs are a one-column list.
- S3 and Kafka are two data sources, each with its own database and its own folders (`<inbox>/kafka/<date>/`,
  `<data>/kafka/monishield.duckdb`): a day is never a mix of both. The header has a source switch (`S3 | Kafka`, also
  `?source=kafka` in the address and in the API); the date list, every page, Trends, search, downloads and the admin folder
  tools follow the source being shown. The S3 import no longer touches Kafka's files and the Kafka consumer no longer yields
  to S3. `monishield ingest --source kafka` ingests the Kafka source.
- Notifications come from both sources: the title names the source (`(S3)` / `(Kafka)`), the link opens that source, and a
  Kafka notification never silences the S3 one for the same day. Summaries, the "folder not arrived" check and the S3 sync
  warning stay S3-only.
- On the first start of this version the old shared layout is moved: Kafka-only folders and the Kafka files that sat beside an
  S3 copy go to the Kafka inbox, `<inbox>/.kafka-superseded/<date>/` joins the Kafka folder of that date, and the S3 database
  forgets the days that were Kafka's alone. Nothing is deleted; for days the S3 copy had already replaced, the Kafka source
  only has the services that S3 does not carry.
- The folder picker, page title and folder list mark the data source being shown: `(S3)` or `(Kafka)`.
- One date per folder everywhere: the folder picker, page title, Trends, IP profile, Command Center, sync and upload
  messages, retention plan and notifications show the day the logs cover (folder `21 Oct` = logs of `20 Oct`), for S3 and
  Kafka folders alike. The old second "· log …" date, taken from the earliest line in the data, is gone. Folder names are
  unchanged in addresses, API and on disk.

### Added
- Home page link preview (WhatsApp, LinkedIn, Telegram, X): the server writes the title, description and a 1200 × 630
  image (`og-id.png`, `og-en.png`, built by `tools/og_image.cjs`) into the page, in Indonesian or English; the language
  follows `?lang=` when given, else the language the client asks for, else Indonesian.
- Home page dashboard preview with tabs: Overview, Security and Command Center, all with sample data (documentation IP
  ranges, example.com).
- The web UI follows the browser's language on a first visit (no saved choice); `?lang=en|id` in the address wins.
- `robots.txt`: search engines may index the public home page, not the sign-in page, the dashboard pages or the API;
  checked by the browser smoke test.
- Public home page at `/`: what MoniShield is, a dashboard preview with sample data, the traffic map, the architecture,
  privacy points and *Sign in*; bilingual, dark/light, phone menu. The app itself stays at `/overview`, sign-in at `/login`.
- Public traffic map (`GET /api/public/map`, no sign-in): request origins in ~55 km cells, cells under 3 requests left out,
  no IP addresses; live (last minute of the Kafka feed) or the newest folder. Shared snapshot every 3 s. On/off under
  Configuration → Home page (`S4_PUBLIC_MAP`, on by default). The sign-in page links back to the home page.
- Configuration → Notifications: *Daily report hour (WIB)* (`S4_ALERT_SUMMARY_HOUR`), and *Send a daily report* to send the
  report of any folder now (again if it already went out) or every report of the latest 7 folders not sent yet
  (`POST /api/admin/alerts/report`). *Daily summary* is on by default for new installations.
- Daily backup at 02:00 WIB (`S4_BACKUP_HOUR`): both DuckDB databases (S3 and Kafka sources) and every account table in
  `<data>/backup/<date>/`, with a SHA-256 manifest, private files, the newest 7 kept (`S4_BACKUP_KEEP`) and an optional copy to
  object storage (`S4_BACKUP_S3`). Ingest & import has a *Backup* card (next run, last result, stored backups, *Back up now*);
  a failed backup is notified (new event *Backup failed*). `monishield backup` and `monishield restore <folder>` (server stopped)
  on the command line.
- Sidebar group *Configuration* (admins): Object storage, Kafka broker, GeoIP (MaxMind), Mail server, Notifications,
  Block list, Data retention and Server keys open as pop-ups; the Configuration page and its user-menu item are gone.
- Sidebar groups (Analysis, Services, Configuration) fold open and closed with an animation, remembered per browser.
- Object storage providers: Amazon S3, Cloudflare R2, MinIO, Wasabi, Google Cloud Storage (HMAC), DigitalOcean Spaces,
  other S3-compatible services and Azure Blob Storage (`S4_STORAGE_PROVIDER`, `S4_STORAGE_ENDPOINT`,
  `AZURE_STORAGE_ACCOUNT`, `AZURE_STORAGE_KEY`; `azure` extra in the Docker image).
- Automatic deployment: a push to `prd` that passes CI is deployed to the server over SSH
  (`deploy/remote-deploy.sh`, `docs/07-deploy-vps.md` §13); the first run can migrate the old checkout.
- Kafka folders are labelled "(Kafka)" in the folder picker, page title and folder management.
- `docs/09-status.md` (state, owner requests, next steps), `docs/README.md` (document index) and `CLAUDE.md`
  (working rules for Claude Code) for continuing the work on another machine.
- `docs/10-user-guide.md`: the detailed usage, command line, Kafka and S3 sections formerly in the README.
- Encrypted request and response bodies between the web UI and the API (ECDH P-256 + AES-256-GCM per page load,
  `S4_API_ENCRYPTION`); Swagger, the ingest job and curl keep plain JSON.
- Data retention: `S4_RETENTION_DAYS` (database) and `S4_RETENTION_INBOX_DAYS` (inbox files), cleaned daily and from
  Configuration → Data retention.
- Forgot password by email: a unique temporary password (letters, digits, special characters) valid 30 minutes,
  the old password keeps working until it is used; users get an email address (Manage users).
- One MoniShield email letter with the logo for every email (password reset, OTP code, notifications, test email),
  and a Mail server (SMTP) section on the Configuration page with a test email.
- Users change their own email (user menu → Account email) with their password and a code sent to the old and to the
  new address; the old address gets a notice.
- The sign-in page always shows a *Forgot password?* button; without a mail server it explains that an admin resets
  the password.
- *Change password* and *Account email* open as pop-ups over the current page instead of separate pages.
- Verification codes are entered in six digit boxes (`lib/OtpInput.svelte`; paste and the phone's code suggestion work),
  centred, each with the address it was sent to.
- Notification thresholds per number (`S4_ALERT_SPIKE`) and per service (`S4_ALERT_SERVICE_SPIKE`), editable under
  Configuration → Notifications; the Command Center uses the same per-service thresholds.

### Changed
- Web addresses are plain English paths without `#`: `/command-center`, `/trends`, `/security`, `/root-causes`,
  `/availability`, `/pods`, `/business`, `/tracing`, `/services/<name>`, `/ips/<ip>`, `/admin/users`, `?module=`,
  `?search=`; the server answers them with the web app; notifications link to these paths. Addresses with `#` are no
  longer supported (they open the Overview).
- REST-style English API paths: `/api/admin/imports…`, `/api/admin/uploads…`, `GET /api/admin/ingest`,
  `DELETE /api/admin/folders/{folder}`, `/command-center`, `/root-causes`, `/api/me/email/change…`,
  `/api/admin/users/{id}/email/change`. The old paths are removed (docs/03-trd.md §5).
- `python -m monishield sync`: checks the automatic sync folder now through the running server (for scripts; the server
  already checks by itself, so no cron job is needed).
- Manage users no longer sets a new email directly: the admin confirms with their own password, a code goes to the new
  address (valid 24 hours) and a notice to the current one, and the address counts once the user enters the code
  (banner + Account email). An admin's own email changes only under Account email; removing an email stays direct.
- With Kafka streaming on, the automatic S3 sync now fetches and ingests the S3 folder of a date Kafka has filled (it
  was skipped as "already known"): the S3 files replace Kafka's files of the same services, so lines are not counted
  twice; the folder Kafka is still writing is left alone.
- `S4_IMPORT_REGION` has no default any more and is free text (any region name without spaces); set it for AWS buckets
  outside `us-east-1`.
- Every placeholder in the UI uses `example.com` / `example` values.
- Failures of an outside service (mail server, S3, Kafka, MaxMind) are answered with HTTP 424 instead of 502/504:
  Cloudflare replaced those answers with its own error page, so the screen showed only "502".
- The email logo is loaded from `S4_DASHBOARD_URL/mail-logo.png` when the dashboard has a public https address, instead
  of an attached image that relays such as SumoPod break (empty box plus "One attachment").
- Choosing SMTP security moves the standard port along (465 / 587), and a port/security mismatch is named in the error.
- Saving a section of the Configuration page only checks that section: an invalid value elsewhere (for example an AWS
  key from the process environment) no longer blocks saving the mail server, retention or other sections.
- The page title in the header no longer breaks into one word per line on medium screens (around 1280 px, English):
  the header tools move to a second line instead.
- The repo stands alone: the contents of the `v2/` folder of the `apisdsn/dashboard-logging` repo were moved to `apisdsn/MoniShield` together with
  their commit history. The default log folder is now `logs/` in the project folder (formerly the parent folder of `v2/`).
- Branches: `dev` (development) → `stg` (testing/staging) → `prd` (production); rules in `CONTRIBUTING.md`.
- Code comments, documentation, commit messages, server error messages, API responses and CLI output are now in English;
  API status values are English (old values in existing databases are migrated on start). The web UI remains bilingual.
- Document file names are English: `00-reference.json`, `00-inventory.md`, `04-plan.md`, `04a-measurements.md`,
  `04b-page-checklist.md`, `04c-crs-detection.md`; the plan gained stages 26–31 and the TRD shows the current folder layout.
- `README.md` rewritten in the layout of Best-README-Template.
- Deploy settings `DEPLOY_DIR`, `DEPLOY_PROFILES`, `DEPLOY_MIGRATE_FROM` may be GitHub environment variables or secrets.

## [2.0.0] — 2026-10-07

Replacement for the old static HTML dashboard (`build_dashboard.py` → `dashboard.html`): FastAPI + DuckDB on the server, Svelte in the
browser, role-based accounts (admin/user), two languages (ID/EN), light/dark theme, usable on phones. Its key numbers are tested
to match the old system. Design: `docs/` (PRD, DRD, TRD, plan `04-plan.md`).

### Additions at the owner's request

Summarized from the plan notes (`docs/04-plan.md`, stages 12a–25 and deviation lines 25 (a)–(s)).

**Accounts, security, and database**
- Login sessions use **JWT**; accounts, sessions, audit, and import history are in **PostgreSQL via an ORM (SQLAlchemy)**
  (SQLite only for tests/local use).
- Attack detection based on the **OWASP Core Rule Set (CRS)** + **CAPEC** categories, with an adjustable paranoia level;
  the old rules remain available for comparison.
- **Swagger / OpenAPI** at `/api/docs` is protected by the same login as the dashboard.

**UI**
- The visual style follows the owner's reference images (color tokens for both themes, icons, cards, chips, tables).
- Application name **MoniShield**; the same shield logo on the login page, navigation, Swagger, and tab icon; every mention of
  "the old name" in the UI and configuration removed (package name `legacy` → `monishield`, database `monishield.duckdb`).
- Login page with a large shield as the background; the "show password" button removed.
- **The left navigation can be collapsed** into an icon rail.
- A new, clearer **date picker** (calendar).
- All text from the server is translated as well in **English** mode.
- **Command Center** (full-width map + summary): changes vs the previous folder, hourly charts, new attention
  items, comparison with the **average of the previous 7 folders** (can be switched to "previous folder").
- **IP profile** + IP list download (CSV), CRS rule descriptions, **global search** (Ctrl+K), data completeness and an
  **hour × date heatmap** in Trends, **daily PDF summary** (1 A4 page).
- **Flow animation on the map**: particles move from the source location to the destination IP (server), with a ripple on arrival, and
  gradient lines show the direction; pause button; respects the "reduce motion" setting.

**Incoming data**
- **Sync data** button in the page header: detects new log folders, checks S3 first, then ingests.
- **Import from S3** with a bucket allowlist; `.log.gz` is extracted automatically.
- **Automatic S3 sync**: just enter the parent folder (e.g. `s3://example-log-bucket/k8s-logs`), and new date folders are downloaded
  and ingested periodically on their own.
- **Upload log folders from the browser**.
- **Manage log folders**: delete folders from the dashboard and restore them again.
- A specific warning when a file from S3 contains an error message from the export tool instead of logs.
- **Logs from Kafka** (Rancher cluster logging → Kafka): messages are rewritten into the same folders as the S3 logs and then
  ingested periodically (results tested identical to S3); status card + **"Check messages in topic"**; **realtime map** with
  a LIVE badge (only location coordinates are sent to the browser, not IP addresses).

**Notifications and settings**
- **Telegram / Discord / email notifications** (spikes, critical attacks, failed ingest, S3 sync problems, log folder
  not arrived yet, daily summary); messages without IP addresses.
- **Ready-to-use block list** (nginx `deny`, ingress-nginx, text) with exclusion of your own network.
- **Configuration** page (admin): AWS S3, automatic S3 folders, Kafka, MaxMind, notifications, block list, and the status of
  keys that are `.env`-only — with a **Test connection** button.
- **All configuration in `.env`**: the Configuration page writes directly to the `.env` file (takes effect immediately without a
  restart); all download source URLs, the Telegram API, and limits that used to be hard-coded are now `.env` variables.

**Deploy**
- **Docker Compose**: app + PostgreSQL, optional profiles pgAdmin (accounts/audit) and **DbGate** (DuckDB log data via a
  read-only copy), `kafka` (Apache Kafka broker for Rancher logs), `https` (Caddy + **automatic Let's Encrypt certificates**),
  `proxy` (your own certificate).
- Guide for **deploying to a new VPS until it can be opened via a domain**: `docs/07-deploy-vps.md`.
- Documents on architecture, mechanisms, usage, and data flow (separate artifact).

### Known issues / not yet done
- Kafka not yet tested against a real Rancher cluster; Let's Encrypt certificates only tested with Caddy's local certificates.
- Credentials entered via the UI are stored in `.env` without additional encryption (protect the file permissions and the server).
