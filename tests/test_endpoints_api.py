"""Endpoints & SSL through the application (docs/14-endpoints.md): the account table, the service and its scheduler, the API with its
roles, the results of a collector and the notifications. The checker is replaced: nothing here leaves the machine."""
import dataclasses, datetime, json, os, time

import pytest
from fastapi.testclient import TestClient

from monishield.application import alert_service
from monishield.domain import accounts, alerts, collector_config
from monishield.domain.errors import Fail
from monishield.interfaces.api import app as appmod
from test_api import X, admin, as_user, cfg, error_code, make_user   # noqa: F401  (fixtures and helpers of the API tests)
from test_collectors import add, enroll

FIX = os.path.join(os.path.dirname(__file__), 'fixtures')
URL = '/api/v1/endpoints'
UTC = datetime.timezone.utc


class Checker:
    """Answers what a test sets per address; no network."""
    def __init__(self): self.answers, self.calls = {}, []

    def check(self, url, expect_status, must_contain, allow_loopback=False):
        self.calls.append((url, expect_status, must_contain, allow_loopback))
        r = dict(ok=True, ms=100, code=expect_status, reason=None, cert=None)
        if url.startswith('https:'): r['cert'] = dict(expires_at=datetime.datetime.now(UTC) + datetime.timedelta(days=61, hours=1), issuer='Example CA', name_ok=True, problem=None)
        return dict(r, **self.answers.get(url, {}))


DOWN = dict(ok=False, ms=None, code=None, reason='refused')


@pytest.fixture
def tc(cfg, auth_url, tmp_path, monkeypatch):
    monkeypatch.setattr(accounts, 'SCRYPT', (10, 8, 1))
    c = dataclasses.replace(cfg, auth_database_url=auth_url, data_dir=str(tmp_path / 'data'), inbox_dir=str(tmp_path / 'inbox'), collector_max_age_hours=0)
    with TestClient(appmod.create_app(c)) as client:
        client.app.state.endpoints.stop()          # no scheduler unless a test starts it
        client.app.state.checker = Checker()
        admin(client)
        yield client


def body(name='Website', url='https://www.example.com/', **kw): return dict(dict(name=name, url=url, places=['monishield']), **kw)


def create(tc, **kw):
    r = tc.post(URL, json=body(**kw), headers=X)
    assert r.status_code == 201, r.text
    return r.json()['id']


def test_roles_csrf_and_input(tc):
    anonymous = TestClient(tc.app)
    for method, path in (('get', URL), ('get', URL + '/1'), ('post', URL), ('post', URL + '/test'), ('put', URL + '/1'), ('delete', URL + '/1'), ('post', URL + '/1/check')):
        r = anonymous.request(method, path, headers=X, **(dict(json=body()) if method in ('post', 'put') else {}))
        assert (r.status_code, error_code(r)) == (401, 'unauthenticated'), (method, path)
    eid = create(tc, url='https://www.example.com/?key=s3cret')
    make_user(tc)
    user = as_user(tc, 'rina', 'rina-initial-password-123')
    for method, path in (('post', URL), ('post', URL + '/test'), ('put', f'{URL}/{eid}'), ('delete', f'{URL}/{eid}'), ('post', f'{URL}/{eid}/check')):
        r = user.request(method, path, headers=X, **(dict(json=body()) if method in ('post', 'put') else {}))
        assert (r.status_code, error_code(r)) == (403, 'forbidden'), (method, path)
    for path in (URL, f'{URL}/{eid}'):                                  # a user reads, without the query string and the admin parts
        r = user.get(path)
        assert r.status_code == 200 and 's3cret' not in r.text and 'must_contain' not in r.text and 's3cret' in tc.get(path).text
    assert 'places' not in user.get(URL).json() and tc.get(URL).json()['places'] == [dict(id='monishield', name='MoniShield')]
    r = tc.post(URL, json=body(name='Other', url='https://other.example.com/'))       # no CSRF header
    assert (r.status_code, error_code(r)) == (403, 'csrf')
    for over, code, status in ((dict(url='ftp://x.example.com'), 'invalid_url', 400), (dict(url='http://169.254.169.254/'), 'address_refused', 400),
                               (dict(url='http://127.0.0.1:8000/'), 'address_refused', 400), (dict(name='website'), 'name_taken', 409),
                               (dict(name='Again', url='https://www.example.com/?key=s3cret'), 'url_taken', 409), (dict(places=[999]), 'invalid_place', 400),
                               (dict(expect_status=302), 'invalid_endpoint', 400)):
        r = tc.post(URL, json=body(**{'name': 'New', 'url': 'https://new.example.com/', **over}), headers=X)
        assert (r.status_code, error_code(r)) == (status, code), over
    assert tc.get(URL + '/999').status_code == 404
    assert 's3cret' not in json.dumps(tc.get('/api/v1/admin/audit').json())
    assert 'Website (www.example.com)' in json.dumps(tc.get('/api/v1/admin/audit').json())


