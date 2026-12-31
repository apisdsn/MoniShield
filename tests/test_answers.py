"""Stage 67: page answers kept until the data or the settings change (interfaces/api/answers.py), no look-ups for a missing
pandas (infrastructure/db.py) and the Security findings without comparing whole rows."""
import dataclasses, importlib, shutil, sys, threading, time, types

import pytest
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

import logs_mini
from monishield.domain import accounts, analysis
from monishield.domain.errors import Fail
from monishield.infrastructure import config, db, ingest, warehouse
from monishield.infrastructure.queries import security as q_security
from monishield.interfaces.api import answers as answersmod, app as appmod
from conftest import JWT_SECRET

PW, PW2 = 'first-admin-password', 'admin-password-after-change'
WEB = {'X-Requested-With': 'monishield-web'}
PAGES = ('overview', 'command-center', 'request-path', 'map', 'security', 'root-causes', 'availability', 'pods', 'business', 'tracing')


@pytest.fixture(scope='module')
def base(tmp_path_factory):
    tmp = tmp_path_factory.mktemp('answers')
    c = dataclasses.replace(config.Config(), log_dir=logs_mini.build(tmp / 'logs'), data_dir=str(tmp / 'data'), state_dir=str(tmp / 'state'),
                            inbox_dir=str(tmp / 'inbox'), cache_dir=str(tmp / 'cache'), offline=True, ingest_on_start=False, cookie_secure=False,
                            admin_user='admin', admin_password=PW, jwt_secret=JWT_SECRET)
    con = db.open(c.db_path); ingest.run(c, con, workers=0); con.close()
    return c


@pytest.fixture
def tc(base, auth_url, tmp_path, monkeypatch):
    """A signed-in client on its own copy of the database (tests forget folders)."""
    monkeypatch.setattr(accounts, 'SCRYPT', (10, 8, 1))
    data = str(tmp_path / 'data')
    shutil.copytree(base.data_dir, data)
    with TestClient(appmod.create_app(dataclasses.replace(base, data_dir=data, auth_database_url=auth_url))) as c:
        assert c.post('/api/v1/auth/login', json=dict(username='admin', password=PW), headers=WEB).status_code == 200
        assert c.post('/api/v1/me/password', json=dict(old_password=PW, new_password=PW2), headers=WEB).status_code == 200
        c.folder = c.get('/api/v1/meta').json()['folders'][0]['folder']
        yield c


@pytest.fixture
def runs(monkeypatch):
    """Counts the runs of the Security query."""
    seen, real = [], q_security.security
    monkeypatch.setattr(q_security, 'security', lambda *a: (seen.append(1), real(*a))[1])
    return seen


def get(tc, path):
    r = tc.get(path)
    assert r.status_code == 200, (path, r.text)
    return r


def test_kept_answer_is_the_same_and_keeps_the_etag(tc, runs):
    path = f'/api/v1/folders/{tc.folder}/security'
    first, again = get(tc, path), get(tc, path)
    assert len(runs) == 1 and again.content == first.content
    assert again.headers['etag'] == first.headers['etag'] and again.headers['content-type'] == 'application/json' == first.headers['content-type']
    cur = tc.app.state.con.cursor()
    assert first.content == JSONResponse(jsonable_encoder(q_security.security(cur, tc.folder, tc.app.state.cfg))).body


def test_every_kept_page_answers_twice(tc):
    service = get(tc, f'/api/v1/folders/{tc.folder}').json()['services'][0]['service']
    paths = [f'/api/v1/folders/{tc.folder}/{p}' for p in PAGES] + [f'/api/v1/folders/{tc.folder}/services/{service}', '/api/v1/trends']
    bodies = [get(tc, p).content for p in paths]
    assert len(tc.app.state.answers._kept) == len(paths)
    assert [get(tc, p).content for p in paths] == bodies


