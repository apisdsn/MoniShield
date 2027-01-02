# 14 — Endpoints and certificates

The **Endpoints** page shows whether addresses answer and when their certificates expire. Each address is opened at a fixed
interval from MoniShield's own server, from collectors, or both.

## 1. Use

- Every signed-in user sees the page. A user who is not an administrator sees addresses without their query string.
- An administrator adds, edits, deletes, tests and checks. Deleting an endpoint also deletes its results and outages.
- **Check From**: choose a collector on another server as well. MoniShield cannot report its own server as down.
- **Test Now** opens the address once from MoniShield and stores nothing. **Check Now** stores one check from MoniShield.
  Both are limited to 30 a minute per user.
- `/endpoints#e=<id>` opens one endpoint.

## 2. What is checked

One `GET` with the User-Agent `MoniShield-Check`, no cookies. The answer must have the expected status (default 200; redirects
are followed, so 3xx cannot be expected) and, when set, contain a text (searched in the first 256 KB). One budget of 10 seconds
covers the name lookup, all redirects and the body. The response time is measured until the headers of the final answer.

| Status | Meaning |
|---|---|
| Down | a place has failed as many times in a row as **Alert After Failed Checks** says |
| Slow | the latest good answer of a place took more than 1500 ms |
| Up | otherwise |
| Waiting | no result, or the newest one is older than 3 intervals and 2 minutes (such a place is not counted) |

An outage starts with the first failed check of the run. In the 30 day bars a day is red when an outage touched it, amber when a
check failed without an outage or 5 % or more of the answers were slow, and neutral without data. Uptime is good checks divided
by checks over 30 days, rounded down to two decimals.

**Certificate** (the first host of the configured `https` address): expiry date, issuer and whether the name matches. A
certificate that fails verification is read with a second handshake that sends no request. Fourteen days or less is shown as a
warning, three or less as an error.

## 3. Limits

100 endpoints; name 60 characters, address 500, expected text 200; interval 1, 5 or 15 minutes; 8 checks at once from this
server. Single results are kept `S4_METRICS_RAW_DAYS`, day totals and outages `S4_METRICS_HOUR_DAYS`.

## 4. Address rules and privacy

An administrator chooses addresses that the server opens, so checks from MoniShield follow these rules:

- only `http` and `https`, no user name or password in the address;
- the name is looked up once per hop and the check is refused when **any** returned address is loopback, link-local (which
  includes cloud metadata services), a known metadata address, unspecified, multicast or reserved;
- the connection goes to the address that was checked, with the name kept for `Host`, SNI and certificate verification;
- every redirect (at most 5) is checked again, and an address on the internet cannot redirect the check to an internal one;
- proxy settings of the environment are not used.

Private network addresses are allowed on purpose: internal services are the usual thing to watch.

A **collector** looks names up and follows redirects itself. For checks from a collector only addresses written as numbers (and,
when MoniShield is also a place, loopback names) are refused when the endpoint is saved. A collector may check its own loopback.

Nothing of the page's content is stored, logged or returned. The audit log records the name and the host. Notifications carry
counts and a link only, never a name or an address.

## 5. Collectors

Linux, Docker and Windows collectors can check (not Kubernetes). The checks are part of the collector's configuration
(`http_check` receivers), so a collector gets a new or changed one only after its update command
(`install.sh --upgrade`, Windows `install.ps1 -Upgrade`). Until then the endpoint's details and the Collectors page say so.
A collector without endpoints gets the same configuration as before. Results arrive with the metrics
(`POST /api/v1/collector/metrics`); results for addresses that are not assigned to the collector are ignored.

## 6. Notifications

*Endpoint Down* (one message, and one when it answers again) and *Certificate Expiring* (once for each chosen number of days).
Both are on by default. While an event is on, each problem is also kept on the page Incidents, with or without a channel ([`15-incidents.md`](15-incidents.md)). An `.env` with its own `S4_ALERT_EVENTS` list does not have them: tick them on the Notifications page.

## 7. API

`/api/v1/endpoints` (list), `/api/v1/endpoints/{id}` (details); administrators: `POST`, `PUT /{id}`, `DELETE /{id}`,
`POST /{id}/check`, `POST /test`.

## 8. Troubleshooting

| What you see | Check |
|---|---|
| Waiting | a collector that has not run its update command, is offline, or whose clock is wrong |
| "The address is not allowed" | the name resolves to an address that section 4 refuses |
| "The certificate is not trusted" | a self-signed certificate or a private authority that the server (or collector) does not know |
| No certificate for an `https` address | not seen yet; a collector reports it with its next check |