def test_check_now_list_detail_edit_and_delete(tc):
    st = tc.app.state
    eid = create(tc)
    (item,) = tc.get(URL).json()['items']
    assert item['status'] == 'waiting' and item['uptime'] is None and item['bars'] == ['none'] * 30 and item['cert'] is None
    assert tc.post(f'{URL}/{eid}/check', headers=X).json() == dict(ok=True)
    assert st.checker.calls[-1] == ('https://www.example.com/', 200, None, False)       # the loopback rule is never lifted
    data = tc.get(URL).json()
    (item,) = data['items']
    assert (item['status'], item['ms'], item['uptime'], item['bars'][-1]) == ('up', 100, 100.0, 'ok') and item['cert']['days'] == 61
    assert data['counts'] == dict(down=0, slow=0, waiting=0, up=1, certs=0) and data['slow_ms'] == 1500 and data['alerts_on'] is True
    d = tc.get(f'{URL}/{eid}').json()
    assert d['certificate']['issuer'] == 'Example CA' and d['certificate']['name_ok'] and d['series'][0]['name'] == 'MoniShield'
    assert len(d['times']) == 288 == len(d['series'][0]['ms']) and d['series'][0]['ms'][-1] == 100 and d['outages'] == [] and d['cert_days'] == [14, 3]
    # two failed checks in a row make an outage
    st.checker.answers['https://www.example.com/'] = DOWN
    for i in range(2):
        time.sleep(0.01); tc.post(f'{URL}/{eid}/check', headers=X)
    d = tc.get(f'{URL}/{eid}').json()
    assert d['status'] == 'down' and d['outages'][0]['ended'] is None and d['outages'][0]['reason'] == 'refused' and d['bars'][-1] == 'err' and d['uptime'] == 33.33
    p = st.endpoints.problems()
    assert p['endpoint_down'][f'endpoint_down:{eid}']['places'] == ['MoniShield'] and p['endpoint_down'][f'endpoint_down:{eid}']['last_ok_ms'] == 100
    # another address starts again; the history stays
    assert tc.put(f'{URL}/{eid}', json=body(url='http://www.example.com/'), headers=X).status_code == 200
    d = tc.get(f'{URL}/{eid}').json()
    assert d['status'] == 'waiting' and d['outages'][0]['ended'] and d['tls'] is False and d['certificate'] is None
    assert tc.delete(f'{URL}/{eid}', headers=X).json() == dict(ok=True)
    assert tc.get(URL).json()['items'] == [] and st.checks.outages(datetime.datetime(2020, 1, 1)) == [] and st.checks.states() == {}


def test_test_now_stores_nothing_and_is_limited(tc):
    r = tc.post(URL + '/test', json=body(name=''), headers=X)
    assert r.json() == dict(ok=True, code=200, ms=100, reason=None, expect_status=200, cert=dict(days=61, level='ok', problem=None))
    assert tc.get(URL).json()['items'] == []
    for _ in range(29): assert tc.post(URL + '/test', json=body(), headers=X).status_code == 200
    r = tc.post(URL + '/test', json=body(), headers=X)
    assert (r.status_code, error_code(r)) == (429, 'rate_limited')