def test_parameters_folders_and_sources_are_separate(tc, base):
    f, kept = tc.folder, tc.app.state.answers._kept
    modules = get(tc, f'/api/v1/folders/{f}/map').json()['modules']
    assert get(tc, f'/api/v1/folders/{f}/map?module={modules[0]}').json()['module'] == modules[0]
    assert get(tc, f'/api/v1/folders/{f}/map').json()['module'] is None
    assert get(tc, f'/api/v1/folders/{f}/map?unused=1&module=').json()['module'] is None and len(kept) == 2   # only what the route reads
    assert len(get(tc, '/api/v1/trends?last=14').json()['folders']) <= 14
    get(tc, '/api/v1/trends'); get(tc, '/api/v1/trends?last=30')
    assert len(kept) == 4
    other = [x['folder'] for x in get(tc, '/api/v1/meta').json()['folders']][1]
    assert get(tc, f'/api/v1/folders/{other}/overview').content != get(tc, f'/api/v1/folders/{f}/overview').content
    assert get(tc, '/api/v1/trends?source=kafka').json()['folders'] == []   # its own database
    assert get(tc, '/api/v1/trends').json()['folders']


def test_new_data_drops_the_answer(tc, runs):
    path = f'/api/v1/folders/{tc.folder}/security'
    get(tc, path); get(tc, path)
    w = tc.app.state.warehouse
    for n, change in enumerate((lambda: w.ingest(), lambda: w.derive_all(tc.folder), lambda: w.unignore(tc.folder)), 2):
        change()
        get(tc, path); get(tc, path)
        assert len(runs) == n
    other = get(tc, '/api/v1/meta').json()['folders'][1]['folder']
    w.forget(other)
    get(tc, path)
    assert len(runs) == 5 and tc.get(f'/api/v1/folders/{other}/security').status_code == 404
    w.forget(tc.folder)
    assert tc.get(path).status_code == 404   # the folder check runs before a kept answer is used


def test_changed_settings_drop_the_answer(tc, runs, monkeypatch):
    path = f'/api/v1/folders/{tc.folder}/security'
    assert get(tc, path).json()['scheme'] == 'crs'
    tc.app.state.cfg.attack_rules = 'legacy'
    assert get(tc, path).json()['scheme'] == 'legacy' and len(runs) == 2
    tc.app.state.cfg.attack_rules = 'crs'
    get(tc, path)
    assert len(runs) == 2   # the answer of these settings is still there
    monkeypatch.setattr(analysis, '_current', dict(s3=analysis.Settings(access_log='other-log')))   # Analysis Settings
    get(tc, path)
    assert len(runs) == 3


def test_signed_out_gets_nothing(tc):
    path = f'/api/v1/folders/{tc.folder}/security'
    get(tc, path)
    tc.cookies.clear()
    assert tc.get(path).status_code == 401


def test_error_is_not_kept(tc):
    path = f'/api/v1/folders/{tc.folder}/request-path?layer=nothing'
    for _ in range(2):
        r = tc.get(path)
        assert r.status_code == 400 and r.json()['error']['code'] == 'invalid_parameter'
    assert tc.get('/api/v1/trends?last=5').status_code == 400
    assert not tc.app.state.answers._kept and not tc.app.state.answers._busy


# The class alone
def make():
    return (answersmod.Answers(types.SimpleNamespace(cfg=config.Config())),
            types.SimpleNamespace(source='s3', warehouse=warehouse.DuckWarehouse(None)))


def counted(value):
    runs = []
    return runs, lambda: (runs.append(1), value)[1]


def test_not_stored_while_writing_or_when_the_data_changed():
    answers, source = make()
    runs, compute = counted(dict(a=1))
    with source.warehouse._writes():
        assert source.warehouse.stamp() is None
        answers.get(source, ('p',), compute); answers.get(source, ('p',), compute)
    assert len(runs) == 2 and not answers._kept

    def written_meanwhile():
        with source.warehouse._writes(): pass
        return compute()
    answers.get(source, ('p',), written_meanwhile)
    assert not answers._kept
    with pytest.raises(RuntimeError):
        with source.warehouse._writes(): raise RuntimeError('failed write')
    assert source.warehouse.stamp() == 3 and source.warehouse.writing == 0   # a failed write is a new version too


def test_concurrent_requests_compute_once():
    answers, source = make()
    go, runs, got = threading.Event(), [], []

    def slow():
        runs.append(1); go.wait(10)
        return dict(a=1)
    threads = [threading.Thread(target=lambda: got.append(answers.get(source, ('p',), slow))) for _ in range(5)]
    for t in threads: t.start()
    deadline = time.monotonic() + 10
    while sum(e[1] for e in list(answers._busy.values())) < 5 and time.monotonic() < deadline: time.sleep(0.01)
    go.set()
    for t in threads: t.join(10)
    assert len(runs) == 1 and got == [b'{"a":1}'] * 5 and not answers._busy


