"""Sample endpoints for the Endpoints page, for the browser smoke test and for screenshots.

    seed(app)      after seed_metrics.seed: seven endpoints with 30 days of history, an open outage, past outages, a certificate
                   that expires in 2 days and one in 9.

Used by tools/smoke_server.py. Nothing is opened over the network: the scheduler is stopped and the checker replaced, so Check Now
and Test Now answer from here. The addresses are made up. The states carry a time in the future, so that the rows do not turn
"Waiting" during a long test run.
"""
import datetime, math

UTC = datetime.timezone.utc
# name, address, collector only, certificate days (None = http), answer time here and at the collector, uptime problems {days ago: kind},
# past outages [(days ago, hour, minute, lasted minutes, reason, code)]
ENDPOINTS = [
    ('Payments', 'http://payments.internal:8080/health', True, None, None, 44, {0: 'err', 17: 'err', 18: 'warn'},
     [(20, 2, 10, 192, 'status', 503), (21, 23, 41, 9, 'timeout', None)]),
    ('Reports', 'https://reports.example.com/', False, 61, 1500, 1920, {0: 'warn', 1: 'warn', 9: 'warn'}, [(12, 7, 15, 6, 'timeout', None)]),
    ('Website', 'https://www.example.com/', False, 2, 130, 170, {}, []),
    ('Sign-In', 'https://auth.example.com/login', False, 9, 240, 280, {}, []),
    ('App', 'https://app.example.com/', False, 61, 182, 220, {12: 'warn'}, [(15, 11, 2, 4, 'status', 502)]),
    ('Public API', 'https://api.example.com/health', False, 61, 95, 120, {24: 'warn', 7: 'warn'}, [(10, 16, 20, 12, 'status', 503), (27, 1, 5, 8, 'status', 503)]),
    ('Status Page', 'https://status.example.com/', False, 61, 88, 110, {}, []),
]


class Checker:
    """Answers every address at once, without the network."""
    def check(self, url, expect_status, must_contain, allow_loopback=False):
        cert = dict(expires_at=datetime.datetime.now(UTC) + datetime.timedelta(days=61, hours=1), issuer="Let's Encrypt", name_ok=True, problem=None)
        return dict(ok=True, ms=182, code=expect_status, reason=None, cert=cert if url.startswith('https:') else None)


def seed(app):
    st = app.state
    st.endpoints.stop()
    st.checker = Checker()
    admin = {'username': 'admin'}
    collector = next(c['id'] for c in st.collectors.list() if c['name'] == 'monishield-docker')
    now = datetime.datetime.now(UTC).replace(tzinfo=None, microsecond=0)
    later = now + datetime.timedelta(days=1)
    today = datetime.datetime.now(UTC).date()
    for n, (name, url, remote, cert_days, here, there, problems, outages) in enumerate(ENDPOINTS):
        places = [collector] if remote else ['monishield', collector]
        eid = st.endpoints.create(dict(name=name, url=url, places=places, interval_min=1, alert_after=2), admin)['id']
        numbers = [collector] if remote else [0, collector]
        down = name == 'Payments'
        raw, days = [], []
        for place in numbers:
            ms = here if place == 0 else there
            for i in range(288):
                t = now - datetime.timedelta(minutes=5 * (287 - i))
                failed = down and i >= 282
                value = None if failed else int(ms * (1 + 0.14 * math.sin((i + 3 * n + place) / 4.1) + 0.07 * math.cos((i * 3 + n) / 2.3)))
                raw.append([eid, place, t, not failed, value, None if failed else 200, 'refused' if failed else None])
            for back in range(30):
                kind = problems.get(back)
                good = 1440 - (29 if kind == 'err' and back == 0 else 200 if kind == 'err' else 0) - (1 if kind == 'warn' and name != 'Reports' else 0)
                days.append([eid, place, today - datetime.timedelta(days=back), 1440, good, 300 if kind == 'warn' and name == 'Reports' else 0, good * ms])
        with st.checks.lock:
            con = st.checks._open()
            con.executemany('INSERT INTO check_result VALUES (?, ?, ?, ?, ?, ?, ?)', raw)
            # more checks than the last 24 hours of samples: the day rows win when the page reads
            con.executemany('INSERT INTO check_day VALUES (?, ?, ?, ?, ?, ?, ?)', days)
            for place in numbers:
                ms = here if place == 0 else there
                since = now - datetime.timedelta(minutes=28) if down else None
                con.execute('INSERT INTO check_state VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                            [eid, place, later, not down, None if down else ms, None if down else 200, 'refused' if down else None, 28 if down else 0, since,
                             since or now, 38 if down else ms, since])
                if down: con.execute('INSERT INTO check_outage VALUES (?, ?, ?, NULL, ?, NULL)', [eid, place, since, 'refused'])
                for back, hour, minute, lasted, reason, code in outages:
                    start = datetime.datetime.combine(today - datetime.timedelta(days=back), datetime.time(hour, minute)) - datetime.timedelta(hours=7)
                    con.execute('INSERT INTO check_outage VALUES (?, ?, ?, ?, ?, ?)', [eid, place, start, start + datetime.timedelta(minutes=lasted), reason, code])
        for place in numbers:
            if cert_days is not None:
                st.checks.set_cert(eid, place, dict(expires_at=datetime.datetime.now(UTC) + datetime.timedelta(days=cert_days, hours=20), issuer="Let's Encrypt", name_ok=True, problem=None), datetime.datetime.now(UTC))
    st.endpoints.downloaded(collector, st.endpoints.checks_for(collector))   # it has the configuration with these checks