def test_the_scheduler_spreads_never_overlaps_and_does_not_pile_up(tc):
    svc = tc.app.state.endpoints
    ids = [create(tc, name=f'e{i}', url=f'http://e{i}.example.com/') for i in range(3)]
    ran = []

    class Pool:
        def submit(self, fn, d): ran.append(d['id'])
    svc._pool = Pool()
    svc.tick(1000); assert ran == [ids[0]]                       # the first checks are spread over the minute
    svc.tick(1020); svc.tick(1040); assert ran == ids
    svc.tick(1060); assert ran == ids                            # the first is still running
    svc._running.clear()
    svc.tick(5000); assert ran == ids * 2                        # after a pause: once each, no backlog
    svc._running.clear(); svc.tick(5001); assert ran == ids * 2
    svc._pool = None


def test_the_scheduler_thread_checks_and_survives_an_error(tc):
    st = tc.app.state
    eid = create(tc)
    good, calls = st.checker.check, []

    def broken(*a, **kw):
        calls.append(1)
        if len(calls) == 1: raise RuntimeError('boom')
        return good(*a, **kw)
    st.checker.check = broken
    st.endpoints.start(tick=0.01)
    for i in range(400):
        if calls and not st.endpoints._running: break
        time.sleep(0.01)
    st.endpoints._next[eid] = 0
    for i in range(400):
        if st.checks.state(eid, 0): break
        time.sleep(0.01)
    st.endpoints.stop()
    assert len(calls) >= 2 and st.checks.state(eid, 0)['ok']


def test_a_result_of_an_old_definition_is_dropped(tc):
    st = tc.app.state
    eid = create(tc)
    d = st.endpoints.get(eid)
    tc.delete(f'{URL}/{eid}', headers=X)
    st.endpoints.run_check(d)
    assert st.checks.states() == {}


# Collectors
def fixture(urls, minutes_ago=0):
    """The real request of a collector's endpoint checks with these addresses and the time moved to now."""
    d = json.load(open(os.path.join(FIX, 'otlp_http_check.json'), encoding='utf-8'))
    now = int((time.time() - minutes_ago * 60) * 1e9)
    text = json.dumps(d)
    for old, new in urls.items(): text = text.replace(json.dumps(old), json.dumps(new))
    d = json.loads(text)
    for rm in d['resourceMetrics']:
        for sm in rm['scopeMetrics']:
            for m in sm['metrics']:
                for dp in (m.get('gauge') or m.get('sum'))['dataPoints']: dp['timeUnixNano'] = str(now)
    return json.dumps(d).encode()


def send(tc, key, data):
    return TestClient(tc.app).post('/api/v1/collector/metrics', content=data, headers={'Content-Type': 'application/json', 'Authorization': f'Bearer {key}'})