def test_first_failure_lets_the_next_one_compute():
    answers, source = make()

    def fail(): raise Fail('not_found', 'Folder not found.', 404)
    with pytest.raises(Fail): answers.get(source, ('p',), fail)
    assert answers.get(source, ('p',), lambda: [1]) == b'[1]' and not answers._busy


def test_size_limits(monkeypatch):
    monkeypatch.setattr(answersmod, 'MAX_BYTES', 250)
    monkeypatch.setattr(answersmod, 'MAX_BODY', 120)
    answers, source = make()
    body = lambda: 'x' * 98   # 100 bytes encoded
    for key in ('a', 'b'): answers.get(source, (key,), body)
    answers.get(source, ('a',), body)   # used last
    answers.get(source, ('c',), body)
    assert [k[-1] for k in answers._kept] == ['a', 'c'] and answers.size == 200
    answers.get(source, ('big',), lambda: 'x' * 200)
    assert [k[-1] for k in answers._kept] == ['a', 'c']
    answers.clear()
    assert not answers._kept and answers.size == 0


# No look-ups for a missing pandas
@pytest.mark.skipif(sys.modules.get('pandas', 0) is not None, reason='pandas is installed')
def test_missing_pandas_is_not_looked_for():
    looked = []

    class Spy:
        def find_spec(self, name, *a):
            if name == 'pandas': looked.append(name)
    importlib.reload(db)   # a repeated import must not fail on the None entry
    con = db.duckdb.connect()
    sys.meta_path.insert(0, Spy())
    try: assert con.execute('SELECT ?, ?, ?', [1, 'a', None]).fetchone() == (1, 'a', None)
    finally: sys.meta_path.pop(0); con.close()
    assert not looked


def test_security_findings_with_log4shell_rows():
    log4 = sorted(q_security.LOG4J)[0]
    con = db.open(':memory:')
    def url(category, path, severity, rules, hits, ip, upstream):
        return ['2026-01-02', category, path, category, severity, rules, hits, 1, ip, {'200': hits}, [], [upstream], 'ua',
                '2026-01-02 01:00:00', '2026-01-02 02:00:00']
    db.insert_rows(con, 'agg_crs_url', [
        url('152', 'GET /a', 3, [log4], 5, '203.0.113.1', 'jndi'),     # category with only Log4Shell rows: no finding of its own
        url('66', 'GET /b', 3, [942100, log4], 7, '203.0.113.2', 'jndi'),
        url('66', 'GET /c', 3, [942100], 40, '203.0.113.3', 'shop'),
        url('63', 'GET /d', 3, [941100], 30, '203.0.113.4', 'web'),
        url('126', 'GET /e', 3, [930100], 20, '203.0.113.5', 'files'),
        url('88', 'GET /f', 3, [932100], 10, '203.0.113.6', 'late'),   # the fourth category: left out
        url('310', 'GET /g', 2, [913100], 99, '203.0.113.7', 'scan')])
    found = q_security.security(con.cursor(), '2026-01-02', config.Config())['findings']
    con.close()
    one = lambda hits, ip, upstream: dict(hits=hits, ips=[ip], upstreams=[upstream], statuses=['200'])
    assert found['log4shell'] == dict(hits=12, ips=['203.0.113.1', '203.0.113.2'], upstreams=['jndi'], statuses=['200'])
    assert found['by_critical_category'] == [dict(category='66', **one(40, '203.0.113.3', 'shop')),
                                             dict(category='63', **one(30, '203.0.113.4', 'web')),
                                             dict(category='126', **one(20, '203.0.113.5', 'files'))]


def test_security_answer_carries_50_rows_per_table():
    con = db.open(':memory:')
    db.insert_rows(con, 'agg_crs_url', [['2026-01-02', '66/sqli', f'GET /{i}', '66/sqli', 3, [942100], i + 1, 1, '203.0.113.1', {'404': 1}, [], ['shop'], 'ua',
                                         '2026-01-02 01:00:00', '2026-01-02 02:00:00'] for i in range(60)])
    table = q_security.security(con.cursor(), '2026-01-02', config.Config())['tables']['attack-urls']
    con.close()
    assert table['total'] == 60 and len(table['rows']) == 50 == q_security.ROWS
