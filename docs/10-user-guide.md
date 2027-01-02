# 10 — User guide

How to use MoniShield once it runs: loading logs, the admin screens, the command line, Kafka and S3. Installation is
in the [README](../README.md); server deployment in [`07-deploy-vps.md`](07-deploy-vps.md).

- [Day-to-day use](#day-to-day-use)
- [Command line](#command-line)
- [Logs from Kafka (Rancher, real time)](#logs-from-kafka-rancher-real-time)
- [Import from S3](#import-from-s3)
- [Encrypted API traffic](#encrypted-api-traffic)
- [Developing the UI](#developing-the-ui)
- [Tests](#tests)

## Day-to-day use

### Menu and header

The menu on the left has four groups: **Monitor** (Overview, Command Center, Incidents), **Investigate** (Security, Root Causes,
Request Tracing, Raw Logs), **Performance** (Trends, Availability, Business) and **Infrastructure** (Servers, Pods or Containers,
Endpoints). At its bottom are **Services** (every service of the chosen day with its lines, errors, warnings and requests; a row
opens the service) and, for admins, **Configuration**. The button next to the logo folds the menu into a narrow icon rail
(remembered in this browser). A number marks new incidents and attack source IPs. On a phone the menu opens from the button at
the top left.

The header shows where you are (for example *Investigate / Security*), then the data source (when there is more than one), the
log day, **Search** (`Ctrl+K`, `⌘K` on a Mac), **Sync** (admins) and your avatar. The avatar opens the user menu: **Language**
(EN or ID), **Theme** (light or dark), Reload, Account Email, Change Password, API Documentation and Sign Out, with the time zone
of all times and the state of the last ingest below. Language and theme are kept per browser; the sign-in page and the home page
have their own two buttons for them. On very wide screens (above 2200 px) the app is drawn larger automatically.

### Search

**Search** in the header, or `Ctrl+K` (`⌘K` on a Mac), opens one field for the whole app (`/` still jumps to the filter of
the page). Before you type it offers a few pages and services of the chosen day. As you type it lists:

- **Pages**, **Services** (with their errors of the day) and, for admins, **Settings**; a name in either language works,
  and so does a group name (`infrastructure` lists its pages).
- From two characters, what the logs of the chosen day hold: **Source IPs** (also the beginning of an address),
  **Accounts**, **Request IDs** (from 6 characters) and **URL / Endpoint**. A row opens its page with the filter filled in.

`↑` `↓` choose, `Enter` opens, `Esc` closes.

### New log folders

Copy the folder (`YYYY-MM-DD/…`) into the log folder, then an admin just presses the **Sync data** button
(folder icon in the page header). The number badge on that button shows how many new folders have not been loaded yet; after
the sync the dashboard switches to the newest folder. Only new or changed files are processed.

### Which date a folder shows

Every folder holds exactly one day of logs, from 00:00 to 24:00 WIB, for S3 exports and for Kafka alike. The folder is
named after the day *after* (the export day), so the folder `2026-10-21` holds the logs of 20 Oct. The dashboard shows
only the day the logs cover (`20 Oct 2026`; hover the date button for the log period and update time): in the date picker,
the page title, Trends, the IP profile, Command Center, sync and upload messages and notifications. Today's live Kafka
day is therefore listed as today. Folder names stay as they are in web addresses (`?folder=2026-10-21`), the API, on
disk and in the `monishield sync` output. The exact time range of the data is under the page title.

### Choosing a date

The pill in the page header shows the chosen log day, with an arrow on each side for the previous and next day that has
logs (shortcuts `[` and `]`). The date button opens a calendar:

- Days with logs can be chosen; days without logs are greyed out. An amber dot marks an incomplete day (a fifth of its
  log files or more are corrupt, or corrupt files leave fewer than 1,000 lines), a hollow ring an empty one (log files without lines).
- Below the days: the date, its state (Latest, Complete, Incomplete or Empty), the number of log lines and requests of the
  day under the pointer or the keyboard focus, else of the chosen day.
- The month name opens the months of a year, each with its number of days with logs.
- **Latest Logs** goes back to the newest day. `Esc` or a click outside closes the calendar.
- Keyboard: arrows move by a day or a week, `PageUp`/`PageDown` by a month, `Home`/`End` to the start or end of the week,
  `Enter` chooses.

The date field of the upload card opens the same calendar, where any date up to today can be chosen.

### Data sources: S3, Kafka and collector

S3, Kafka and collector are separate sources. Each has its own database and its own folders (`<inbox>/<date>/` for S3 imports and
uploads, `<inbox>/kafka/<date>/` for Kafka), so a day is never a mix of both. The page header has a switch **S3 | Kafka | Collector**
(Kafka appears once it is set up or already holds days, Collector once a collector is registered or its database holds days): the date list, every page, Trends, search, downloads and the admin
folder tools show the source you chose, and the address carries it (`?source=kafka`). Both sources can hold the same day, each
complete on its own: S3's with the services of the export, Kafka's with everything the cluster logging sent, so the Kafka
view also has the services the S3 export lacks. The S3 sync and import never touch Kafka's files, and Kafka does not stop
writing when S3 has the day.

Notifications (Telegram, Discord, email) come from every source: the title names it (`(S3)`, `(Kafka)` or `(Collector)`) and the link opens
that source. Spike and critical alerts fire for the day in progress on Kafka and collector, so you learn early; the daily summary, the "folder
has not arrived" check and the S3 sync warning are S3 only. Retention days apply to every source.

The **Collector** source holds the logs that collectors send from servers and clusters (`<inbox>/collector/<date>/`, its own
database). What a collector sends is ingested every `S4_COLLECTOR_INGEST_SECONDS` (5 minutes by default), and after a restart
the inbox is ingested at once. Notifications, retention and backups treat it like Kafka.

`monishield ingest --source kafka` (or `collector`) ingests that source from the command line.

### Automatic S3 sync

**Ingest & import** → *Automatic sync from S3* → enter the parent folder, e.g.
`s3://nama-bucket/k8s-logs` → **Save & enable**. The first check runs a few seconds later, then at every
chosen interval (default 1 hour); new date folders are downloaded and ingested. The **Sync data** button in the page
header also checks S3 first, then the local log folder. (Alternative without the UI: `S4_S3_WATCH` in `.env`.)
With Kafka streaming on as well, a date folder Kafka has filled is still synced from S3 once Kafka has moved on to the
next folder: the S3 files replace Kafka's files of the same services (no double counting), services only Kafka has are
kept.

### Configuration

Menu → **Configuration** (admins) lists every setting in five groups: **Data Sources** (Collectors, Object Storage, Kafka
Broker, Ingest & Import), **Analysis** (Log Formats, Analysis Settings, GeoIP), **Alerts** (Notifications, Mail Server), **Access**
(Manage Users, Block List) and **System** (Data Retention, Home Page, Server Keys). Collectors, Ingest & Import, Log Formats,
Analysis Settings and Manage Users are pages; the other items open as a pop-up over the list, each with **Save** and, where it
applies, **Test connection**. The addresses `/admin/configuration` and
`/admin/notifications` (and the old `#/…` ones) open the matching pop-up over Configuration. **Save writes directly to the `.env` file** (existing lines are replaced,
comments are kept) and takes effect immediately without a restart; **Remove from .env** disables the line (default value).
All URLs/addresses of external services and limits that used to be hard-coded are also in `.env` (section 10 of `.env.example`:
`S4_URL_*`, `S4_TELEGRAM_API`, `S4_*_MAX_AGE_DAYS`, …). The server must be allowed to write `.env`. Credentials are never shown again
(the Access Key ID is only shown masked, `AKIA…1234`). Settings that remain `.env`-only (the basis of server security: `S4_JWT_SECRET`,
`S4_JOB_TOKEN`, the account database, `S4_ADMIN_PASSWORD`, `S4_IMPORT_BUCKETS`) only have their status shown.

### Site profile

The code names no real site: the values of the system you monitor live in `.env` (section 9 of `.env.example`).
Log folders are `<date>/<namespace>/<service>/…`; each service folder is read by the parser of its **role**:

| Role | Log format | Default folder name |
|---|---|---|
| `frontend` | nginx-style access log of the web frontend | `web-frontend` |
| `events` | JSON events `[<TAG>-<LEVEL>] {...}` with a `requestId` (request tracing, Business page) | `event-api` |
| `auth` | Spring Boot log with the login lines | `auth-service` |
| `report` | Spring Boot log with JasperReports PDF lines | `report-service` |
| `reference` | Spring Boot log | `reference-service` |

`nginx-ingress-controller` and `coredns` keep their Kubernetes names; any other folder is read as a Spring Boot log.
Set your own names with `S4_SERVICE_NAMES` (JSON, e.g. `{"events": "orders-api"}`), the tag with `S4_EVENT_TAG`, the
endpoints counted on the Business page with `S4_BUSINESS_ENDPOINTS`, and `S4_SERVER_IP`, `S4_HOSTS`, `S4_UPSTREAM_PREFIX`,
`S4_DNS_UPSTREAM`, `S4_BLOCKLIST_EXCLUDE_ORG` (your own network: never blocked, tagged "Own network"). The "Source code" link of
the home page is `S4_SOURCE_URL` (empty = no link). A changed service name applies to folders ingested from then on; run
`monishield ingest --force` to re-read older folders with the new names. Extra sites on the same Caddy (profile `https`) go in
`deploy/sites/*.caddy` on the server (not in git).

### Time zone

Times on every page, the hours of the charts, folder dates (a folder D holds (D-1 00:00, D 00:00] local time) and the
hours of the daily jobs (backup, daily report, folder check) use the site's local time: `S4_TIMEZONE_OFFSET` (default
`+07:00`) with the label `S4_TIMEZONE_LABEL` (default `WIB`) next to the times. It is a fixed offset, without daylight
saving time. After a change, the next ingest derives every folder again from the stored lines (no re-parse).

### Object storage providers

Configuration → **Object Storage** → *Provider*: Amazon S3, Cloudflare R2, MinIO, Wasabi, Google Cloud Storage (HMAC
keys), DigitalOcean Spaces, any other S3-compatible service, or Azure Blob Storage.

| Provider | Endpoint | Region (free text) | Keys |
|---|---|---|---|
| Amazon S3 | — | e.g. `ap-southeast-3` | access key ID + secret (+ session token) |
| Cloudflare R2 | `https://<account-id>.r2.cloudflarestorage.com` (required) | `auto` | R2 API token key pair |
| MinIO, other S3-compatible | your server, e.g. `https://minio.example.com:9000` (required) | as configured, e.g. `us-east-1` | access key pair |
| Wasabi, DigitalOcean Spaces | built from the region, or entered | e.g. `ap-southeast-1`, `sgp1` (required without endpoint) | access key pair |
| Google Cloud Storage | `https://storage.googleapis.com` | `auto` | HMAC key pair |
| Azure Blob Storage | `https://<account>.blob.core.windows.net` | — | storage account name + key |

The region is never filled in for you: type what the provider uses (the field shows an example). Empty = the storage
library's default; for AWS buckets outside `us-east-1` fill it in to avoid a redirect on every request. Links keep the
form `s3://<bucket>/<prefix>/<YYYY-MM-DD>/` for every provider (`az://<container>/…` is accepted too); the allow list
`S4_IMPORT_BUCKETS` applies to buckets and containers alike. `.env`: `S4_STORAGE_PROVIDER`, `S4_STORAGE_ENDPOINT`,
`S4_IMPORT_REGION`, `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` (every S3-compatible provider),
`AZURE_STORAGE_ACCOUNT` / `AZURE_STORAGE_KEY`. Azure needs the `azure` extra (`pip install -e ".[azure]"`; the Docker
image has it).

### Incidents

Menu → **Incidents**: everything that was alerted about, with or without a notification channel. Choose one to read what happened, then
**Acknowledge** it, write a note and **Resolve** it; most resolve by themselves when the value is normal again. Details: [`15-incidents.md`](15-incidents.md).

### Notifications

**Configuration** → *Notifications* → tick Telegram / Discord / Email, fill in the credentials (bot token + chat ID,
webhook URL, or SMTP server), **Save**, then **Send test**. Sent on: spikes (≥ 2× the average of 7 comparable folders),
critical attacks, failed ingest, S3 sync problems, today's log folder not arrived yet (the hour can be set), a failed backup,
three server events and two endpoint events (below), and — if ticked — the **daily summary** of every new S3 folder. Messages contain only numbers and links, **no IP addresses**;
credentials are never shown again after saving. The message language (Bahasa Indonesia or English) is chosen in the same
section and applies to every channel.

**Server events** (checked every 5 minutes, after each metrics roll-up): *Disk Almost Full* (a mount point at 90% or more; on by default),
*Collector Offline* (a collector that stopped sending, status Offline; Late does not count; on by default, with one more message when
it is Online again) and *Unusual Server Values* (a server or container far above its usual level for the hour, the same items as the
Servers banner; off by default because it needs 5 days of data). An item alerts once until it clears; a new item while others are open
sends a new message with the current counts, for example "Servers: 2 unusual values (memory 1, CPU 1)". The messages carry counts and a
link to the Servers or Collectors page only: never a host, container, collector or mount point name. A `.env` that lists
`S4_ALERT_EVENTS` explicitly keeps its list: tick the new events on the page.

**Endpoint events** ([`14-endpoints.md`](14-endpoints.md)): *Endpoint Down* and *Certificate Expiring*, both on by default, with counts and a
link only.

The daily summary is a short report in four parts: the status on the first line (🟢 all clear, 🟡 needs a look, 🔴 critical: a
5xx rate ≥ 5 % with at least 50 requests, or critical attacks), the main numbers against the 7-day average (▲ ▼ ≈), a numbered
list of what needs a look (spikes, errors of one service, critical attacks, corrupt files, a folder below 50 % of the usual lines,
a failed backup or S3 sync), the ingest result (files, lines, seconds, completeness, the Kafka side of the same day), and the
system (backup, S3 sync, Kafka). When nothing needs a look a four-line version is sent. Telegram and Discord get emoji and bold
section titles; the email letter has no emoji and shows the parts as headings with lists.

### Mail server and email letters

Configuration → *Mail server (SMTP)*: server, port, security (STARTTLS 587, SSL/TLS 465, or none for an internal relay),
account, password and sender address (`MoniShield <monishield@example.com>`). **Send test email** sends a letter to the
address you enter (default: your own account's email). The same server sends the notification emails and the
forgot-password emails. Every email uses one MoniShield letter: logo, title, text, an optional code box (temporary
password, OTP code), an optional list and button, in Indonesian or English; there is also a plain-text part.
`.env`: `S4_SMTP_HOST`, `S4_SMTP_PORT`, `S4_SMTP_SECURITY`, `S4_SMTP_USERNAME`, `SMTP_PASSWORD`, `S4_SMTP_FROM`.

- **Port and security go together**: 465 with SSL/TLS, 587 with STARTTLS. Choosing the security mode moves a standard
  port along; a mismatch is reported as such when sending.
- **Sender domain**: the domain of the sender address must be the one verified at the mail provider (SPF/DKIM records).
  With an unverified domain, providers such as SumoPod (kirim.email) send from their own address
  (`…@…sumosender.com`) and put your account email in *Reply-To*. If the provider verified `monishield.example.com`,
  the sender is `MoniShield <noreply@monishield.example.com>`, not `…@example.com`.
- **Logo**: with `S4_DASHBOARD_URL` set to the public `https://` address, the logo is loaded from
  `<address>/mail-logo.png` (public, no data). Without it the logo is attached to the email; some relays rewrite
  messages and break such attached images.

### Forgot password

The sign-in page always shows *Forgot password?*. Until the mail server is set up (or with `S4_PASSWORD_RESET=false`)
it explains that an admin resets the password and where the admin enables email resets. Otherwise the user enters a
username or email; the account's email receives a temporary password of 16 characters (upper and lower case letters,
digits, special characters), valid 30 minutes (`S4_PASSWORD_RESET_MINUTES`) and usable once. Signing in with it asks for
a new password straight away.

- The page gives the same answer whether or not the account exists or has an email.
- The old password keeps working until the temporary one is used, and any sign-in cancels a pending temporary password,
  so nobody can lock a user out by asking for resets. At most one per account per minute and 5 requests per address
  per 15 minutes.
- Users need an email address: admin → Manage users → add or edit a user. One address per account.
- The audit log records each request (`password.forgot`) and its use (`password.reset_used`), never the password.

### Account email

Every user can change their own email under user menu → *Account Email*; like *Change password*, it opens as a
pop-up over the current page. It needs the mail server.

1. Enter the new email and your current password, then *Send verification codes*.
2. A 6-digit code goes to the old email (skipped when the account has none yet) and another to the new email.
3. Enter both codes. The email changes and the old address gets a notice.

Codes are valid 10 minutes; after 5 wrong codes the request ends and you start again. Changing the email also cancels a
pending temporary password. A hijacked session alone cannot change the email: it needs the password and access to the
old mailbox.

**Admins and emails** (Manage users → Edit):

- An admin's **own** email is read-only there; it changes only under *Account email*, with codes.
- A **new** address for another user needs the admin's own password. MoniShield emails a code to the new address
  (valid 24 hours) and a notice to the current one. The address is shown as *Waiting for confirmation* and only becomes
  the account's email when the user signs in and enters the code (a banner and *Account email* ask for it); until then
  the current email keeps working. The admin can withdraw the request.
- **Removing** an email needs no code. A **new account** gets the email entered when it is created (the admin sets its
  first password anyway).

### Spike thresholds

Configuration → Notifications → *Spike thresholds*. A number is a spike when it is at least *factor × the average of
the 7 folders before it* AND rose by at least the *minimum increase*. Untick a row to stop reporting it.

- **Numbers** (5xx responses, errors of all services, upstream errors, attack requests, attack IPs, IPs with failed
  logins): one threshold each. `.env`: `S4_ALERT_SPIKE=n5xx=3:50,errors=off` (only the changed ones).
- **Errors per service**: each service is compared with its own average. *All other services* is the default
  (2× and +50); add a row for a busy service that needs a higher threshold, or untick it to mute it.
  `.env`: `S4_ALERT_SERVICE_SPIKE=default=2:50,report-service=3:200,coredns=off`. The Command Center's "service errors
  rose" item uses the same thresholds. A notification lists at most 5 services, largest increase first.

### Data retention

Configuration → *Data retention*, 0 = keep forever:

- **Remove from the database after N days** (`S4_RETENTION_DAYS`, at least 8 because each folder is compared with
  the 7 before it). Files in the main log folder are not touched; ingest, the Sync data badge and the S3 sync skip
  folders past the cut-off, so they do not come back. To bring them back, raise or clear the setting and press Sync data.
- **Delete inbox files after N days** (`S4_RETENTION_INBOX_DAYS`, at least 2): S3 imports, uploads and Kafka folders.
  For Kafka and uploaded folders the inbox is the only copy of the log files; their data stays in the dashboard until
  the database setting removes it.

The cleanup runs once a day (first run 5 minutes after the server starts). The card shows what the next run removes;
**Run now** asks for a confirmation, then removes it at once. Each run is in the audit log (`retention.run`).
DuckDB reuses the freed space for new data; the database file does not shrink.

### Backup and restore

Every day at 02:00 WIB (`S4_BACKUP_HOUR`) the server writes a backup folder `<data>/backup/<YYYY-MM-DD>/`
(`S4_BACKUP_DIR` to put it elsewhere) with:

| File | Contents |
|---|---|
| `s3.duckdb.gz`, `kafka.duckdb.gz`, `collector.duckdb.gz` | the databases of the three sources (rows and aggregates of every folder) |
| `metrics.duckdb.gz` | the server and container metrics (points and hourly values) |
| `accounts.json.gz` | every table of the account database: users, password hashes, sessions, audit log, settings |
| `manifest.json` | size and SHA-256 of each file, time, MoniShield version |

The newest `S4_BACKUP_KEEP` (7) backups are kept. The copy waits for a running ingest, so it never holds half a folder.
Files are readable by the server user only (they hold password hashes and IP addresses); keep copies elsewhere just as
private. With `S4_BACKUP_S3=s3://bucket/prefix/` each backup is also copied to object storage with the keys of the object
storage settings (they need write access to that prefix; Azure is not supported for this copy). Raw log files are not in
the backup: their rows are in the databases, and S3 folders can be fetched again.

**Ingest & import** → **Backup** shows the next run, the last result and the stored backups; **Back up now** makes
today's backup at once (it replaces an earlier one of the same day). A failed backup is shown there and
notified when the *Backup failed* event is on (Configuration → Notifications). From the command line:
`monishield backup` (through the running server, needs `S4_JOB_TOKEN`; a cron can call it too).

Restore, with the **server stopped** (DuckDB has one owner):

1. Stop the server (`docker compose stop app`).
2. For the accounts, start from an **empty** account database (a new PostgreSQL database, or remove `auth.db`):
   restore refuses to mix rows into existing ones. Use `--no-accounts` to restore only the dashboard data.
3. `monishield restore <data>/backup/2026-10-27` (Docker: `docker compose run --rm app python -m monishield restore
   /data/backup/2026-10-27`). It checks every file against the manifest, keeps the current database files as
   `*.before-restore`, puts both databases back and refills the account database. `--no-databases` restores the
   accounts only.
4. Start the server again.

### Comparison with earlier folders

The Command Center compares the numbers with the **average of the previous 7** complete folders (can be switched to
"Previous folder"); if there are not yet 3 complete folders, it automatically uses the previous folder.

### The Command Center map (2D and 3D) and the Path of a Request

* **2D | 3D** above the map switches between the flat map and a globe (remembered per browser; 3D by default on the Command Center, 2D on a
  service page). The globe turns slowly in the **World** view; **Stop Rotation** / **Start Rotation** controls it. It also stops while you drag
  or point at a label, when a country is chosen, in the Indonesia view, in a hidden tab, and it does not start when the system asks for reduced motion.
* The busiest countries carry a flag label and a tint by number of requests. The list beside the map (below it on a phone) has the eight busiest
  countries, **Other Countries** and, when there are such requests, **Internal or Unlocated**, with count and share.
* **Path of a Request**: each request is counted once, in the first layer that matches: **Attack Detection** (matched an OWASP CRS rule, or the
  old attack categories with `S4_ATTACK_RULES=legacy`), **Request Limits** (429), **Access Denied** (401, 403), **Not Found** (other 4xx),
  **Server Errors** (5xx), else **Answered**. MoniShield reads logs and does not block requests. One line of the drawing stands for about 1/36 of
  the requests; every layer with a finding shows at least one. The ❚❚/▶ button pauses the animation (remembered per browser); it is paused at first
  when the system asks for reduced motion.
* **Filter**: choose a layer or a country (in the path, the list, or a map label). The map, the list, the path, **Source IPs** and **Latest
  Findings** follow; the choice is in the page address (`?layer=&country=`), so it can be shared. **Clear Filter** removes it, and another date
  or source starts without it. With **Other Countries** chosen the two lists cover all countries.
* The flags are SVG files of [flag-icons](https://github.com/lipis/flag-icons) (MIT, licence in `/flags/LICENSE.txt`) and the country shapes are
  Natural Earth; both are served by MoniShield itself. An existing installation gets the shapes (`countries.geojson`) at the next ingest; until then
  the map has no tint. To change the download address use `S4_URL_COUNTRY_SHAPES`.

### Flow animation on the map

Particles move from the source location to the server point (destination IP), with a ripple on arrival; the
more requests, the more frequent the particles. The ❚❚/▶ button in the map corner pauses it (remembered per browser; paused by default when
the system asks for reduced motion). With Kafka, every new nginx-ingress request also sends one pulse to the page as a
`monishield:map-pulse` `{lat, lon, n}` event (see `web/src/lib/mapFlow.js`), shown with the **LIVE** badge. The same happens in the **Collector** source for the access lines of services whose log-formats rule is an HTTP access log (for example `caddy-json` for MoniShield's own Caddy), see `docs/12-collector.md`, "Live map".

### The Security tables

Each row has one height and each cell shows one value, the most important one (the most severe category or flag, the
most frequent status code, the first address). **+N** says how many more there are and opens the row's details, on the
matching tab; so do an endpoint and a User-Agent in *Attack Source IPs*. The dialog has the facts of the row, one tab per
list (CRS Rules, Statuses, Upstreams with the full URL, Source IPs, failed and successful addresses, flags, accounts
tried), a filter for long lists and **Copy All**. A dangerous endpoint that was answered with 2xx shows that code first
with a warning sign: check the response size in its details. An address opens its IP profile. The tables show 50 rows
first (5 on a phone); **Show Next** adds more, and the filter and sorting work on all rows.

### Block list

Security → **Block list…** → nginx format (`deny`), ingress-nginx (`denylist-source-range`), or
text; range 1/7/30 folders; minimum severity → **Download** / **Copy**. Private IPs, your own network
(`S4_BLOCKLIST_EXCLUDE_ORG`, empty by default), and `S4_BLOCKLIST_EXCLUDE` are never included. Review it before applying.

### API documentation (Swagger)

User menu → **API documentation**, or open `/api/v1/docs`. Sign in with the same account
as on the login page (not signed in → redirected to login and back); "Try it out" uses that session and is still subject to
the role. Raw schema: `/api/v1/openapi.json`. Every endpoint is under `/api/v1`; only `/api/health` and the collector install scripts have no version
(`docs/08-architecture.md`, "API versions"). The old unversioned browser addresses still answer for one release, with a `Deprecation: true` header.

### Upload from your computer

**Ingest & import** → **Upload log folder** → **Choose folder…** (a `YYYY-MM-DD` folder, its parent,
or the contents of one date + fill in its date) → **Upload**. Only `.log`/`.log.gz` are sent (same size limits as
S3 import); the files go to the inbox and are then ingested. Behind nginx, raise `client_max_body_size` (nginx default 1 MB).

### Setting how a service is read (Log Formats)

A service whose lines look wrong (no errors, levels or map) is read with the wrong format. Open **Configuration** → **Log Formats**
(admin). On the **Services** tab find the service (search, or **Only Services That Read Badly**), look at **Lines Read** (red below 95 %) and
the line "Suggested: …" under its **Format**, press **Test Lines** to see the last 5 lines read with that format, choose the format in
the select and press **Save Rules**. The rules are in use at once; **Read Today Again** reads today's folder again with them (lines that
came in earlier keep their old reading until then). A change applies to that service on that host only. The **Rules (Advanced)** tab
shows the rules in order: the first one whose name fits wins, the last one (`*`) catches every other service. The page writes
`log-formats.toml` in the state folder and rewrites it when you save, so comments written by hand in it are not kept.

### Analysis Settings

The analysis pages need to know which service is the access log and which are the application logs. **Auto** (the default) reads what MoniShield
did before: `nginx-ingress-controller` when the folder has its lines, otherwise the access log with the most requests, and every other service as an
application log. Open **Configuration** → **Analysis Settings** (admin) to change that for one source (S3, Kafka or Collector); the settings are saved in
`analysis.toml` in the state folder (`S4_ANALYSIS_FILE`) and used at once, without a restart.

- **Access Log** feeds Availability, the HTTP cards and Security. Choose a service when Auto picks the wrong one.
- **Application Logs** feed Root Causes and Request Tracing: Auto is every other service with lines, or choose the services.
- **Request ID Field**: Auto reads `request_id`, `requestId`, `X-Request-ID`, `trace_id`, `traceId`, `reqId` and `correlation_id`; another name (dotted for nested
  JSON, `meta.corr`) is read first. A new name applies to **new lines only**: lines already read keep their values (read today's folder again on the Log Formats
  page to apply it to today). Request Tracing follows a request when the same ID is in the access log and in an application log: add `request_header X-Request-ID
  {http.request.uuid}` and `log_append request_id {http.request.uuid}` to Caddy, `$request_id` to the nginx log format, and write the header in each application log line.
- **Kubernetes Services** is a read-only line: the services named in the server's `.env` (events, authentication, report) whose sections stay hidden when a source has no such logs.
- **Business Metrics** are rules, each on one service: a *Request* rule counts requests of its access log by method, path (as in the endpoint tables, ids read `:n` or `:id`;
  a trailing `*` matches everything below) and status (`2xx` to `5xx`, or a code); a *Log Line* rule counts the application log lines that contain a text (capital letters do not matter).
  **Test on This Folder** counts every rule over the newest folder without saving. The Business page shows one card per rule with the change against the previous folder; without rules it
  suggests the successful POST endpoints of the access log, and **Add** opens the dialog filled in. A service read by a legacy format (Spring Boot) has no log line rules: choose another format on the Log Formats page.

### Raw Logs

**Raw Logs** (Investigate group) shows the original lines of the services for the date in the header, exactly as they were
written. Type what to look for and pick a mode:

- **Text**: words, upper or lower case does not matter (`verify-otp`).
- **Regex**: a regular expression (`"statusCode":5\d\d`); very long patterns and nested repeats such as `(a+)+` are refused.
- **Request ID**: every line of one request; **Follow request** on a selected line does this for you, oldest line first.
- **IP**: one address; `66.66.66.21` does not match `66.66.66.213`.

Narrow the search with the services, the level or HTTP status, the pod and a local time window. A stack trace is shown
with the line it belongs to. Event lines that carry no time get the time of the ingress request with the same request ID
(marked ≈). A search stops after 20 seconds or 20,000 matches and then says it is partial: narrow it. **Download .log**
saves every match as `file:line: text`. Lines are only available while the log files are on disk (see *Data
retention*). Every search and download is written to the audit log with who searched what.

### Servers

**Servers** (Analysis group, after Raw Logs, every signed-in user) shows the load that collectors report: CPU, memory, disk and network
of each server, and CPU, memory, network and restarts of the Docker containers on it, every 30 seconds. The range buttons (1 h, 24 h, 7 d,
30 d) set the charts; this page has no date or data source. A **banner** lists what is unusual now: a CPU or memory value far above the
same hour of the earlier days (a container has "Open Its Logs"), and disks that are 90 % full or more; at most three, then "and N more".
Each server is a card with bars for CPU, memory and the disk of `/` (teal below 70 %, amber from 70, red from 85, the number always
shown) and a status (OK, CPU High, Memory High, Disk Almost Full, Late, Offline). Choose a card to see its four charts and its containers
table (image, CPU, memory used of the limit, network in and out, restarts, memory of the last 24 hours; a container that is not running is
greyed with when it was last seen; on a phone each is a card). When collectors have groups, the cards sit under the group headings and
the **group buttons** (All Groups and one per group) filter them. With no metrics yet the page says so, and admins get a link to
Collectors. A new collector sends metrics by default; a collector registered before this stage has them off: turn them on under
Change Inputs, then run the upgrade command on the server. Details of what is collected and never collected: [`13-metrics.md`](13-metrics.md).

### Endpoints

**Endpoints** in the menu shows whether addresses answer and when their certificates expire, checked from MoniShield and from
collectors. Administrators add them with **Add Endpoint**. See [`14-endpoints.md`](14-endpoints.md).

### Collectors

**Collectors** (Configuration group in the left navigation, admins only) lists the servers and clusters that send their logs
straight to MoniShield. The row of counts shows how many are Online (seen in the last 5 minutes), Late (5 to 60 minutes),
Offline (longer) and Waiting (added, not installed yet). The table shows what each one sends, its version and when it was
last seen (the exact time is in the tooltip); on a phone it becomes a list. Choose a row to open its details beside the
table (below the list on a phone): platform, last address, what it sends, how many lines it received, stored and rejected since
the server started, and the reason of the last rejection.

- **Add Collector**: type a name, choose Linux, Windows, Docker or Kubernetes and choose what it sends (files with the service
  name their lines get, the system journal, Docker containers, Windows Event Log channels; Kubernetes always sends the pod
  logs). **Create Collector** shows the enrollment token (it works once, for 24 hours) and the commands for the platform with
  copy buttons: download the install script, read it, run it with the name and the token. For Kubernetes the page gives the
  `helm` and `kubectl` commands and the `values.yaml` to download. The collector appears as Waiting until it has enrolled.
  A Docker collector names each container as `docker ps` does: the installer adds a small helper and a timer that keep name links to
  the container logs (details in `docs/12-collector.md`). A Docker collector installed earlier keeps the id names until you upgrade
  it: the details panel of an enrolled collector shows an upgrade command (`sudo sh install.sh --upgrade`, no token needed).
- **Replace Key**: makes a new key, shown once, with the exact place to put it for the platform. The old key keeps working
  for 24 hours.
- **Metrics** (in Add Collector and Change Inputs): **Server Metrics** for every platform and **Container Metrics** for Docker hosts only
  (the reason shows on the others; Kubernetes per-container metrics come later). The note under them says what the server stores:
  one point every 30 seconds for 7 days, then one value per hour for 90 days, about 80 MB for one server with 20 containers.
- **Group** (optional, in Add Collector and **Change Group** in the details): up to 40 letters, digits, spaces, dots, underscores or
  hyphens. Existing groups are buttons under the field; a name that differs only in case joins that group. The list shows one section per
  group in alphabetical order and "No Group" last; each header is a button that folds the section (remembered in this browser) and shows
  how many collectors are offline or late. Search by name or host (it opens the matching sections), filter by status, Collapse All /
  Expand All.
- **Change Inputs**: changes what the collector sends. The server then needs its new configuration: run the upgrade command shown
  on the server (`sudo sh install.sh --upgrade`; Windows `install.ps1 -Upgrade`; Kubernetes: download `values.yaml` and run `helm`).
- **Open in Raw Logs**: opens Raw Logs for the collector source (filtered to the host when the collector has sent
  for exactly one).
- **Revoke Collector**: its key stops working at once; the lines already received stay. **Delete Collector** removes a
  revoked collector, or one that never enrolled, from the list.

How a server is connected, step by step, is in [`12-collector.md`](12-collector.md).

### Removing a folder from the list

Admin → **Ingest & import** → **Log folders** card → **Delete**. The folder's data disappears from
the dashboard; files from S3 import (inbox) can be deleted as well. Files in the main log folder are never deleted: the folder
is marked *Ignored* so the sync does not load it again, and it can be brought back with **Restore** + Sync.

## Command line

| Command (`.venv/bin/python -m monishield …`) | Function |
|---|---|
| `status` | effective configuration (without secrets), database contents, latest folder |
| `ingest [--folder 2026-10-06] [--force] [--offline]` | load new/changed log folders; also available from the **Ingest & import** page (admin) |
| `derive --all` | recompute aggregates without re-reading the logs (e.g. after updating the detection rules) |
| `user list`, `user create` | manage accounts from the command line |
| `refdata [--offline]` | update IP owner & location data and map files |
| `import [--dry-run] s3://…/YYYY-MM-DD/` | import a log folder from S3 (see [Import from S3](#import-from-s3)) |
| `forget YYYY-MM-DD` | delete one folder's data from the database |
| `sync` | check the automatic sync folder now, through the running server (needs `S4_JOB_TOKEN`); the server also checks by itself |
| `backup` | make today's backup now (through the running server with `S4_JOB_TOKEN`, or directly when it is stopped) |
| `restore <folder> [--no-accounts] [--no-databases]` | put a backup back, server stopped (see [Backup and restore](#backup-and-restore)) |

Data lives in `data/` (`monishield.duckdb`, map files). Accounts, sessions and the audit log live in PostgreSQL
(`S4_AUTH_DATABASE_URL`) or, without PostgreSQL, in `auth.db` in `S4_STATE_DIR`; the daily backup covers both databases and the accounts (see [Backup and restore](#backup-and-restore)). The server uses a single process: do not
run two `serve` or `ingest` processes at the same time on the same database (DuckDB locks its file).

## Logs from Kafka (Rancher, real time)

Rancher (Cluster → Tools → Logging → **Kafka**) sends one message per container log line:

```json
{"log": "66.66.66.100 - - [05/Oct/2026:09:27:37 +0000] \"GET /mat-view …\" 200 …", "stream": "stdout",
 "kubernetes": {"namespace_name": "ingress-nginx", "container_name": "nginx-ingress-controller", "pod_name": "nginx-ingress-controller-v4v2g"},
 "time": 1791383741, "tag": "…", "docker": {"container_id": "…"}}
```

Its content is **just as complete** as the S3 logs: `log` = one line of the log file, and the namespace/service/pod that in S3 are in the
folder/file names are taken from `kubernetes.*`. MoniShield rewrites the messages into the **same** folder layout as the S3
export (`<date>/<namespace>/<service>/log_<service>_<pod>_<date>-00-00.log` in the inbox), then ingests every
`S4_KAFKA_INGEST_MINUTES` (default 5) — all pages work right away. Tested: the same lines via S3 and via Kafka
produce identical files and identical database contents (`tests/test_kafka.py`). Folder D contains the logs of
(D-1 00.00, D 00.00] WIB like the S3 export, so today's logs go into the folder dated tomorrow. nginx-ingress lines are also
sent to the map (**LIVE** badge): a dot moves on every new request — only the location coordinates are sent to the
browser, not the IP address.

**Setting up in Rancher**: Endpoint Type **Broker** (not Zookeeper), Endpoint `host:9092`, Topic e.g. `k8s-logs`,
**Flush Interval 5–10 seconds** (60 = the map lags by 1 minute), **Enable JSON Parsing NOT ticked** (if ticked,
the JSON line is split into columns and the original line is lost), SASL if the broker uses it (Plain/Scram).
No Kafka yet: `docker compose --profile kafka up -d` (see `docs/06-docker.md`).

**Setting up in MoniShield**: the **Configuration → Kafka** page (broker, topic, SASL; written to `.env`, the consumer is
restarted immediately), or `.env`: `S4_KAFKA_BROKERS`, `S4_KAFKA_TOPIC`, … (section 8a of `.env.example`).

**Checking the result**:
- The **Ingest & import → Logs from Kafka** page: connected/error status, messages received / written / skipped (+ reasons and
  examples of unreadable messages), counts per service, last ingest, last 50 messages.
- The **Check messages in topic** button: fetches the 10 LATEST messages directly from Kafka (without moving the read position) and
  shows the target file of each message — the fastest way to confirm the Rancher format is readable.
- From the command line on the Kafka server (without MoniShield):
  ```sh
  kafka-console-consumer.sh --bootstrap-server HOST:9092 --topic k8s-logs --max-messages 5            # 5 new messages
  kafka-console-consumer.sh --bootstrap-server HOST:9092 --topic k8s-logs --from-beginning --max-messages 5
  kafka-consumer-groups.sh --bootstrap-server HOST:9092 --describe --group monishield                 # LAG = not read yet
  # Docker kafka profile: docker compose exec kafka /opt/kafka/bin/kafka-console-consumer.sh --bootstrap-server localhost:9092 --topic k8s-logs --max-messages 5
  ```
- After ingest: the new date folder appears in the folder picker just like S3 folders.

Note: offsets are committed after the lines are written to disk (at-least-once) — if the server dies in between, some lines
may be recorded twice. Folders already filled by Kafka are not fetched again by the S3 sync; do not import S3 manually
for the same date.

## Import from S3

An admin (the **Ingest & import** page) or an external system with a machine token sends a prefix link, e.g.
`s3://nama-bucket/k8s-logs/2026-09-26/`. The server checks the link against the allowlist, lists the objects,
downloads the log files to the inbox (`S4_INBOX_DIR`, default `data/inbox/`), then runs the ingest for that folder.
Sending the same link again does not re-download objects whose size and ETag are unchanged.

**Enabling** (in the server's `.env`, then restart):

```sh
pip install -e ".[s3]"                                        # boto3
S4_IMPORT_BUCKETS={"nama-bucket": ["k8s-logs/"]}              # allowlist bucket -> prefixes; {} = import off
S4_IMPORT_REGION=ap-southeast-3                               # Jakarta
AWS_ACCESS_KEY_ID=…                                           # read-only access key
AWS_SECRET_ACCESS_KEY=…
```

The allowlist is the **only** barrier between the import page and other buckets that key can read;
it can only be changed in the server configuration, not from the UI. Default limits: 500 objects, 1 GB per object,
5 GB per import, 30 minutes (`S4_IMPORT_MAX_*`, `S4_IMPORT_TIMEOUT_MINUTES`).

**Automatic sync without a link**: enter the parent folder on the page (see [Automatic S3 sync](#automatic-s3-sync)), or in `.env` and then restart the server:

```sh
S4_S3_WATCH=s3://nama-bucket/k8s-logs/      # must be within S4_IMPORT_BUCKETS; comma for more than one
S4_S3_WATCH_MINUTES=60                         # 0 = only the "Check S3 now" button / cron
S4_S3_WATCH_DAYS=30                            # only folders from the last 30 days (0 = the whole history)
S4_S3_WATCH_MAX_FOLDERS=3                      # max. new folders per check, newest first
```

Each check: list the `YYYY-MM-DD` folders directly under the prefix (ListObjectsV2 + Delimiter, folder contents are not
listed) → folders not yet in the dashboard, the log folder, the inbox, or the *Ignored* list are imported + ingested
one by one (recorded in the Import history) → recently synced folders (`S4_S3_WATCH_RECHECK_DAYS`) are re-checked
and only new/changed objects are downloaded. Folders deleted by an admin are marked *Ignored* so they are not downloaded
again (bring them back with **Restore**). The server runs these checks by itself; no cron job is needed. To check right
away from the command line: `.venv/bin/python -m monishield sync` (Docker: `docker compose --profile job run --rm ingest
python -m monishield sync`; needs `S4_JOB_TOKEN`).

Do a dry run first without downloading anything (proves the object layout matches the local log folder):

```sh
python -m monishield import --dry-run s3://nama-bucket/k8s-logs/2026-09-26/
```

From an external system (automated, unattended):

```sh
curl -H "Authorization: Bearer $S4_JOB_TOKEN" -H "X-Requested-With: job" -H "Content-Type: application/json" \
     -d '{"url": "s3://nama-bucket/k8s-logs/2026-09-26/"}' https://<server>/api/v1/admin/imports      # 202 + job_id
curl -H "Authorization: Bearer $S4_JOB_TOKEN" https://<server>/api/v1/admin/imports/<job_id>           # status
```

Credentials are never sent to the browser and never appear in API responses, logs, the database, or the audit log.
An admin can paste temporary credentials on the import page (e.g. while the server key is being replaced); the
pasted credentials are only kept in process memory and are gone when the server restarts. Rotating keys: change `.env`,
restart `app`.

**Security advice.** The key currently in use is read-only but can see every bucket in the Jakarta region.
Create a dashboard-specific IAM user that can only read the log prefix, and use its key on the server:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "ListLogPrefix",
      "Effect": "Allow",
      "Action": "s3:ListBucket",
      "Resource": "arn:aws:s3:::nama-bucket",
      "Condition": { "StringLike": { "s3:prefix": ["k8s-logs/*"] } }
    },
    {
      "Sid": "ReadLogObjects",
      "Effect": "Allow",
      "Action": "s3:GetObject",
      "Resource": "arn:aws:s3:::nama-bucket/k8s-logs/*"
    }
  ]
}
```

The dashboard only uses those two operations (ListObjectsV2 and GetObject); there is no code that writes,
deletes, or lists buckets. Before relying on this feature, make sure the server can reach S3:
`curl -sI https://s3.ap-southeast-3.amazonaws.com`.

## Encrypted API traffic

On top of HTTPS, the web UI encrypts the JSON bodies of its API calls, so they cannot be read in the browser's network
panel or in proxy and CDN logs that record bodies (passive readers):

1. When a page loads, the browser and the server exchange ephemeral ECDH P-256 keys (`POST /api/v1/crypto/handshake`) and
   both derive the same AES-256-GCM key (HKDF-SHA256). The browser's key cannot be exported from the tab.
2. Every JSON request body and response is `nonce + ciphertext`, bound to the method and path, marked with the header
   `X-MS-Enc`. A body cannot be replayed on another endpoint.
3. After a server restart the old keys are gone; the page agrees on a new key and repeats the request by itself.

An encrypted body cannot be compressed by the proxy, so the browser asks (`X-MS-Zip: gzip`) for data answers of 1 KB or more to be
compressed before they are encrypted. Raw Logs and answers about sign-in, users, collectors and configuration are never compressed, because the
size of a compressed body can tell something about secrets in it.

Cost: about 0.1 ms per page load for the key exchange and about 0.1 ms per 200 KB response.

Not encrypted: URLs (paths, query strings), headers and cookies, file downloads (CSV, block list), log file uploads and
the live map stream (coordinates only). So that personal data never sits in a URL, the UI sends every read whose
parameters can hold it as a POST with the parameters in the encrypted body: the global search, table filters, the IP
profile and Raw Logs (search, lines around an entry, and the `.log` download, which arrives as encrypted JSON and is
saved by the browser). In page addresses an IP and a search text come after `#` (`/ips?folder=…#ip=203.0.113.5`,
`#search=…`): browsers never send that part to a server, so it stays out of the Caddy and Cloudflare logs, and the
address can still be bookmarked or shared. Old addresses (`/ips/<ip>`, `?search=`) still open and are rewritten. The GET
forms of those reads remain for Swagger, curl and scripts. Requests without `X-MS-Enc` (Swagger, the cron job, curl, other systems with the
job token) are served as plain JSON, so this is **not an access control**.

What it does not protect against:

- **An active man in the middle**, such as an office proxy that inspects TLS: the key exchange is not authenticated, so
  such a proxy can replace the keys on both sides, or answer `{"enabled": false}` so the browser quietly falls back to
  plain JSON. A signing key would not help, because the JavaScript bundle arrives over the same connection.
- **Whoever controls the browser tab**: the signed-in user, browser extensions and any script injected into the page
  (XSS) can read the key and the data.
- **The server**, which handles the data in plain form.

HTTPS remains the protection in transit; this layer only keeps bodies out of passive logs.
Browsers only offer WebCrypto over HTTPS or `localhost`: over plain `http://` to a LAN address the UI falls back to
plain JSON. Turn it off with `S4_API_ENCRYPTION=false`.

## Developing the UI

```sh
.venv/bin/python -m monishield serve             # terminal 1: API on :8000
cd web && npm run dev                         # terminal 2: Vite on :5173, /api requests are forwarded to :8000
```

## Tests

```sh
.venv/bin/pip install -e ".[test,s3,kafka]"
.venv/bin/pytest -q                       # includes tests/test_import.py (local fake S3, no AWS)
```

Browser smoke test (also a CI job, it must pass before a deploy): it opens every page for all three sources and both languages
and fails on a script error, a 5xx answer or an error card.

```sh
python tools/smoke_server.py /tmp/smoke 8777 &      # sample S3 and Kafka data, built web UI
node tools/smoke_browser.cjs http://127.0.0.1:8777 /tmp/smoke-shots   # screenshots of failing pages
```

The stage-by-stage browser scripts that compared pages with the old dashboard (`tools/uji_*.cjs`) were removed on 2026-10-27:
they used the old `/#/` addresses. The smoke test above replaces them; `tools/check_docker.cjs` (Docker check) stays.
