"""Incidents (stage 70): the pure rules, the service on the account database, what feeds it (notifications, ingest, server checks,
backup) and the API."""
import dataclasses, datetime, json, types

import pytest
from fastapi.testclient import TestClient

from monishield.application import alert_service, incident_service
from monishield.application.backup_service import BackupService
from monishield.domain import alerts, incidents
from monishield.domain.errors import Fail
from monishield.infrastructure import auth as authmod, config, incident_store
from test_alerts_servers import COLLECTOR, CTR, HOST, MOUNT, Ctx as ServerCtx
from test_api import X, as_user, cfg, client, error_code, make_user, sign_in, admin   # noqa: F401  (fixtures and helpers of the API tests)

T0 = datetime.datetime(2026, 12, 30, 10, 0)
MIN, HOUR, DAY = datetime.timedelta(minutes=1), datetime.timedelta(hours=1), datetime.timedelta(days=1)
RINA, BUDI = dict(username='rina'), dict(username='budi')
IPS = ('203.0.113.9', '198.51.100.23', '2001:db8::7')


# Pure rules
def test_severity_and_stored_parameters():
    sev = incidents.severity
    assert sev('disk_full', dict(pct=95)) == 'critical' and sev('disk_full', dict(pct=94.9)) == 'warning' and sev('disk_full', {}) == 'warning'
    assert sev('cert_expiring', dict(days=3)) == 'critical' and sev('cert_expiring', dict(days=4)) == 'warning'
    assert [sev(k, {}) for k in ('critical', 'ingest_failed', 'backup_failed', 'collector_offline', 'endpoint_down')] == ['critical'] * 5
    assert [sev(k, {}) for k in ('spike', 'sync_failed', 'folder_missing', 'metric_unusual')] == ['warning'] * 4
    out = incidents.clean('critical', dict(folder='2026-12-30', requests=37, ips=4, categories=[f'x {IPS[0]}'], ip_list=list(IPS), source_ip=IPS[1]))
    assert out == dict(folder='2026-12-30', requests=37, ips=4, categories=['x [IP]'])
    assert incidents.clean('ingest_failed', dict(failed=1, error=f'bad line from {IPS[2]} ' + 'x' * 900))['error'].startswith('bad line from [IP] ')
    assert incidents.clean('endpoint_down', dict(address='http://192.0.2.10/health', reason=f'refused by {IPS[0]}')) == dict(address='http://192.0.2.10/health', reason='refused by [IP]')
    assert incidents.source_of('spike', 'spike:svc:auth-service@kafka') == 'kafka' and incidents.source_of('disk_full', 'disk_full:1:h:/a@b') == ''


def test_decide_count_and_moves():
    d = incidents.decide
    assert d(None, False, None, T0) == 'new' and d('new', True, None, T0) == d('acknowledged', False, None, T0) == 'update'
    assert d('resolved', False, T0, T0 + 59 * MIN) == 'reopen' and d('resolved', False, T0, T0 + HOUR) == 'new'
    assert d('resolved', True, T0, T0 + 23 * HOUR) == 'stay' and d('resolved', True, T0, T0 + DAY) == 'new'
    c = incidents.count_after
    assert c(3, None, {}, {}, False) == 4 and c(3, 28, {}, {}, True) == 28
    assert c(3, None, dict(folder='a'), dict(folder='a'), True) == 3 and c(3, None, dict(folder='a'), dict(folder='b'), True) == 4
    assert incidents.move('acknowledge', 'new') == 'acknowledged' and incidents.move('reopen', 'resolved') == 'new'
    for action, state in (('acknowledge', 'acknowledged'), ('acknowledge', 'resolved'), ('resolve', 'resolved'), ('reopen', 'new')):
        with pytest.raises(Fail) as e: incidents.move(action, state)
        assert e.value.status == 409


def test_note_and_median():
    assert incidents.check_note('  restarted it  ') == 'restarted it' and len(incidents.check_note('x' * 500)) == 500
    for bad in ('', '   ', 'x' * 501, 'a\x00b', 'a\nb', 'a\u202eb', None):
        with pytest.raises(Fail): incidents.check_note(bad)
    assert incidents.median_minutes([]) is None
    assert incidents.median_minutes([(T0, T0 + 10 * MIN), (T0, T0 + 30 * MIN), (T0, T0 + 500 * MIN)]) == 30
    assert incidents.median_minutes([(T0, T0 + 10 * MIN), (T0, T0 + 20 * MIN)]) == 15


