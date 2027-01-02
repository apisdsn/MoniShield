"""Endpoints & SSL use cases (docs/14-endpoints.md): the definitions (account database), the checks from this server (a scheduler
with a few workers), the results a collector sends, and what the page and the notifications read. Rules: domain/endpoints.py."""
import datetime, hashlib, json, threading, time
from concurrent.futures import ThreadPoolExecutor

from monishield.domain import endpoints as rules, otlp_checks, timezone
from monishield.domain.errors import Fail
from monishield.domain.otlp_logs import Bad

WORKERS, TICK = 8, 1.0
SERIES_MINUTES, OUTAGE_ROWS = 5, 20
ORDER = dict(down=0, slow=1, waiting=2, up=3)


def _utc(): return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)   # stored times are UTC without zone


def _iso(t): return None if t is None else t.replace(microsecond=0, tzinfo=None).isoformat() + 'Z'


def _check_key(d): return hashlib.sha256(json.dumps([d['id'], d['url'], d['interval_min'], d['must_contain']]).encode()).hexdigest()[:12]


def _merge(outages, now):
    """Outages of the places -> one list where the times that overlap are one outage, oldest first (`ended` None = still open)."""
    out = []
    for o in sorted(outages, key=lambda o: o['started']):
        last = out[-1] if out else None
        if last and (last['ended'] is None or o['started'] <= last['ended']):
            if last['ended'] is not None and (o['ended'] is None or o['ended'] > last['ended']): last['ended'] = o['ended']
        else: out.append(dict(o))
    return out


