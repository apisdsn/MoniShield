"""Results of the endpoint checks (docs/14-endpoints.md), in the metrics file `metrics.duckdb` with its connection and lock.

    check_result(eid, place, t, ok, ms, code, reason)          every check, kept S4_METRICS_RAW_DAYS
    check_day(eid, place, day, n, ok_n, slow_n, ms_sum)        per LOCAL day, kept S4_METRICS_HOUR_DAYS
    check_state(eid, place, …)                                 the last result and the run of failures (domain/endpoints.advance)
    check_outage(eid, place, started, ended, reason, code)     ended NULL = still down
    check_cert(eid, place, checked_at, expires_at, issuer, name_ok, problem)

`eid` is the endpoint's id, `place` is 0 for this server, else a collector's id. Times are UTC without zone. Rows of a deleted
endpoint or collector go at once, because the account database may give its id to a new one. No page content and no address is
stored here."""
import datetime

from monishield.domain import endpoints as rules
from monishield.infrastructure.metrics_store import naive

SCHEMA = '''
CREATE TABLE IF NOT EXISTS check_result (eid BIGINT, place BIGINT, t TIMESTAMP, ok BOOLEAN, ms INTEGER, code INTEGER, reason VARCHAR);
CREATE TABLE IF NOT EXISTS check_day (eid BIGINT, place BIGINT, day DATE, n INTEGER, ok_n INTEGER, slow_n INTEGER, ms_sum BIGINT, PRIMARY KEY (eid, place, day));
CREATE TABLE IF NOT EXISTS check_state (eid BIGINT, place BIGINT, t TIMESTAMP, ok BOOLEAN, ms INTEGER, code INTEGER, reason VARCHAR, fails INTEGER,
    first_fail TIMESTAMP, good_t TIMESTAMP, good_ms INTEGER, down_since TIMESTAMP, PRIMARY KEY (eid, place));
CREATE TABLE IF NOT EXISTS check_outage (eid BIGINT, place BIGINT, started TIMESTAMP, ended TIMESTAMP, reason VARCHAR, code INTEGER);
CREATE TABLE IF NOT EXISTS check_cert (eid BIGINT, place BIGINT, checked_at TIMESTAMP, expires_at TIMESTAMP, issuer VARCHAR, name_ok BOOLEAN,
    problem VARCHAR, PRIMARY KEY (eid, place));
'''
TABLES = ('check_result', 'check_day', 'check_state', 'check_outage', 'check_cert')
STATE = ('t', 'ok', 'ms', 'code', 'reason', 'fails', 'first_fail', 'good_t', 'good_ms', 'down_since')
# checks per local day from the single results; `?` = the site's offset to UTC in seconds, the slow limit, the oldest time read
_PER_DAY = f'''SELECT eid, place, CAST(t + to_seconds(?) AS DATE) AS day, count(*) AS n, count(*) FILTER (WHERE ok) AS ok_n,
    count(*) FILTER (WHERE ok AND ms > {rules.SLOW_MS}) AS slow_n, coalesce(sum(ms) FILTER (WHERE ok), 0) AS ms_sum
    FROM check_result WHERE t >= ? GROUP BY ALL'''
RECENT = datetime.timedelta(hours=48)   # days this young are also counted from the results when read (the roll-up runs every few minutes)