def test_folder_items_follow_the_switched_on_events():
    on = alerts.load(dataclasses.replace(config.Config(), alert_events='spike,critical'))
    facts = dict(kpi=dict(kpi=dict(errors=900, attack_ips=4), atk_req=0, crit_req=37, svc={'auth-service': (412, 0)}),
                 base=dict(kpi=dict(errors=100), atk_req=0, svc={'auth-service': 98}, n_all=7, n_nginx=7), ngx_keys=('n5xx',), crit_cats=['path'])
    out = incidents.folder_items(on, '2026-12-30', facts, 'kafka')
    assert sorted(out['spike']) == ['spike:errors@kafka', 'spike:svc:auth-service@kafka'] and list(out['critical']) == ['critical@kafka']
    assert out['spike']['spike:svc:auth-service@kafka'] == dict(folder='2026-12-30', service='auth-service', value=412, average=98, days=7)
    assert incidents.folder_items(alerts.load(dataclasses.replace(config.Config(), alert_events='spike')), 'f', facts, 's3').keys() == {'spike'}
    assert [e for e, *_ in alerts.folder_events(on, '2026-12-30', facts)] == ['spike', 'critical']


# The service
def make_book(auth):
    ctx = types.SimpleNamespace(auth=auth)
    ctx.incident_store = incident_store.IncidentStore(ctx)
    ctx.incidents = incident_service.IncidentService(ctx)
    return ctx.incidents


@pytest.fixture
def book(auth_url):
    auth = authmod.Auth(auth_url)
    yield make_book(auth)
    auth.close()


def rows(book, state='open', now=T0): return book.overview(state, now=now)['items']
def actions(book, iid): return [e['action'] for e in book.detail(iid)['events']][::-1]


def down(book, now, n, **over):
    book.report('endpoint_down:7', 'endpoint_down', dict(endpoint_id=7, name='Payments', address='http://payments.internal:8080/health', fails=n, **over), n=n, now=now)


def test_repeats_are_one_incident_with_one_repeat_line(book):
    down(book, T0, 2)
    book.sent(['endpoint_down:7'], ['telegram', 'email'], now=T0 + MIN)
    for i in range(3, 29): down(book, T0 + i * MIN, i)
    (one,) = rows(book)
    assert (one['state'], one['severity'], one['count'], one['present']) == ('new', 'critical', 28, True) and one['opened_at'] == '2026-12-30T10:00:00Z'
    assert actions(book, one['id']) == ['opened', 'sent', 'again']
    assert book.detail(one['id'])['events'][0]['detail'] == dict(count=28) and book.new_count() == 1
    book.report('cert_expiring:7', 'cert_expiring', dict(endpoint_id=7, name='Website', days=2), now=T0)
    assert {i['kind']: i['severity'] for i in rows(book)} == dict(endpoint_down='critical', cert_expiring='critical')


def test_the_full_set_of_endpoints_carries_the_failed_checks(book):
    for fails in (2, 3, 9): book.sync('endpoint_down', {'endpoint_down:7': dict(endpoint_id=7, name='Payments', fails=fails)}, now=T0 + fails * MIN)
    assert rows(book)[0]['count'] == 9
    book.sync('endpoint_down', {}, now=T0 + HOUR)
    assert rows(book) == []


def test_reopened_by_a_person_waits_for_a_person(book):
    """A person reopens an incident whose problem is gone: the next round must not resolve it again on its own."""
    key = 'disk_full:1:db-01:/'
    book.sync('disk_full', {key: dict(host='db-01', mount='/', pct=93)}, now=T0)
    book.sync('disk_full', {}, now=T0 + MIN)
    iid = book.overview('resolved', now=T0 + 2 * MIN)['items'][0]['id']
    book.reopen(iid, RINA, now=T0 + 2 * MIN)
    book.sync('disk_full', {}, now=T0 + 7 * MIN); book.clear(key, now=T0 + 8 * MIN)
    assert book.detail(iid)['state'] == 'new'
    book.sync('disk_full', {key: dict(host='db-01', mount='/', pct=94)}, now=T0 + 12 * MIN)   # it came back: from here it may clear by itself
    book.sync('disk_full', {}, now=T0 + 17 * MIN)
    assert book.detail(iid)['state'] == 'resolved'


