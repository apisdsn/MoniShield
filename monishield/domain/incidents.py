"""Incidents (stage 70, docs/15-incidents.md): what an alert is once it is recorded. Pure rules: severity, what a new report of
the same thing does, which moves a person may make, what is stored about it. No sentences are stored: `kind` + `params`, the browser
writes title and text in the chosen language (web/src/incidents.js).

PROJECT RULE: no user IP address is kept here. `clean` stores only the listed parameters and replaces every address pattern
(`alerts.scrub`); the one exception is `address`, the endpoint an admin typed to be checked (a server of the site, not a user)."""
import datetime, re

from monishield.domain import alerts
from monishield.domain.errors import Fail

STATES = ('new', 'acknowledged', 'resolved')
SOURCED = ('critical', 'spike', 'ingest_failed')   # their key ends in @<data source>
PARAMS = dict(
    critical=('folder', 'requests', 'ips', 'categories'),
    spike=('folder', 'what', 'service', 'value', 'average', 'days'),
    ingest_failed=('failed', 'error'),
    sync_failed=('errors', 'folders', 'message'),
    folder_missing=('folder', 'newest'),
    backup_failed=('day', 'error'),
    disk_full=('collector', 'host', 'mount', 'pct'),
    metric_unusual=('collector', 'host', 'ctr', 'name', 'current', 'low', 'high'),
    collector_offline=('collector', 'since'),
    endpoint_down=('endpoint_id', 'name', 'address', 'places', 'reason', 'code', 'since', 'fails', 'last_ok_at', 'last_ok_ms', 'expect_status'),
    cert_expiring=('endpoint_id', 'name', 'address', 'days', 'expires_at'),
)
KINDS = tuple(PARAMS)
CRITICAL_KINDS = ('critical', 'ingest_failed', 'backup_failed', 'collector_offline', 'endpoint_down')
SUBJECT = dict(spike=('service', 'what'), disk_full=('collector', 'host', 'mount'), metric_unusual=('collector', 'host', 'ctr', 'name'),
               collector_offline=('collector',), endpoint_down=('endpoint_id',), cert_expiring=('endpoint_id',))
DISK_CRITICAL, CERT_CRITICAL_DAYS = 95, 3
REOPEN_WITHIN = datetime.timedelta(hours=1)   # back so soon after it cleared: the same incident again
STILL_AFTER = datetime.timedelta(hours=24)    # resolved by a person, still reported after this long: a new incident
KEEP_DAYS, MAX_EVENTS, NOTE_MAX, LIST_MAX, WEEK_DAYS = 365, 200, 500, 200, 7
TEXT_MAX = 300
_CONTROL = re.compile(r'[\x00-\x1f\x7f-\x9f\u200e\u200f\u2028-\u202e\u2066-\u2069]')


def _value(v):
    if isinstance(v, str): return alerts.scrub(v)[:TEXT_MAX]
    if isinstance(v, (list, tuple)): return [_value(x) for x in list(v)[:20]]
    return v if v is None or isinstance(v, (bool, int, float)) else _value(str(v))


def clean(kind, params):
    """-> the parameters that are stored: the ones of the kind, without IP addresses."""
    return {k: (str(v)[:TEXT_MAX] if k == 'address' and v is not None else _value(v)) for k, v in (params or {}).items() if k in PARAMS[kind]}


def severity(kind, params):
    """-> 'critical' | 'warning'."""
    if kind == 'disk_full': return 'critical' if (params.get('pct') or 0) >= DISK_CRITICAL else 'warning'
    if kind == 'cert_expiring':
        days = params.get('days')
        return 'critical' if days is not None and days <= CERT_CRITICAL_DAYS else 'warning'
    return 'critical' if kind in CRITICAL_KINDS else 'warning'


def source_of(kind, key): return key.rsplit('@', 1)[1] if kind in SOURCED and '@' in key else ''


def subject(kind, params): return tuple(params.get(k) for k in SUBJECT.get(kind, ()))


def decide(state, present, resolved_at, now):
    """What a report of a key does to its latest incident (state None = there is none).
    -> 'new' | 'update' (it is open) | 'stay' (a person resolved it while the problem was there) | 'reopen'."""
    if state is None: return 'new'
    if state != 'resolved': return 'update'
    if present: return 'new' if now - resolved_at >= STILL_AFTER else 'stay'
    return 'reopen' if now - resolved_at < REOPEN_WITHIN else 'new'


def count_after(count, n, old, new, synced):
    """The repeat counter after another report of an open incident. `n` = the caller counts itself (failed checks). A `sync` that
    just continues does not count; a new log folder (`folder`) does."""
    if n is not None: return n
    if synced: return count + 1 if new.get('folder') != old.get('folder') else count
    return count + 1


# who may do what from which state
MOVES = dict(acknowledge=(('new',), 'acknowledged'), resolve=(('new', 'acknowledged'), 'resolved'), reopen=(('resolved',), 'new'))


def move(action, state):
    """-> the new state; a move that the state does not allow -> Fail 409."""
    allowed, to = MOVES[action]
    if state not in allowed: raise Fail('incident_state', 'The incident has changed: this action is not possible any more.', 409)
    return to


def check_note(text):
    """A note as it is stored: 1 to 500 characters, trimmed, no control characters."""
    text = text.strip() if isinstance(text, str) else ''
    if not 1 <= len(text) <= NOTE_MAX: raise Fail('invalid_note', f'A note must be 1 to {NOTE_MAX} characters.', 400)
    if _CONTROL.search(text): raise Fail('invalid_note', 'A note must not contain line breaks or control characters.', 400)
    return text


def median_minutes(spans):
    """spans = [(opened_at, resolved_at)] -> median whole minutes, None without any."""
    mins = sorted((b - a).total_seconds() / 60 for a, b in spans)
    if not mins: return None
    mid = len(mins) // 2
    return round(mins[mid] if len(mins) % 2 else (mins[mid - 1] + mins[mid]) / 2)


def folder_items(cfg, folder, facts, source):
    """The spike and critical incidents of one log folder -> {'spike': {key: params}, 'critical': {key: params}}, only the kinds whose
    event is switched on (the other kind is left as it is)."""
    kpi, svc, crit = alerts.folder_items(cfg, facts)
    out = {}
    if cfg['events']['spike']:
        out['spike'] = {f'spike:{k}@{source}': dict(folder=folder, what=k, value=v, average=m, days=n) for k, v, m, n in kpi}
        out['spike'].update({f'spike:svc:{s}@{source}': dict(folder=folder, service=s, value=e, average=m, days=n) for s, e, m, n in svc})
    if cfg['events']['critical']: out['critical'] = {f'critical@{source}': dict(crit, folder=folder)} if crit else {}
    return out