def test_a_collector_gets_the_checks_and_sends_their_results(tc):
    st = tc.app.state
    out = add(tc)
    info = enroll(TestClient(tc.app), out['enroll_token']).json()
    key, cid = info['key'], out['collector']['id']
    assert 'http_check' not in info['config']
    row = lambda: tc.get('/api/v1/admin/collectors').json()['rows'][0]   # noqa: E731
    assert row()['needs_update'] is False
    ok_url, bad_url = 'https://shop.example.com:9443/ok?a=1&b=x%20y', 'http://api.example.com/503'
    a = create(tc, name='Shop', url=ok_url, places=[cid])
    b = create(tc, name='API', url=bad_url, places=[cid, 'monishield'], alert_after=1)
    other = create(tc, name='Other', url='http://unused.example.com/')
    assert row()['needs_update'] is True and tc.get(f'{URL}/{a}').json()['old_config'] == [dict(id=cid, name='web-01')]
    text = TestClient(tc.app).get('/api/v1/collector/config', headers={'Authorization': f'Bearer {key}'}).text
    assert f'http_check/{a}:' in text and ok_url in text and f'http_check/{other}' not in text and 'metrics/checks:' in text
    assert row()['needs_update'] is False and tc.get(f'{URL}/{a}').json()['old_config'] == []
    assert tc.post(f'{URL}/{a}/check', headers=X).status_code == 409 and error_code(tc.post(URL + '/test', json=body(places=[cid]), headers=X)) == 'checked_by_collector'

    urls = {'https://localhost:9443/ok?a=1&b=x%20y': ok_url, 'http://127.0.0.1:9081/503': bad_url, 'http://127.0.0.1:1/x': 'http://unused.example.com/'}
    r = send(tc, key, fixture(urls))
    assert (r.status_code, r.json()) == (200, {}), r.text
    assert set(st.checks.states()) == {(a, cid), (b, cid)}            # only the addresses of the endpoints given to this collector
    items = {x['name']: x for x in tc.get(URL).json()['items']}
    assert items['Shop']['status'] == 'up' and items['Shop']['cert']['days'] == 8 and items['API']['status'] == 'down'
    assert tc.get(f'{URL}/{b}').json()['outages'][0]['code'] == 503 and items['Shop']['place_names'] == ['web-01']
    for minutes, n in ((-10, 'invalid time'), (60 * 24 * 400, 'too old')):
        st.cfg = dataclasses.replace(st.cfg, collector_max_age_hours=24)
        r = send(tc, key, fixture(urls, minutes))
        assert r.status_code == 200 and n in r.json()['partialSuccess']['errorMessage']
    # deleting the collector takes it out of the endpoints, with its results
    assert tc.post(f'/api/v1/admin/collectors/{cid}/revoke', headers=X).status_code == 200
    assert tc.delete(f'/api/v1/admin/collectors/{cid}', headers=X).status_code == 200
    assert st.checks.states() == {} and st.endpoints.get(a)['places'] == [] and st.endpoints.get(b)['places'] == ['monishield']
    assert next(x for x in tc.get(URL).json()['items'] if x['id'] == a)['status'] == 'waiting'


# Notifications
@pytest.fixture
def sent(tc, monkeypatch):
    messages = []
    monkeypatch.setattr(alerts, 'active', lambda cfg: True)
    monkeypatch.setattr(alert_service, 'deliver', lambda ctx, cfg, key, event, title, text: messages.append((event, text)) or {'telegram': None})
    monkeypatch.setattr(tc.app.state.alerts, 'after_checks', lambda: None)    # the tests call the check themselves
    tc.app.state.cfg = dataclasses.replace(tc.app.state.cfg, alert_lang='en')
    return messages


def test_alerts_down_and_back_and_certificates_once_per_threshold(tc, sent):
    st = tc.app.state
    run = lambda i: st.endpoints.run_check(st.endpoints.get(i))   # noqa: E731
    a = create(tc, alert_after=1)
    b = create(tc, name='Reports', url='https://reports.example.com/', cert_days=[30, 14, 7, 3])
    run(a); run(b)
    st.alerts.check_endpoints(); assert sent == []
    st.checker.answers['https://www.example.com/'] = DOWN
    time.sleep(0.01); run(a)
    st.alerts.check_endpoints(); st.alerts.check_endpoints()
    assert [m[0] for m in sent] == ['endpoint_down'] and sent[0][1].startswith('1 endpoint does not answer.') and 'example.com' not in sent[0][1].split('Open')[0]
    before = st.auth.setting_get('alert_open')['value']
    st.alerts.check_servers()                                  # the other events do not disturb these
    assert st.auth.setting_get('alert_open')['value']['endpoint_down'] == before['endpoint_down'] and len(sent) == 1
    st.checker.answers = {}
    time.sleep(0.01); run(a)
    st.alerts.check_endpoints(); st.alerts.check_endpoints()
    assert [m[0] for m in sent] == ['endpoint_down'] * 2 and sent[1][1].startswith('1 endpoint answers again.')
    del sent[:]
    for days, expected in ((20, '1 certificate expires soon, in 20 days.'), (20, None), (10, '1 certificate expires soon, in 10 days.'), (-1, '1 certificate has expired.'), (-1, None)):
        st.checker.answers['https://reports.example.com/'] = dict(cert=dict(expires_at=datetime.datetime.now(UTC) + datetime.timedelta(days=days, hours=1), issuer='x', name_ok=True, problem=None))
        time.sleep(0.01); run(b)
        st.alerts.check_endpoints()
        assert ([m[1].split('\n')[0] for m in sent] == [expected]) if expected else sent == [], (days, sent)
        del sent[:]