def test_clear_reopen_and_a_new_one_after_an_hour(book):
    down(book, T0, 2)
    book.clear('endpoint_down:7', now=T0 + 10 * MIN)
    (r,) = rows(book, 'resolved')
    assert r['resolved_by'] is None and not r['present'] and actions(book, r['id']) == ['opened', 'resolved']
    down(book, T0 + 69 * MIN, 2)                                        # back within the hour: the same one
    (again,) = rows(book)
    assert (again['id'], again['state'], again['reopened']) == (r['id'], 'new', 1) and actions(book, r['id'])[-1] == 'reopened'
    book.clear('endpoint_down:7', now=T0 + 70 * MIN)
    down(book, T0 + 130 * MIN, 2)
    assert rows(book)[0]['id'] != r['id']


def test_resolved_by_a_person_stays_until_it_clears_or_a_day_passes(book):
    down(book, T0, 2)
    iid = rows(book)[0]['id']
    book.resolve(iid, RINA, note='restarted the container', now=T0 + 5 * MIN)
    down(book, T0 + 2 * HOUR, 100)
    assert rows(book) == [] and rows(book, 'resolved', T0 + 2 * HOUR)[0]['handler'] == 'rina'
    down(book, T0 + 25 * HOUR, 1500)                                   # a day later still down: a new incident
    (new,) = rows(book, now=T0 + 25 * HOUR)
    assert new['id'] != iid
    assert book.detail(new['id'])['last']['note'] == 'restarted the container'   # what helped last time
    # and after it cleared, the old resolved one is not reopened by a late return
    book.resolve(new['id'], BUDI, now=T0 + 25 * HOUR)
    book.clear('endpoint_down:7', now=T0 + 26 * HOUR)
    down(book, T0 + 30 * HOUR, 2)
    assert rows(book, now=T0 + 30 * HOUR)[0]['id'] not in (iid, new['id'])


def test_sync_counts_new_log_days_only_and_keeps_what_cannot_be_judged(book):
    item = dict(folder='2026-12-30', requests=5, ips=1, categories=[])
    for minute in (0, 1, 2): book.sync('critical', {'critical@s3': item}, source='s3', now=T0 + minute * MIN)
    book.sync('critical', {'critical@kafka': item}, source='kafka', now=T0 + 3 * MIN)   # another source clears nothing of S3
    assert sorted((i['source'], i['count']) for i in rows(book)) == [('kafka', 1), ('s3', 1)]
    book.sync('critical', {'critical@s3': dict(item, folder='2026-12-31')}, source='s3', now=T0 + DAY)
    s3 = next(i for i in rows(book) if i['source'] == 's3')
    assert s3['count'] == 2 and actions(book, s3['id']) == ['opened', 'again']
    book.sync('critical', {}, source='s3', keep=lambda key: key == 'critical@s3', now=T0 + DAY)
    assert len(rows(book)) == 2
    book.sync('critical', {}, source='s3', now=T0 + DAY)
    assert [i['source'] for i in rows(book)] == ['kafka']


def test_the_awaited_folder(book):
    book.sync('folder_missing', {'folder_missing': dict(folder='2026-12-30', newest='2026-12-29')}, now=T0)
    book.clear('folder_missing', upto='2026-12-29', now=T0)
    assert len(rows(book)) == 1
    book.clear('folder_missing', upto='2026-12-30', now=T0)
    assert rows(book) == []


def test_people_moves_notes_and_counts(book):
    down(book, T0, 2)
    iid = rows(book)[0]['id']
    assert book.acknowledge(iid, RINA, now=T0 + MIN)['handler'] == 'rina'
    for again in (lambda: book.acknowledge(iid, BUDI), lambda: book.reopen(iid, BUDI)):   # the second person is too late
        with pytest.raises(Fail) as e: again()
        assert e.value.status == 409
    book.note(iid, BUDI, ' looking at the release ', now=T0 + 2 * MIN)
    done = book.resolve(iid, BUDI, now=T0 + 30 * MIN)
    assert (done['state'], done['handler'], done['resolved_by']) == ('resolved', 'rina', 'budi')
    assert [e['action'] for e in done['events']] == ['resolved', 'note', 'acknowledged', 'opened'] and done['events'][1]['detail'] == dict(note='looking at the release')
    o = book.overview('resolved', now=T0 + HOUR)
    assert o['counts'] == dict(new=0, acknowledged=0, resolved=1) and o['median_minutes'] == 30
    o = book.overview('resolved', now=T0 + 8 * DAY)
    assert o['items'] == [] and o['median_minutes'] is None and o['counts']['resolved'] == 0
    back = book.reopen(iid, RINA, now=T0 + HOUR)
    assert (back['state'], back['handler'], back['resolved_at'], back['reopened']) == ('new', None, None, 1)
    for bad in (999, 0):
        with pytest.raises(Fail) as e: book.detail(bad)
        assert e.value.status == 404
    with pytest.raises(Fail): book.overview('closed')


