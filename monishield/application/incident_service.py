"""Incidents (stage 70, docs/15-incidents.md): every alert that is switched on is recorded here, with or without a channel to send it
to. Fed by the Notifier (alert_service.py) and the backup; read and handled by people through interfaces/api/incidents.py.
Rules: domain/incidents.py; rows: ctx.incident_store.

The recording calls (report, clear, sync, sent, prune) NEVER raise: a problem here must not stop an ingest or a message."""
import datetime, logging, threading

from monishield.domain import incidents
from monishield.domain.errors import Fail

log = logging.getLogger(__name__)


def _now(value=None):
    """UTC without zone, whole seconds."""
    t = value or datetime.datetime.now(datetime.timezone.utc)
    if t.tzinfo: t = t.astimezone(datetime.timezone.utc).replace(tzinfo=None)
    return t.replace(microsecond=0)


def _iso(t): return t.isoformat() + 'Z' if t else None


class IncidentService:
    def __init__(self, ctx):
        self.ctx, self._lock = ctx, threading.RLock()

    def _quietly(self, fn):
        try:
            with self._lock, self.ctx.incident_store.tx() as tx: return fn(tx)
        except Exception as e:   # noqa: BLE001
            log.warning('incident not recorded: %s', type(e).__name__)
            return None

    # Recording
    def report(self, key, kind, params, n=None, now=None):
        """The problem `key` is there (again)."""
        self._quietly(lambda tx: self._report(tx, key, kind, params, n, _now(now), False))

    def clear(self, key, now=None, upto=None):
        """The problem is gone. `upto`: only when the incident's log folder is that one or older (the folder arrived)."""
        def run(tx):
            inc = tx.latest(key)
            if inc and (upto is None or str(inc.params.get('folder')) <= upto): self._clear(tx, inc, _now(now))
        self._quietly(run)

    def sync(self, kind, items, now=None, keep=None, source=None):
        """The full current set of one kind, {key: params}: the listed ones are reported, the other open ones cleared.
        `keep(key)` True: neither (it cannot be judged now). `source`: only the incidents of that data source are cleared."""
        def run(tx):
            t = _now(now)
            for key, params in items.items(): self._report(tx, key, kind, params, None, t, True)
            for inc in tx.live(kind):
                if inc.key not in items and (source is None or inc.source == source) and not (keep and keep(inc.key)): self._clear(tx, inc, t)
        self._quietly(run)

    def sent(self, keys, channels, now=None):
        """A message about these incidents reached `channels`."""
        def run(tx):
            for key in keys:
                inc = tx.latest(key)
                if inc: tx.event(inc.id, _now(now), None, 'sent', dict(channels=sorted(channels, key=lambda c: (c == 'email', c))))   # email is named last
        self._quietly(run)

    def prune(self, now=None):
        """Daily housekeeping: resolved incidents older than a year go."""
        return self._quietly(lambda tx: tx.prune(_now(now) - datetime.timedelta(days=incidents.KEEP_DAYS)))

    def _report(self, tx, key, kind, params, n, t, synced):
        params = incidents.clean(kind, params)
        if n is None and kind == 'endpoint_down': n = params.get('fails')   # the failed checks of this run, as counted by the checker
        inc = tx.latest(key)
        what = incidents.decide(inc.state if inc else None, inc.present if inc else False, inc.resolved_at if inc else None, t)
        if what == 'new':
            if inc: inc.present = False   # the one a person resolved long ago is finished
            inc = tx.add(key=key[:300], kind=kind, source=incidents.source_of(kind, key), severity=incidents.severity(kind, params), params=params,
                         state='new', present=True, count=n or 1, opened_at=t, updated_at=t, reopened=0)
            tx.event(inc.id, t, None, 'opened', dict(count=inc.count))
            return
        count = incidents.count_after(inc.count, n, inc.params, params, synced)
        if what == 'reopen':
            if n is None: count = inc.count + 1
            inc.state, inc.handler, inc.resolved_at, inc.resolved_by, inc.reopened = 'new', None, None, None, inc.reopened + 1
            inc.present, inc.count, inc.params, inc.severity, inc.updated_at = True, count, params, incidents.severity(kind, params), t
            tx.event(inc.id, t, None, 'reopened', dict(count=count))
            return
        more = count > inc.count
        inc.present, inc.count, inc.params, inc.severity = True, count, params, incidents.severity(kind, params)
        if not more: return
        inc.updated_at = t
        if what != 'update': return
        last = tx.last_event(inc.id)
        if last and last.action == 'again': last.at, last.detail = t, dict(count=count)   # a run of repeats is one line
        else: tx.event(inc.id, t, None, 'again', dict(count=count))

    def _clear(self, tx, inc, t):
        if not inc.present: return   # finished already, or reopened by a person after it cleared: that one waits for a person
        inc.present = False
        if inc.state != 'resolved':
            inc.state, inc.resolved_at, inc.resolved_by, inc.updated_at = 'resolved', t, None, t
            tx.event(inc.id, t, None, 'resolved')

    # People
    def acknowledge(self, iid, user, now=None): return self._move('acknowledge', iid, user, now)
    def resolve(self, iid, user, note=None, now=None): return self._move('resolve', iid, user, now, note)
    def reopen(self, iid, user, now=None): return self._move('reopen', iid, user, now)

    def _move(self, action, iid, user, now, note=None):
        note = incidents.check_note(note) if note and str(note).strip() else None
        name, t = user['username'], _now(now)
        with self._lock, self.ctx.incident_store.tx() as tx:
            inc = self._get(tx, iid)
            to = incidents.move(action, inc.state)   # checked in the transaction that changes it: two people at once
            if action == 'reopen':
                if tx.others_open(inc.key, inc.id): raise Fail('incident_state', 'The incident has changed: this action is not possible any more.', 409)
                inc.handler, inc.resolved_at, inc.resolved_by, inc.reopened = None, None, None, inc.reopened + 1
            elif action == 'acknowledge': inc.handler = name
            else: inc.handler, inc.resolved_at, inc.resolved_by = inc.handler or name, t, name
            inc.state, inc.updated_at = to, t
            tx.event(inc.id, t, name, dict(acknowledge='acknowledged', resolve='resolved', reopen='reopened')[action], dict(note=note) if note else None)
        return self.detail(iid)

    def note(self, iid, user, text, now=None):
        text, t = incidents.check_note(text), _now(now)
        with self._lock, self.ctx.incident_store.tx() as tx:
            inc = self._get(tx, iid)
            inc.updated_at = t
            tx.event(inc.id, t, user['username'], 'note', dict(note=text))
        return self.detail(iid)

    @staticmethod
    def _get(tx, iid):
        inc = tx.get(iid)
        if not inc: raise Fail('not_found', 'Incident not found.', 404)
        return inc

    # Reading
    def _names(self):
        names = {u['username']: u['display_name'] for u in self.ctx.auth.list_users()}
        return lambda username: names.get(username, username) if username else None

    @staticmethod
    def _item(i, name):
        return dict(id=i.id, kind=i.kind, source=i.source, severity=i.severity, params=i.params, state=i.state, present=i.present, count=i.count,
                    opened_at=_iso(i.opened_at), updated_at=_iso(i.updated_at), resolved_at=_iso(i.resolved_at), resolved_by=name(i.resolved_by),
                    handler=name(i.handler), reopened=i.reopened)

    def overview(self, state='open', now=None):
        """state: open (new + acknowledged) | new | acknowledged | resolved (last 7 days)."""
        states = dict(open=('new', 'acknowledged'), new=('new',), acknowledged=('acknowledged',), resolved=('resolved',)).get(state)
        if not states: raise Fail('invalid_parameter', 'state must be open, new, acknowledged or resolved.', 400)
        t, name = _now(now), self._names()
        since = t - datetime.timedelta(days=incidents.WEEK_DAYS)
        with self.ctx.incident_store.tx() as tx:
            return dict(items=[self._item(i, name) for i in tx.listed(states, since, incidents.LIST_MAX)], counts=tx.counts(since),
                        median_minutes=incidents.median_minutes(tx.spans(since)), now=_iso(t))

    def detail(self, iid):
        """One incident with its timeline (newest first) and what helped last time."""
        name = self._names()
        with self.ctx.incident_store.tx() as tx:
            inc = self._get(tx, iid)
            events = [dict(at=_iso(e.at), who=name(e.who), action=e.action, detail=e.detail) for e in tx.events(iid)]
            return dict(self._item(inc, name), events=events, last=self._helped(tx, inc, name))

    @staticmethod
    def _helped(tx, inc, name):
        """The last note of the latest resolved incident with the same key, else of the same thing elsewhere."""
        subject, rows = incidents.subject(inc.kind, inc.params), tx.noted(inc.kind, inc.id)
        for same in (lambda o: o.key == inc.key, lambda o: incidents.subject(o.kind, o.params) == subject):
            for other, e in rows:
                if e.detail.get('note') and same(other): return dict(note=e.detail['note'], who=name(e.who), at=_iso(e.at))
        return None

    def new_count(self):
        with self.ctx.incident_store.tx() as tx: return tx.counts(_now())['new']