def test_incidents_are_recorded_without_a_channel(tc, monkeypatch):
    st = tc.app.state
    st.cfg = dataclasses.replace(st.cfg, alert_events='endpoint_down,cert_expiring')
    monkeypatch.setattr(st.alerts, 'after_checks', lambda: None)
    monkeypatch.setattr(alert_service, 'deliver', lambda *a: pytest.fail('nothing may be sent'))
    opened = lambda: {(i['kind'], i['state']): i for s in ('open', 'resolved') for i in st.incidents.overview(s)['items']}   # noqa: E731
    a = create(tc, alert_after=1)
    st.checker.answers['https://www.example.com/'] = DOWN
    st.endpoints.run_check(st.endpoints.get(a))
    assert st.alerts.check_endpoints() == [] and st.alerts.check_endpoints() == []
    (kind, status), item = next(iter(opened().items()))
    assert (kind, status, len(opened())) == ('endpoint_down', 'new', 1)
    assert item['params']['endpoint_id'] == a and item['params']['name'] == 'Website' and item['params']['places'] == ['MoniShield']
    assert st.auth.setting_get('alert_open') is None                                     # the message is still due when a channel is switched on
    # no current result: it stays open; answering again closes it
    real = st.endpoints.watch
    monkeypatch.setattr(st.endpoints, 'watch', lambda now=None: ({'endpoint_down': {}, 'cert_expiring': {}}, set(), {a}, []))
    st.alerts.check_endpoints(); assert ('endpoint_down', 'new') in opened()
    monkeypatch.setattr(st.endpoints, 'watch', real)
    soon = datetime.datetime.now(UTC) + datetime.timedelta(days=2, hours=1)
    st.checker.answers['https://www.example.com/'] = dict(cert=dict(expires_at=soon, issuer='x', name_ok=True, problem=None))
    time.sleep(0.01); st.endpoints.run_check(st.endpoints.get(a)); st.alerts.check_endpoints()
    assert set(opened()) == {('endpoint_down', 'resolved'), ('cert_expiring', 'new')}
    # a deleted endpoint leaves nothing open; a switched-off event records nothing
    st.endpoints.delete(a, {'username': 'admin'}); st.alerts.check_endpoints()
    assert {s for _, s in opened()} == {'resolved'}
    st.cfg = dataclasses.replace(st.cfg, alert_events='spike')
    b = create(tc, name='Other', alert_after=1); st.checker.answers['https://www.example.com/'] = DOWN
    st.endpoints.run_check(st.endpoints.get(b)); st.alerts.check_endpoints()
    assert len(opened()) == 2


def test_a_sent_alert_shows_on_the_incident(tc, sent):
    st = tc.app.state
    a = create(tc, alert_after=1)
    st.checker.answers['https://www.example.com/'] = DOWN
    st.endpoints.run_check(st.endpoints.get(a)); st.alerts.check_endpoints()
    iid = st.incidents.overview()['items'][0]['id']
    assert [e['action'] for e in st.incidents.detail(iid)['events']].count('sent') == 1


def test_the_page_says_when_the_events_are_off(tc):
    tc.app.state.cfg = dataclasses.replace(tc.app.state.cfg, alert_events='spike')
    assert tc.get(URL).json()['alerts_on'] is False