def test_only_one_open_incident_per_key(book):
    down(book, T0, 2)
    old = rows(book)[0]['id']
    book.clear('endpoint_down:7', now=T0)
    down(book, T0 + 2 * HOUR, 2)
    with pytest.raises(Fail) as e: book.reopen(old, RINA)
    assert e.value.status == 409


def test_housekeeping_and_the_event_limit(book, monkeypatch):
    monkeypatch.setattr(incidents, 'MAX_EVENTS', 5)
    down(book, T0, 2)
    iid = rows(book)[0]['id']
    for i in range(9): book.note(iid, RINA, f'note {i}', now=T0 + i * MIN)
    ev = book.detail(iid)['events']
    assert len(ev) == 5 and ev[-1]['action'] == 'opened' and ev[0]['detail'] == dict(note='note 8')
    book.clear('endpoint_down:7', now=T0)
    assert book.prune(now=T0 + 364 * DAY) == 0 and book.prune(now=T0 + 366 * DAY) == 1
    with pytest.raises(Fail): book.detail(iid)


def test_no_ip_address_anywhere(book):
    for kind, params in (('critical', dict(folder='f', requests=1, ips=2, categories=[IPS[0]], addresses=list(IPS))),
                         ('ingest_failed', dict(failed=1, error=f'line from {IPS[1]} and {IPS[2]}')), ('spike', dict(service=IPS[0], value=1, average=1, client=IPS[1]))):
        book.report(f'{kind}@s3', kind, params, now=T0)
        book.report(f'{kind}@s3', kind, params, now=T0 + MIN)
    book.sent(['critical@s3'], ['email'], now=T0)
    out = json.dumps([book.overview(now=T0), [book.detail(i['id']) for i in rows(book)]])
    assert not any(ip in out for ip in IPS) and '[IP]' in out


def test_recording_never_raises(auth_url):
    broken = incident_service.IncidentService(types.SimpleNamespace(incident_store=None, auth=None))
    broken.report('a', 'backup_failed', {}); broken.clear('a'); broken.sync('disk_full', {}); broken.sent(['a'], ['email']); assert broken.prune() is None


# What feeds it
class Server(ServerCtx):
    """The fake context of the server notification tests, with a real incident book."""
    def __init__(self, auth, channels=True, **kw):
        super().__init__(**kw)
        self.book = make_book(auth)
        self.incidents = self.book
        if not channels: self.cfg = dataclasses.replace(self.cfg, alert_discord=False)


@pytest.fixture
def accounts_db(auth_url):
    auth = authmod.Auth(auth_url)
    yield auth
    auth.close()


def test_server_problems_are_recorded_without_any_channel(accounts_db):
    ctx = Server(accounts_db, channels=False)
    ctx.watched = dict(unusual=[(1, HOST, CTR, 'cpu')], disk_full=[(1, HOST, MOUNT)], disk_pct={(1, HOST, MOUNT): 96.0}, unusual_values={(1, HOST, CTR, 'cpu'): dict(current=90, low=5, high=20)})
    ctx.col[:] = [dict(id=1, name=COLLECTOR, status='online'), dict(id=2, name='second', status='offline', last_seen='2026-12-30 09:00:00')]
    n = alert_service.Notifier(ctx)
    assert n.check_servers() == [] and ctx.sent == []
    got = {i['kind']: i for i in ctx.book.overview()['items']}
    assert set(got) == {'collector_offline', 'disk_full', 'metric_unusual'}
    assert got['disk_full']['severity'] == 'critical' and got['disk_full']['params'] == dict(collector=COLLECTOR, host=HOST, mount=MOUNT, pct=96.0)
    assert got['metric_unusual']['params']['current'] == 90 and got['collector_offline']['params']['since'] == '2026-12-30T09:00:00Z'
    ctx.watched = dict(unusual=[], disk_full=[])
    ctx.col[:] = [dict(id=1, name=COLLECTOR, status='offline'), dict(id=2, name='second', status='late')]
    n.check_servers()   # collector 1 sends nothing now: its disk is not judged; Late is not back
    assert sorted((i['kind'], i['params'].get('collector')) for i in ctx.book.overview()['items']) == [
        ('collector_offline', COLLECTOR), ('collector_offline', 'second'), ('disk_full', COLLECTOR), ('metric_unusual', COLLECTOR)]
    ctx.col[:] = [dict(id=1, name=COLLECTOR, status='online'), dict(id=2, name='second', status='online')]
    ctx.metrics = types.SimpleNamespace(watch=lambda cols, now: 1 / 0)
    n.check_servers()   # the metrics file cannot be read: disks and values stay as they are
    assert sorted(i['kind'] for i in ctx.book.overview()['items']) == ['disk_full', 'metric_unusual']