class ChecksStore:
    def __init__(self, metrics):
        self.metrics, self._con = metrics, None

    @property
    def lock(self): return self.metrics.lock

    def _open(self):
        """The shared connection, with the tables of this adapter (call with the lock held)."""
        con = self.metrics.open()
        if con is not self._con:
            con.execute(SCHEMA)
            self._con = con
        return con

    def _rows(self, sql, params=()):
        with self.lock:
            cur = self._open().execute(sql, list(params))
            names = [c[0] for c in cur.description]
            return [dict(zip(names, r)) for r in cur.fetchall()]

    # writing
    def record(self, eid, place, result, alert_after):
        """Store one check and move the state of that place. -> (state, opened, closed) of domain/endpoints.advance."""
        r = dict(result, t=naive(result['t']))
        with self.lock:
            con = self._open()
            if con.execute('SELECT 1 FROM check_result WHERE eid = ? AND place = ? AND t = ?', [eid, place, r['t']]).fetchone():
                return self.state(eid, place), None, None   # a batch a collector sent twice
            con.execute('INSERT INTO check_result VALUES (?, ?, ?, ?, ?, ?, ?)', [eid, place, r['t'], r['ok'], r['ms'], r['code'], r['reason']])
            before = self.state(eid, place)
            state, opened, closed = rules.advance(before, r, alert_after)
            if state is not before:
                con.execute(f"INSERT OR REPLACE INTO check_state (eid, place, {', '.join(STATE)}) VALUES ({', '.join('?' * (len(STATE) + 2))})",
                            [eid, place, *(state[k] for k in STATE)])
            if opened: con.execute('INSERT INTO check_outage VALUES (?, ?, ?, NULL, ?, ?)', [eid, place, opened['started'], opened['reason'], opened['code']])
            if closed: con.execute('UPDATE check_outage SET ended = ? WHERE eid = ? AND place = ? AND ended IS NULL', [closed[1], eid, place])
            return state, opened, closed

    def set_cert(self, eid, place, cert, now):
        """cert = dict(expires_at, issuer, name_ok, problem) or None (no TLS seen). -> True when it differs from the stored one
        (another expiry date or another problem)."""
        with self.lock:
            con = self._open()
            if cert is None:
                return False
            old = con.execute('SELECT expires_at, problem FROM check_cert WHERE eid = ? AND place = ?', [eid, place]).fetchone()
            expires = cert['expires_at'] and naive(cert['expires_at']).replace(microsecond=0)
            con.execute('INSERT OR REPLACE INTO check_cert VALUES (?, ?, ?, ?, ?, ?, ?)',
                        [eid, place, naive(now), expires, cert.get('issuer'), cert.get('name_ok', True), cert.get('problem')])
            # a collector reports the seconds that are left, so the date moves a little between checks
            return not old or old[1] != cert.get('problem') or (old[0] is None) != (expires is None) or bool(expires and abs(expires - old[0]) > datetime.timedelta(hours=1))

    def reset(self, eid, now, places=None):
        """The endpoint's address or expectation changed, or a place was taken away (`places`, None = all): open outages end now and
        the states and certificates start again. The history stays."""
        with self.lock:
            con = self._open()
            if places is not None and not places: return
            where = 'eid = ?' + ('' if places is None else f" AND place IN ({', '.join('?' * len(places))})")
            params = [eid, *(places or [])]
            con.execute(f'UPDATE check_outage SET ended = ? WHERE {where} AND ended IS NULL', [naive(now), *params])
            for table in ('check_state', 'check_cert'): con.execute(f'DELETE FROM {table} WHERE {where}', params)

    def forget(self, eid=None, place=None):
        """Everything of a deleted endpoint, or of a deleted collector."""
        column, value = ('eid', eid) if eid is not None else ('place', place)
        with self.lock:
            con = self._open()
            for table in TABLES: con.execute(f'DELETE FROM {table} WHERE {column} = ?', [value])

    # roll-up and retention (application/metrics_service.py)
    def rollup(self, offset_seconds):
        """check_day from the results, idempotent. A day never shrinks: one whose first results are already pruned keeps its count."""
        with self.lock:
            self._open().execute(f'''INSERT INTO check_day {_PER_DAY} ON CONFLICT (eid, place, day)
                DO UPDATE SET n = excluded.n, ok_n = excluded.ok_n, slow_n = excluded.slow_n, ms_sum = excluded.ms_sum WHERE excluded.n >= check_day.n''',
                [offset_seconds, datetime.datetime(1970, 1, 1)])

    def prune(self, now, raw_days, day_days):
        n = naive(now)
        with self.lock:
            con = self._open()
            con.execute('DELETE FROM check_result WHERE t < ?', [n - datetime.timedelta(days=raw_days)])
            con.execute('DELETE FROM check_day WHERE day < ?', [(n - datetime.timedelta(days=day_days)).date()])
            con.execute('DELETE FROM check_outage WHERE ended < ?', [n - datetime.timedelta(days=day_days)])

    # reading
    def state(self, eid, place):
        rows = self._rows(f"SELECT {', '.join(STATE)} FROM check_state WHERE eid = ? AND place = ?", [eid, place])
        return rows[0] if rows else None

    def states(self):
        """-> {(eid, place): state}"""
        return {(r['eid'], r['place']): r for r in self._rows('SELECT * FROM check_state')}

    def certs(self):
        """-> {eid: [cert]}"""
        out = {}
        for r in self._rows('SELECT * FROM check_cert'): out.setdefault(r['eid'], []).append(r)
        return out

    def days(self, since, now, offset_seconds):
        """-> {eid: {place: {day: (checks, good, slow)}}} from the day `since` on."""
        sql = f'''SELECT eid, place, day, arg_max(ok_n, n) AS ok_n, arg_max(slow_n, n) AS slow_n, max(n) AS n FROM (
            SELECT eid, place, day, n, ok_n, slow_n FROM check_day UNION ALL SELECT eid, place, day, n, ok_n, slow_n FROM ({_PER_DAY}))
            WHERE day >= ? GROUP BY eid, place, day'''
        out = {}
        for r in self._rows(sql, [offset_seconds, naive(now) - RECENT, since]):
            out.setdefault(r['eid'], {}).setdefault(r['place'], {})[r['day']] = (r['n'], r['ok_n'], r['slow_n'])
        return out

    def outages(self, since, eid=None):
        """Outages that were open at some time after `since`, oldest first."""
        return self._rows('SELECT * FROM check_outage WHERE (ended IS NULL OR ended >= ?)' + (' AND eid = ?' if eid else '') + ' ORDER BY started',
                          [naive(since), *([eid] if eid else [])])

    def series(self, eid, since, step_seconds):
        """Average answer time of the good checks per place and time step -> [dict(place, bucket (number of steps after `since`), ms, n)]."""
        return self._rows('''SELECT place, CAST(floor((epoch(t) - epoch(?::TIMESTAMP)) / ?) AS BIGINT) AS bucket,
            CAST(round(avg(ms) FILTER (WHERE ok)) AS INTEGER) AS ms, count(*) AS n FROM check_result WHERE eid = ? AND t >= ? GROUP BY ALL''',
            [naive(since), step_seconds, eid, naive(since)])
