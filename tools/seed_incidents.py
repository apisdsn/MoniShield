"""Sample incidents for the Incidents page, for the browser smoke test and for screenshots.

    seed(app)      the app of monishield.interfaces.api.app.create_app, after tools/seed_metrics.seed(app) and tools/seed_endpoints.seed(app): five open incidents (three new,
                   two acknowledged) and four resolved ones with notes, with times counted back from now.

The keys are those the server checks use, so a check that runs while the page is open finds the same incidents. Used by
tools/smoke_server.py (run in-process, nothing is sent). The names are made up.
"""
import datetime

MIN = datetime.timedelta(minutes=1)
RINA, BUDI = dict(username='Rina'), dict(username='Budi')


def seed(app):
    book, cols = app.state.incidents, {c['name']: c['id'] for c in app.state.collectors.list()}
    ends = {e['name']: e['id'] for e in app.state.endpoints.definitions()}
    pay, web = ends['Payments'], ends['Website']
    now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
    ago = lambda **kw: now - datetime.timedelta(**kw)   # noqa: E731

    def opened(kind, key, params, at, n=None):
        book.report(key, kind, params, n=n, now=at)
        return next(i['id'] for i in book.overview(now=now)['items'] if i['kind'] == kind and i['opened_at'] == at.replace(microsecond=0).isoformat() + 'Z')

    # resolved within the last week, each with what helped
    for kind, key, params, start, minutes, who, note in (
            ('endpoint_down', f'endpoint_down:{pay}', dict(endpoint_id=pay, name='Payments', address='http://payments.internal:8080/health', places=['monishield-docker'], reason='timeout'),
             ago(days=6, hours=3), 22, RINA, 'Restarting the payment-api container.'),
            ('metric_unusual', f"metric_unusual:{cols.get('monishield-docker')}:docker-host-01::mem_used", dict(collector='monishield-docker', host='docker-host-01', ctr='', name='mem_used', current=7.4e9, low=4.1e9, high=5.6e9),
             ago(days=4, hours=7), 110, BUDI, 'A report job held the memory; it ended by itself.'),
            ('collector_offline', f"collector_offline:{cols.get('win-erp')}", dict(collector='win-erp', since=ago(days=2, hours=5).isoformat(timespec='seconds') + 'Z'),
             ago(days=2, hours=5), 38, RINA, 'Windows Update had restarted the server; the service is now set to start automatically.'),
            ('sync_failed', 'sync_failed', dict(errors=1, folders=[], message='Could not connect to the endpoint URL'), ago(days=1, hours=9), 12, BUDI, 'The access key had expired; a new one is saved.')):
        iid = opened(kind, key, params, start)
        book.acknowledge(iid, who, now=start + 4 * MIN)
        book.resolve(iid, who, note=note, now=start + minutes * MIN)
        book.clear(key, now=start + minutes * MIN)

    # acknowledged
    iid = opened('disk_full', f"disk_full:{cols.get('db-01')}:db-01:/", dict(collector='db-01', host='db-01', mount='/', pct=93), ago(hours=16, minutes=20))
    book.acknowledge(iid, RINA, now=ago(hours=15))
    book.note(iid, RINA, 'Old database dumps are being moved to object storage.', now=ago(hours=14, minutes=50))
    iid = opened('spike', 'spike:svc:auth-service@s3', dict(folder='2026-01-02', service='auth-service', value=412, average=98, days=7), ago(hours=6, minutes=30))
    book.sent(['spike:svc:auth-service@s3'], ['telegram'], now=ago(hours=6, minutes=29))
    book.acknowledge(iid, BUDI, now=ago(hours=6))
    book.note(iid, BUDI, 'Errors started with the release of this morning.', now=ago(hours=5, minutes=50))

    # new
    opened('cert_expiring', f'cert_expiring:{web}', dict(endpoint_id=web, name='Website', address='https://www.example.com/', days=2,
                                                  expires_at=(now + datetime.timedelta(days=2, hours=5)).isoformat(timespec='seconds') + 'Z'), ago(hours=5, minutes=30))
    opened('critical', 'critical@s3', dict(folder='2026-01-02', requests=37, ips=4, categories=['Path Traversal', 'SQL Injection']), ago(hours=1, minutes=50))
    book.sent(['critical@s3'], ['telegram', 'email'], now=ago(hours=1, minutes=49))
    down = dict(endpoint_id=pay, name='Payments', address='http://payments.internal:8080/health', places=['monishield-docker'], reason='refused',
                last_ok_at=ago(minutes=29).isoformat(timespec='seconds') + 'Z', last_ok_ms=48)
    book.report(f'endpoint_down:{pay}', 'endpoint_down', down, n=2, now=ago(minutes=28))
    book.sent([f'endpoint_down:{pay}'], ['telegram', 'email'], now=ago(minutes=27))
    for n in range(3, 29): book.report(f'endpoint_down:{pay}', 'endpoint_down', down, n=n, now=ago(minutes=30 - n))