def test_server_messages_are_noted_and_a_broken_book_changes_nothing(accounts_db):
    ctx = Server(accounts_db)
    ctx.watched = dict(unusual=[], disk_full=[(1, HOST, MOUNT)])
    assert sorted(e for e, _ in alert_service.Notifier(ctx).check_servers()) == ['collector_offline', 'disk_full']
    for item in ctx.book.overview()['items']:
        assert ctx.book.detail(item['id'])['events'][0] == dict(at=ctx.book.detail(item['id'])['events'][0]['at'], who=None, action='sent', detail=dict(channels=['discord']))
    for title, text in ctx.sent: assert HOST not in title + text and COLLECTOR not in title + text   # names stay out of messages
    plain = ServerCtx()
    plain.watched = ctx.watched
    plain.incidents = types.SimpleNamespace(sync=lambda *a, **k: 1 / 0, sent=lambda *a, **k: 1 / 0)
    assert sorted(e for e, _ in alert_service.Notifier(plain).check_servers()) == ['collector_offline', 'disk_full'] and len(plain.sent) == 2


def warehouse(crit=37, newest='2026-12-30'):
    facts = dict(kpi=dict(kpi=dict(attack_ips=4, errors=5), atk_req=0, crit_req=crit, svc={}), base=dict(kpi=dict(errors=5), atk_req=0, svc={}, n_all=7, n_nginx=7),
                 ngx_keys=(), crit_cats=['path'])
    return types.SimpleNamespace(folder_facts=lambda f, crs: facts, newest_folder=lambda: newest)


def ingest_ctx(auth, channels, **events):
    ctx = Server(auth, channels=channels, **events)
    ctx.warehouse, ctx.source = warehouse(), 's3'
    return ctx


@pytest.mark.parametrize('channels', [False, True])
def test_ingest_records_with_and_without_a_channel(accounts_db, channels):
    ctx = ingest_ctx(accounts_db, channels, tmp_events='critical,spike,ingest_failed')
    n = alert_service.Notifier(ctx)
    n.daily_report = lambda **k: None
    good = dict(run_id=1, files_failed=0, folders_changed=['2026-12-30'])
    n._after_ingest(dict(good, files_failed=2), None, ctx)
    got = {i['kind']: i for i in ctx.book.overview()['items']}
    assert set(got) == {'critical', 'ingest_failed'} and got['critical']['params']['requests'] == 37 and got['critical']['source'] == 's3'
    assert len(ctx.sent) == (2 if channels else 0)
    assert ('sent' in [e['action'] for e in ctx.book.detail(got['critical']['id'])['events']]) is channels
    ctx.warehouse = warehouse(crit=0)
    n._after_ingest(good, None, ctx)   # a good ingest without attacks in the newest folder: both are over
    assert ctx.book.overview()['items'] == []


def test_ingest_goes_on_when_recording_fails(accounts_db):
    ctx = ingest_ctx(accounts_db, True, tmp_events='critical,ingest_failed')
    ctx.incidents = types.SimpleNamespace(report=lambda *a, **k: 1 / 0, sync=lambda *a, **k: 1 / 0, clear=lambda *a, **k: 1 / 0, sent=lambda *a, **k: 1 / 0)
    n = alert_service.Notifier(ctx)
    n.daily_report = lambda **k: None
    n._after_ingest(dict(run_id=1, files_failed=1, folders_changed=['2026-12-30']), None, ctx)
    assert len(ctx.sent) == 2


