# 15 — Incidents

Every alert in one place: what happened, who is handling it and what was done. The page is `/incidents` (every signed-in user);
the sidebar entry counts the **new** ones.

## 1. What opens an incident, and what clears it

An event is recorded when it is switched on under **Notifications** (`S4_ALERT_EVENTS`), whether or not a channel is set up or the
message could be sent. The daily report and test messages are not incidents.

| Kind | Opens when | Severity | Clears when |
|---|---|---|---|
| `critical` | the newest folder of a data source has critical attack requests | critical | a later ingest finds none in the newest folder |
| `spike` | a number or a service's errors in the newest folder are far above the average of comparable days (the floors of the notifications) | warning | a later ingest no longer finds it |
| `ingest_failed` | an ingest ends with an error or with files that fail to parse | critical | the next good ingest |
| `sync_failed` | a sync with object storage does not finish cleanly | warning | the next clean sync |
| `folder_missing` | the expected log folder has not arrived | warning | the folder is there |
| `backup_failed` | the daily backup fails | critical | the next good backup |
| `disk_full` | a mount point of a server is 90% full or more | critical from 95%, else warning | it drops below the limit |
| `metric_unusual` | CPU or memory is far above what is usual | warning | the value is usual again |
| `collector_offline` | a collector is offline | critical | it is online again |
| `endpoint_down` | an endpoint does not answer (reported by the endpoint checks) | critical | it answers again |
| `cert_expiring` | a certificate is about to expire (reported by the endpoint checks) | critical from 3 days left, else warning | it is renewed |

Disks, unusual values and collectors are looked at after every metrics roll-up (every 5 minutes). While a collector sends nothing,
or the metrics cannot be read, its incidents stay as they are. Switching an event off leaves its open incidents for a person to resolve.
Only the newest folder of a source counts, so the first ingest of old days opens nothing.

## 2. One incident per problem

- Each problem has a key (kind, source and what it is about). A repeat does not open a second incident: the count goes up and the
  timeline keeps one line for the repeats.
- An incident that cleared and comes back **within an hour** is reopened. Later, it is a new one.
- An incident resolved **by a person** while the problem goes on stays resolved until the problem clears. If it is still reported
  after 24 hours, a new incident opens.
- **What Helped Last Time** shows the note of the latest resolved incident of the same problem (or of the same kind and subject).

## 3. States and who can do what

New → Acknowledged → Resolved, and Reopen back to New. Every signed-in user can acknowledge, resolve (with an optional note),
reopen and add notes (1 to 500 characters, one line, shown as plain text). When two people act at once, the second one is told that
the incident has changed. Actions are written to the audit log. The **median time to resolve** is taken over the incidents resolved
in the last 7 days.

## 4. Privacy

An incident stores its kind and a few numbers and names (services, hosts, mount points, endpoint names and addresses), never a
sentence: the browser writes the text in the chosen language. IP addresses of users are never stored in it; any address inside an
error message is replaced with `[IP]` (an endpoint's own address is kept as the administrator typed it). Notes are typed by people
and kept as written. Notifications are unchanged: numbers and links only, no names.

## 5. Retention

The tables `incident` and `incident_event` are in the account database. Resolved incidents older than 365 days are removed by the
daily housekeeping. An incident keeps at most 200 timeline lines (the opening one is always kept).

## 6. API

All under `/api/v1/incidents`, for every signed-in user:

| Request | Answer |
|---|---|
| `GET ""` with `?state=open\|new\|acknowledged\|resolved` | items (newest first, at most 200), counts, `median_minutes`, `now`. `open` is new and acknowledged; `resolved` is the last 7 days |
| `GET /count` | `{new}`, for the sidebar. This request does not count as activity of the session (idle sign-out) |
| `GET /{id}` | the incident, its timeline (newest first) and the last note that helped |
| `POST /{id}/acknowledge`, `/resolve`, `/reopen`, `/note` | the incident as it is afterwards; 409 when the action is no longer possible |

## 7. Code

`domain/incidents.py` (rules, pure), `application/incident_service.py` (never raises into ingest, sync or sending),
`infrastructure/incident_store.py`, `interfaces/api/incidents.py`, `web/src/pages/Incidents.svelte` with `web/src/incidents.js`.
Sample data for the browser test: `tools/seed_incidents.py`. Tests: `tests/test_incidents.py`, `tests/test_incidents.mjs`.