class EndpointService:
    def __init__(self, ctx):
        self.ctx = ctx
        self.lock = threading.RLock()             # definitions and what is stored for them change together
        self._defs = None
        self._next, self._running = {}, set()     # the scheduler: id -> when it is due; ids being checked
        self._thread, self._pool, self._stop = None, None, threading.Event()

    # Definitions
    def definitions(self):
        with self.lock:
            if self._defs is None: self._defs = self.ctx.auth.endpoint_list()
            return self._defs

    def _changed(self, eid=None):
        self._defs = None
        self._next.pop(eid, None)   # due again at once

    def get(self, eid):
        d = next((d for d in self.definitions() if d['id'] == eid), None)
        if not d: raise Fail('not_found', 'Endpoint not found.', 404)
        return d

    def create(self, body, admin, ip=None):
        d = rules.normalize(body, self.ctx.collectors.list())
        with self.lock:
            out = self.ctx.auth.endpoint_create(d, admin, ip, rules.MAX_ENDPOINTS)
            self.ctx.checks.forget(eid=out['id'])   # the account database may give out the id of a deleted one
            self._changed(out['id'])
        return out

    def update(self, eid, body, admin, ip=None):
        d = rules.normalize(body, self.ctx.collectors.list())
        with self.lock:
            old = self.get(eid)
            out = self.ctx.auth.endpoint_update(eid, d, admin, ip)
            if any(old[k] != out[k] for k in ('url', 'expect_status', 'must_contain')): self.ctx.checks.reset(eid, _utc())
            else: self.ctx.checks.reset(eid, _utc(), [rules.place_number(p) for p in old['places'] if p not in out['places']])
            self._changed(eid)
        self._notify()
        return out

    def delete(self, eid, admin, ip=None):
        with self.lock:
            self.ctx.auth.endpoint_delete(eid, admin, ip)
            self.ctx.checks.forget(eid=eid)
            self._changed(eid)
        self._notify()

    def collector_deleted(self, cid):
        with self.lock:
            self.ctx.auth.endpoint_drop_place(cid)
            self.ctx.checks.forget(place=cid)
            self._changed()

    # The collector's configuration
    def checks_for(self, cid):
        """The checks in the configuration of collector `cid`."""
        return [dict(id=d['id'], url=d['url'], interval_min=d['interval_min'], must_contain=d['must_contain']) for d in self.definitions() if cid in d['places']]

    def downloaded(self, cid, checks):
        """The collector just got a configuration with these checks."""
        self.ctx.auth.collector_set_checks(cid, ','.join(sorted(_check_key(d) for d in checks)))

    @staticmethod
    def _can_update(c):
        return c['platform'] != 'kubernetes' and c['status'] not in ('revoked', 'waiting')   # a waiting one gets them when it enrolls

    def needs_update(self, collector):
        """True when the configuration the collector has does not hold the checks it should run now."""
        return self._can_update(collector) and collector.get('checks_seen', '') != ','.join(sorted(_check_key(d) for d in self.checks_for(collector['id'])))

    # Checks
    def _notify(self):
        try: self.ctx.alerts.after_checks()
        except Exception: pass   # noqa: BLE001  a notification problem must not lose a result

    def _store(self, d, place, result, cert, now):
        with self.lock:
            current = next((x for x in self.definitions() if x['id'] == d['id']), None)
            if not current or current['updated_at'] != d['updated_at']: return   # edited or deleted while it ran
            _state, opened, closed = self.ctx.checks.record(d['id'], place, result, d['alert_after'])
            cert_changed = d['url'].startswith('https:') and cert is not None and self.ctx.checks.set_cert(d['id'], place, cert, now)
        if opened or closed or cert_changed: self._notify()

    def run_check(self, d):
        """One check of the definition `d` from this server."""
        now = _utc()
        r = self.ctx.checker.check(d['url'], d['expect_status'], d['must_contain'])
        self._store(d, 0, dict(t=now, ok=r['ok'], ms=r['ms'], code=r['code'], reason=r['reason']), r['cert'], now)

    def check_now(self, eid):
        d = self.get(eid)
        if rules.SELF not in d['places']: raise Fail('checked_by_collector', 'Only its collectors check this endpoint, at its own interval.', 409)
        with self.lock:
            if eid in self._running: raise Fail('check_running', 'This endpoint is being checked right now.', 409)
            self._running.add(eid)
        try: self.run_check(d)
        finally:
            with self.lock:
                self._running.discard(eid)
                self._next[eid] = time.monotonic() + d['interval_min'] * 60

    def test(self, body):
        """The Test Now button: one check from this server of what the dialog holds; nothing is stored."""
        d = rules.normalize(dict(body, name=body.get('name') or 'Test'), self.ctx.collectors.list())
        if rules.SELF not in d['places']: raise Fail('checked_by_collector', 'Test Now checks from MoniShield; choose MoniShield as a place to use it.', 409)
        r = self.ctx.checker.check(d['url'], d['expect_status'], d['must_contain'])
        cert = r['cert']
        if cert:
            days = rules.days_left(cert['expires_at'] and cert['expires_at'].replace(tzinfo=None), _utc())
            cert = dict(days=days, level=rules.cert_level(days, cert['problem']), problem=cert['problem'])
        return dict(ok=r['ok'], code=r['code'], ms=r['ms'], reason=r['reason'], expect_status=d['expect_status'], cert=cert)

    def receive(self, collector, checks, now, max_age=None):
        """Results from a collector's configuration (domain/otlp_checks.split). Only addresses of endpoints assigned to it count,
        others are ignored without a word; the expected status and text are judged here. -> {reason: refused results}."""
        rejected, now_n = {}, now.astimezone(datetime.timezone.utc).replace(tzinfo=None)
        mine = {d['url']: d for d in self.definitions() if collector['id'] in d['places']}
        for url, t_ns, points in sorted(checks, key=lambda c: c[1]):
            d = mine.get(url)
            if not d: continue
            try: r = otlp_checks.result(points, t_ns, now, max_age)
            except Bad as e:
                rejected[str(e)] = rejected.get(str(e), 0) + 1
                continue
            t, code = r['t'].replace(tzinfo=None), r['code']
            reason = r['reason'] if code is None else 'status' if code != d['expect_status'] else 'content' if d['must_contain'] and r['content_failed'] else None
            cert = None
            if reason in ('tls_expired', 'tls_name', 'tls_untrusted'):
                cert = dict(expires_at=None, issuer=None, name_ok=reason != 'tls_name', problem=reason)
            elif r['cert'] and -10 ** 9 < r['cert'][0] < 10 ** 10:
                cert = dict(expires_at=t + datetime.timedelta(seconds=r['cert'][0]), issuer=r['cert'][1], name_ok=True, problem=None)
            self._store(d, collector['id'], dict(t=t, ok=reason is None, ms=r['ms'], code=code, reason=reason), cert, now_n)
        return rejected

    # Reading
    def _snapshot(self, now):
        """Everything the list, the details and the problems are made of."""
        z = timezone.current()
        today = (now + z.delta).date()
        since = today - datetime.timedelta(days=rules.DAYS - 1)
        checks = self.ctx.checks
        return dict(now=now, offset=z.delta, today=today, states=checks.states(), certs=checks.certs(),
                    days=checks.days(since, now, int(z.delta.total_seconds())),
                    outages=checks.outages(datetime.datetime.combine(since, datetime.time()) - z.delta))

    def _item(self, d, snap, names, admin):
        now, places = snap['now'], [rules.place_number(p) for p in d['places']]
        states = [snap['states'].get((d['id'], p)) for p in places]
        status, ms = rules.status(states, d['interval_min'], now)
        days = {}
        for p in places:
            for day, v in snap['days'].get(d['id'], {}).get(p, {}).items():
                days[day] = tuple(a + b for a, b in zip(days.get(day, (0, 0, 0)), v))
        outage_days = set()
        for o in snap['outages']:
            if o['eid'] == d['id'] and o['place'] in places:
                first = (o['started'] + snap['offset']).date()
                outage_days.update(rules.days_between(max(first, snap['today'] - datetime.timedelta(days=rules.DAYS - 1)), ((o['ended'] or now) + snap['offset']).date()))
        https = d['url'].startswith('https:')
        cert = rules.worst_cert([c for c in snap['certs'].get(d['id'], []) if c['place'] in places], now) if https else None
        return dict(id=d['id'], name=d['name'], url=d['url'] if admin else rules.without_query(d['url']), places=d['places'],
                    place_names=[names.get(p, '') for p in places], status=status, ms=ms, bars=rules.bars(days, outage_days, snap['today']),
                    uptime=rules.uptime(days, snap['today']), tls=https, checked=any(s for s in states),
                    cert=None if not cert else dict(days=cert['days'], level=rules.cert_level(cert['days'], cert['problem']), problem=cert['problem']))

    def _names(self, collectors): return {0: 'MoniShield', **{c['id']: c['name'] for c in collectors}}

    def overview(self, admin, alerts_on):
        now = _utc()
        collectors = self.ctx.collectors.list()
        snap = self._snapshot(now)
        names = self._names(collectors)
        items = [self._item(d, snap, names, admin) for d in self.definitions()]
        items.sort(key=lambda x: (ORDER[x['status']], x['name'].casefold()))
        counts = {k: sum(1 for x in items if x['status'] == k) for k in ORDER}
        counts['certs'] = sum(1 for x in items if x['cert'] and x['cert']['days'] is not None and x['cert']['days'] <= rules.CERT_WARN)
        out = dict(items=items, counts=counts, slow_ms=rules.SLOW_MS, now=_iso(now), alerts_on=alerts_on)
        if admin: out['places'] = [dict(id=rules.SELF, name='MoniShield'), *(dict(id=c['id'], name=c['name']) for c in rules.choices(collectors))]
        return out

    def detail(self, eid, admin):
        now = _utc()
        d = self.get(eid)
        collectors = self.ctx.collectors.list()
        snap = self._snapshot(now)
        names = self._names(collectors)
        places = [rules.place_number(p) for p in d['places']]
        out = self._item(d, snap, names, admin)

        # answer times of the last 24 hours: one line per place, a gap where there was no good answer
        step = max(SERIES_MINUTES, d['interval_min']) * 60
        epoch = datetime.datetime(1970, 1, 1)
        first = epoch + datetime.timedelta(seconds=(int((now - epoch).total_seconds()) // step + 1) * step) - datetime.timedelta(hours=24)
        count = 86400 // step
        rows = {(r['place'], r['bucket']): r for r in self.ctx.checks.series(eid, first, step)}
        series = []
        for p in places:
            values = [rows[(p, i)]['ms'] if (p, i) in rows else None for i in range(count)]
            for i in range(1, count - 1):   # checks as far apart as the steps can leave one step empty
                if d['interval_min'] >= SERIES_MINUTES and (p, i) not in rows and values[i - 1] is not None and values[i + 1] is not None:
                    values[i] = round((values[i - 1] + values[i + 1]) / 2)
            series.append(dict(place=rules.SELF if p == 0 else p, name=names.get(p, ''), ms=values))
        outages = _merge([o for o in self.ctx.checks.outages(now - datetime.timedelta(days=rules.DAYS), eid) if o['place'] in places], now)
        index = lambda t: min(count - 1, max(0, int((t - first).total_seconds() // step)))   # noqa: E731
        out.update(times=[_iso(first + datetime.timedelta(seconds=step * i)) for i in range(count)], series=series,
                   bands=[[index(o['started']), index(o['ended'] or now)] for o in outages if (o['ended'] or now) > first],
                   outages=[dict(started=_iso(o['started']), ended=_iso(o['ended']), seconds=int(((o['ended'] or now) - o['started']).total_seconds()),
                                 reason=o['reason'], code=o['code']) for o in outages[::-1][:OUTAGE_ROWS]],
                   interval_min=d['interval_min'], alert_after=d['alert_after'], expect_status=d['expect_status'])
        cert = rules.worst_cert([c for c in snap['certs'].get(eid, []) if c['place'] in places], now) if out['tls'] else None
        out['certificate'] = None if not cert else dict(expires_at=_iso(cert['expires_at']), days=cert['days'], level=rules.cert_level(cert['days'], cert['problem']),
                                                       issuer=cert['issuer'], name_ok=cert['name_ok'], problem=cert['problem'])
        if admin:
            key = _check_key(d)
            out.update(must_contain=d['must_contain'], cert_days=d['cert_days'],
                       old_config=[dict(id=c['id'], name=c['name']) for c in collectors
                                   if c['id'] in places and self._can_update(c) and key not in c.get('checks_seen', '').split(',')])
        return out

    # Problems (notifications; Incidents reads the same)
    def watch(self, now=None):
        """-> (problems() result, ids that answer, ids without a current result, [(id, days left, the chosen thresholds)])."""
        now = now or _utc()
        snap = self._snapshot(now)
        names = self._names(self.ctx.collectors.list())
        down, certs, up, waiting, expiry = {}, {}, set(), set(), []
        for d in self.definitions():
            places = [rules.place_number(p) for p in d['places']]
            states = {p: s for p in places if (s := snap['states'].get((d['id'], p)))}
            status, _ms = rules.status(list(states.values()), d['interval_min'], now)
            base = dict(endpoint_id=d['id'], name=d['name'], address=rules.without_query(d['url']))
            if status == 'down':
                bad = {p: s for p, s in states.items() if s['down_since'] and rules.fresh(s, d['interval_min'], now)}
                worst = min(bad.values(), key=lambda s: s['down_since'])
                good = max((s for s in states.values() if s['good_t']), key=lambda s: s['good_t'], default=None)
                down[f"endpoint_down:{d['id']}"] = dict(base, places=[names.get(p, '') for p in bad], reason=worst['reason'], code=worst['code'],
                                                        since=_iso(worst['down_since']), fails=worst['fails'], last_ok_at=_iso(good and good['good_t']),
                                                        last_ok_ms=good and good['good_ms'], expect_status=d['expect_status'])
            elif status == 'waiting': waiting.add(d['id'])
            else: up.add(d['id'])
            cert = rules.worst_cert([c for c in snap['certs'].get(d['id'], []) if c['place'] in places], now) if d['url'].startswith('https:') else None
            if cert and cert['days'] is not None:
                expiry.append((d['id'], cert['days'], d['cert_days']))
                if d['cert_days'] and cert['days'] <= max(d['cert_days']):
                    certs[f"cert_expiring:{d['id']}"] = dict(base, days=cert['days'], expires_at=_iso(cert['expires_at']))
        return dict(endpoint_down=down, cert_expiring=certs), up, waiting, expiry

    def problems(self, now=None): return self.watch(now)[0]

    # Scheduler
    def tick(self, now):
        """Give what is due to the workers. An endpoint is never checked twice at once; after a pause nothing piles up."""
        with self.lock:
            due = {d['id']: d for d in self.definitions() if rules.SELF in d['places']}
            for eid in [e for e in self._next if e not in due]: del self._next[eid]
            new = [e for e in due if e not in self._next]
            for i, eid in enumerate(new): self._next[eid] = now + i * due[eid]['interval_min'] * 60 / len(new)   # spread the first checks
            for eid, d in due.items():
                if now < self._next[eid] or eid in self._running: continue
                step = d['interval_min'] * 60
                self._next[eid] += step
                if self._next[eid] <= now: self._next[eid] = now + step
                self._running.add(eid)
                self._pool.submit(self._work, d)

    def _work(self, d):
        try:
            if not self._stop.is_set(): self.run_check(d)
        except Exception: pass   # noqa: BLE001  one endpoint must not stop the checks
        finally:
            with self.lock: self._running.discard(d['id'])

    def start(self, tick=TICK):
        if self._thread: return
        self._stop = threading.Event()
        self._pool = ThreadPoolExecutor(max_workers=WORKERS, thread_name_prefix='endpoint')

        def loop():
            while not self._stop.wait(tick):
                try: self.tick(time.monotonic())
                except Exception: pass   # noqa: BLE001  e.g. the account database is away: the next tick tries again
        self._thread = threading.Thread(target=loop, name='endpoint-scheduler', daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        if self._thread: self._thread.join(5)
        if self._pool: self._pool.shutdown(wait=True, cancel_futures=True)
        self._thread = self._pool = None