def test_sync_missing_folder_and_backup(accounts_db):
    ctx = Server(accounts_db, channels=False, tmp_events='sync_failed,folder_missing,backup_failed')
    ctx.warehouse = warehouse(newest='2026-12-28')
    n = alert_service.Notifier(ctx)
    n._after_sync(dict(at='x', errors=[dict(code='c', where='s3://b/', message=f'timeout from {IPS[0]}')], failed=['2026-12-30']))
    at = datetime.datetime(2026, 12, 30, 12, 0, tzinfo=datetime.timezone.utc)
    assert n.check_missing(at) is None and n.check_missing(at) is None
    BackupService(ctx)._notify('2026-12-30', 'OSError: disk full')
    got = {i['kind']: i for i in ctx.book.overview()['items']}
    assert set(got) == {'sync_failed', 'folder_missing', 'backup_failed'} and got['folder_missing']['count'] == 1
    assert got['sync_failed']['params']['message'] == 'timeout from [IP]'
    n._after_sync(dict(at='y', errors=[], failed=[]))
    ctx.warehouse = warehouse(newest='2026-12-30')
    n.check_missing(at)
    BackupService(ctx)._incident(lambda cfg, book: book.clear('backup_failed'))
    assert ctx.book.overview()['items'] == []
    # an event that is off records nothing
    off = Server(accounts_db, channels=False, tmp_events='spike')
    off.warehouse = warehouse()
    alert_service.Notifier(off)._after_sync(dict(at='z', errors=[dict(message='x')], failed=[]))
    BackupService(off)._notify('2026-12-30', 'x')
    assert off.book.overview()['items'] == []


# API
def test_api_roles_and_flow(client):
    assert client.get('/api/v1/incidents').status_code == 401 and client.get('/api/v1/incidents/count').status_code == 401
    assert client.post('/api/v1/incidents/1/acknowledge', headers=X).status_code == 401
    admin(client)
    make_user(client)
    user = as_user(client, 'rina', 'rina-initial-password-123')
    assert user.get('/api/v1/incidents').json()['items'] == [] and user.get('/api/v1/incidents/count').json() == dict(new=0)
    book = client.app.state.incidents
    book.report('endpoint_down:1', 'endpoint_down', dict(endpoint_id=1, name='Payments', fails=2), n=2)
    (item,) = user.get('/api/v1/incidents').json()['items']
    base = f"/api/v1/incidents/{item['id']}"
    r = user.post(f'{base}/acknowledge')   # CSRF
    assert (r.status_code, error_code(r)) == (403, 'csrf')
    assert user.post(f'{base}/acknowledge', headers=X).json()['handler'] == 'Rina'   # people by display name
    assert error_code(user.post(f'{base}/acknowledge', headers=X)) == 'incident_state'
    for bad in ('', 'x' * 501, 'a\x07b'): assert error_code(user.post(f'{base}/note', json=dict(note=bad), headers=X)) == 'invalid_note'
    assert user.post(f'{base}/note', json=dict(note='<b>checked</b>'), headers=X).json()['events'][0]['detail'] == dict(note='<b>checked</b>')
    done = user.post(f'{base}/resolve', json=dict(note='restarted'), headers=X).json()
    assert done['resolved_by'] == 'Rina' and done['events'][0]['detail'] == dict(note='restarted')
    assert user.post(f'{base}/reopen', headers=X).json()['state'] == 'new'
    assert user.get('/api/v1/incidents/999').status_code == 404 and user.get('/api/v1/incidents?state=x').status_code == 400
    assert user.get('/api/v1/incidents?state=resolved').json()['counts'] == dict(new=1, acknowledged=0, resolved=0)
    assert client.app.state.auth.audit_list(10)[1][0]['action'] == 'incident.reopen'
    must = TestClient(client.app)
    make_user(client, 'budi')
    sign_in(must, 'budi', 'rina-initial-password-123')
    assert error_code(must.get('/api/v1/incidents/count')) == 'must_change_password'


def test_the_badge_request_does_not_keep_a_session_alive(client):
    admin(client)
    auth = client.app.state.auth
    old = authmod.now() - datetime.timedelta(minutes=5)
    def seen(value=None):
        with auth._tx() as s:
            row = s.query(authmod.Session).one()
            if value: row.last_seen_at = value
            return row.last_seen_at
    seen(old)
    assert client.get('/api/v1/incidents/count').status_code == 200 and seen() == old
    assert client.get('/api/v1/incidents').status_code == 200 and seen() > old
