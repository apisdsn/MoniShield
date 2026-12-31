"""Stage 64: the layers of a request (Command Center, Path of a Request) and /request-path. Synthetic rows, documentation IP ranges."""
import dataclasses, datetime, json, re, types

import pytest
from fastapi.testclient import TestClient

from monishield.application import live_map
from monishield.domain import accounts
from monishield.domain.errors import Fail
from monishield.infrastructure import config, db, refdata
from monishield.infrastructure.derive import statements, steps
from monishield.infrastructure.queries import command as q_command, map as q_map, path as q_path, service as q_service
from monishield.interfaces.api import app as appmod
from test_api import B, admin, as_user, cfg, client, error_code, make_user  # noqa: F401  (fixtures)

FOLDER = '2026-10-11'
T0 = datetime.datetime(2026, 10, 11, 1, 0, 0)
CRS, LEGACY = types.SimpleNamespace(attack_rules='crs'), types.SimpleNamespace(attack_rules='legacy')
JAKARTA, AMSTERDAM, NOWHERE, PRIVATE, NO_COUNTRY = '192.0.2.10', '203.0.113.24', '198.51.100.9', '10.0.0.5', '198.51.100.77'
# ip, upstream, status, flagged by CRS, flagged by the old rules
NGINX = [(JAKARTA, 'orders-8080', 200, False, False), (JAKARTA, 'orders-8081', 302, False, False), (JAKARTA, 'auth', 401, False, False),
         (AMSTERDAM, 'orders-8080', 404, True, False), (AMSTERDAM, 'auth', 403, False, True), (AMSTERDAM, '-', 429, False, False),
         (NOWHERE, 'orders-8080', 502, False, False), (PRIVATE, 'auth', 418, False, False)]
HTTP = [(AMSTERDAM, None, 500, True), (NO_COUNTRY, 'shop-3000', None, False)]


@pytest.fixture
def con(tmp_path):
    con = db.open(str(tmp_path / 'path.duckdb'))
    yield con
    con.close()


def fill(con, nginx=NGINX, http=HTTP, folder=FOLDER):
    for n, (ip, up, status, crs, old) in enumerate(nginx):
        con.execute("""INSERT INTO nginx_access (file_id, line_no, folder, ts_utc, ip, method, path, path_key, status, bytes, ua, request_time, upstream, pod_final,
                       is_uptime_kuma, attack_cat, crs_rules) VALUES (1, ?, ?, ?, ?, 'GET', ?, '/p', ?, 0, 'ua', 0, ?, '-', false, ?, ?)""",
                    [n, folder, T0 + datetime.timedelta(seconds=n), ip, f'/nginx/{n}', status, up, 'sqli' if old else None, [942100] if crs else None])
    for n, (ip, up, status, crs) in enumerate(http):
        con.execute("""INSERT INTO http_access (file_id, line_no, folder, service, ts_utc, ip, method, path, status, upstream, crs_rules)
                       VALUES (2, ?, ?, 'web-1', ?, ?, 'POST', ?, ?, ?, ?)""",
                    [n, folder, T0 + datetime.timedelta(minutes=1, seconds=n), ip, f'/web/{n}', status, up, [1] if crs else None])
    for ip, cc, lat, lon, private in ((JAKARTA, 'ID', -6.2, 106.8, False), (AMSTERDAM, 'NL', 52.4, 4.9, False), (NOWHERE, None, None, None, False),
                                      (PRIVATE, None, None, None, True), (NO_COUNTRY, None, 1.0, 1.0, False)):
        con.execute('INSERT OR REPLACE INTO ip_info (ip, asn, cc, org, is_private, country, lat, lon) VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                    [ip, 64500 if cc else None, cc, 'Example Net' if cc else None, private, cc, lat, lon])
    for name, sql in statements():
        if name.startswith('12_'): con.execute(sql.rstrip(';'), {'f': folder})


def total(cells, **want):
    idx = dict(country=0, layer=1, module=2)
    return sum(c[3] for c in cells if all(c[idx[k]] == v for k, v in want.items()))


def test_every_request_is_in_one_layer_and_the_sums_match_the_map(con):
    fill(con)
    cur = con.cursor()
    m = q_map.ipmap(cur, FOLDER)
    path, points = q_path.breakdown(cur, FOLDER, True)
    cells = path['cells']
    assert path['total'] == total(cells) == m['kpi']['requests'] == len(NGINX) + len(HTTP)
    assert sum(total(cells, layer=l) for l in q_path.LAYERS) == path['total']
    # per country = the map's points; no country = what the map does not draw (plus a located address without a country)
    for cc in ('ID', 'NL'):
        assert total(cells, country=cc) == sum(p['requests'] for p in m['points'] if p['cc'] == cc)
    assert total(cells, country=None) == m['unlocated_requests'] + sum(p['requests'] for p in m['points'] if not p['cc']) == 3
    for p in m['points']:
        assert sum(points[p['lat'], p['lon']].values()) == p['requests']


def test_first_match_order(con):
    fill(con)
    cells = q_path.breakdown(con.cursor(), FOLDER, True)[0]['cells']
    # the flagged 404 and the flagged 500 count once, as attacks
    assert total(cells, layer='attack') == 2 and total(cells, layer='missing') == 1 and total(cells, layer='error') == 1
    assert total(cells, layer='limit') == 1 and total(cells, layer='denied') == 2 and total(cells, layer='ok') == 3   # 200, 302, no status
    assert total(cells, country='NL', layer='missing') == 0


def test_old_rules_flag_the_ingress_only(con):
    fill(con)
    cells = q_path.breakdown(con.cursor(), FOLDER, False)[0]['cells']
    assert total(cells, layer='attack') == 1 and total(cells, layer='denied') == 1
    assert total(cells, layer='missing') == 2 and total(cells, layer='error') == 2   # the CRS matches are ordinary 404 and 500 here


def test_module_filter(con):
    fill(con)
    cur = con.cursor()
    path, points = q_path.breakdown(cur, FOLDER, True, 'orders')
    assert path['total'] == q_map.ipmap(cur, FOLDER, 'orders')['kpi']['requests'] == 4
    assert {c[2] for c in path['cells']} == {'orders'} and sum(sum(p.values()) for p in points.values()) == 3
    r = q_path.request_path(cur, FOLDER, CRS, module='orders')
    assert sum(x['n'] for x in r['ips']) == 4 and len(r['findings']) == 2


def test_collector_folder_without_an_ingress_log(con):
    fill(con, nginx=[])
    path, _points = q_path.breakdown(con.cursor(), FOLDER, True)
    assert path['total'] == 2 and {c[2] for c in path['cells']} == {'web-1', 'shop'}   # the upstream without its port, else the service


def test_request_path_lists(con):
    fill(con)
    cur = con.cursor()
    r = q_path.request_path(cur, FOLDER, CRS)
    assert [x['n'] for x in r['ips']] == sorted((x['n'] for x in r['ips']), reverse=True) and r['ips'][0]['ip']['ip'] == AMSTERDAM
    assert r['ips'][0]['ip'] == dict(ip=AMSTERDAM, asn=64500, cc='NL', org='Example Net') and r['ips'][0]['country'] == 'NL'
    assert [f['layer'] for f in r['findings']] == ['attack', 'missing', 'error', 'limit', 'denied', 'attack', 'denied']   # newest first
    assert r['findings'][0] == dict(ts=r['findings'][0]['ts'], method='POST', path='/web/0', status=500, layer='attack', ip=AMSTERDAM, country='NL')
    assert re.fullmatch(r'2026-10-11 \d\d:01:00', r['findings'][0]['ts'])
    nl = q_path.request_path(cur, FOLDER, CRS, layer='attack', country='NL')
    assert [(x['ip']['ip'], x['n']) for x in nl['ips']] == [(AMSTERDAM, 2)] and [f['path'] for f in nl['findings']] == ['/web/0', '/nginx/3']
    # "Answered": the addresses of the answered requests, all findings of the country
    ok = q_path.request_path(cur, FOLDER, CRS, layer='ok', country='ID')
    assert [(x['ip']['ip'], x['n']) for x in ok['ips']] == [(JAKARTA, 2)] and [f['layer'] for f in ok['findings']] == ['denied']
    assert q_path.request_path(cur, FOLDER, CRS, layer='limit', country='ID') == dict(ips=[], findings=[])


def test_empty_folder(con):
    cur = con.cursor()
    assert q_path.breakdown(cur, FOLDER, True) == (dict(total=0, cells=[]), {})
    assert q_path.request_path(cur, FOLDER, CRS, module='orders', layer='ok') == dict(ips=[], findings=[])
    c = q_command.command(cur, FOLDER, types.SimpleNamespace(attack_rules='crs', alert_service_spike=''))
    assert c['map']['available'] is False and c['path'] == dict(total=0, cells=[])


def test_the_derived_aggregate_gives_the_same_answers(con):
    fill(con)
    cur = con.cursor()
    ask = lambda crs: (q_path.breakdown(cur, FOLDER, crs), q_path.breakdown(cur, FOLDER, crs, 'orders'),
                       q_path.request_path(cur, FOLDER, CRS if crs else LEGACY), q_path.request_path(cur, FOLDER, CRS if crs else LEGACY, layer='attack'))
    raw = ask(True), ask(False)
    steps.layers(con, FOLDER)
    assert con.execute('SELECT sum(n) FROM path_layer').fetchone()[0] == len(NGINX) + len(HTTP)
    assert (ask(True), ask(False)) == raw


@pytest.mark.parametrize('bad', [dict(layer='blocked'), dict(country='XX'), dict(country='nl'), dict(country='NLD'), dict(country='1A')])
def test_bad_parameters(con, bad):
    with pytest.raises(Fail) as e: q_path.request_path(con.cursor(), FOLDER, CRS, **bad)
    assert e.value.status == 400


# API
def test_command_center_path_and_request_path(client):
    admin(client)
    c = client.get(f'/api/v1/folders/{B}/command-center').json()
    assert c['path']['total'] == c['map']['kpi']['requests'] == sum(x[3] for x in c['path']['cells']) > 0
    assert all(x[1] in q_path.LAYERS for x in c['path']['cells']) and all('layers' in p for p in c['map']['points'])
    r = client.get(f'/api/v1/folders/{B}/request-path')
    assert r.status_code == 200 and r.json()['ips'] and set(r.json()) == {'ips', 'findings'}
    assert client.get(f'/api/v1/folders/{B}/request-path', params=dict(layer='ok', country='ID')).status_code == 200
    for params in (dict(layer='nope'), dict(country='XX'), dict(country='Indonesia')):
        bad = client.get(f'/api/v1/folders/{B}/request-path', params=params)
        assert (bad.status_code, error_code(bad)) == (400, 'invalid_parameter'), params
    assert client.get(f'/api/v1/folders/{B}/request-path', params=dict(module='does-not-exist')).status_code == 404


def test_roles(client):
    r = client.get(f'/api/v1/folders/{B}/request-path')
    assert (r.status_code, error_code(r)) == (401, 'unauthenticated')
    admin(client)
    make_user(client)
    assert as_user(client, 'rina', 'rina-initial-password-123').get(f'/api/v1/folders/{B}/request-path').status_code == 200


def test_public_map_still_has_no_addresses(client):
    r = client.get('/api/v1/public/map')
    assert r.status_code == 200 and not re.search(r'\b\d{1,3}(\.\d{1,3}){3}\b', json.dumps(r.json()))


# Map files
def test_country_shapes_keep_only_the_code():
    ring = [[[106.123456, -6.987654], [107.0, -6.0], [106.0, -7.0]]]
    feature = lambda **p: dict(type='Feature', properties=p, geometry=dict(type='Polygon', coordinates=ring))
    got = refdata.country_shapes(dict(features=[feature(ISO_A2='-99', ISO_A2_EH='FR', NAME='France'), feature(ISO_A2='ID'), feature(ISO_A2='-99', ISO_A2_EH='-99')]))
    assert [f['properties'] for f in got] == [{'cc': 'FR'}, {'cc': 'ID'}] and got[0]['geometry']['coordinates'][0][0] == [106.12, -6.99]


def test_a_missing_country_file_is_built_but_the_old_map_stays_ready(tmp_path):
    cfg = dataclasses.replace(config.Config(), data_dir=str(tmp_path / 'data'), cache_dir=str(tmp_path / 'cache'))
    (tmp_path / 'data' / 'map').mkdir(parents=True)
    for f in refdata.MAP_FILES: (tmp_path / 'data' / 'map' / f).write_text('{}')
    assert refdata.map_ready(cfg) and not refdata.map_complete(cfg)
    assert 'countries.geojson' not in refdata.build_map_files(cfg, offline=True) and refdata.map_ready(cfg)   # nothing to build it from: no error


# Module names: a port is dropped, the replica number of a container is not
def test_module_names_keep_the_replica_number_and_drop_the_port(con):
    fill(con, nginx=[(JAKARTA, 'ns-svc-8080', 200, False, False)], http=[(AMSTERDAM, None, 200, False)])
    con.execute("INSERT INTO agg_service (folder, service, lines, requests) VALUES (?, 'web-1', 1, 1)", [FOLDER])
    cur = con.cursor()
    names = ['ns-svc', 'web-1']
    assert q_map.ipmap(cur, FOLDER)['modules'] == names
    assert sorted({c[2] for c in q_path.breakdown(cur, FOLDER, True)[0]['cells']}) == names
    assert sorted(r['module'] for r in q_map.ipmap(cur, FOLDER)['tables']['flows']['rows']) == names
    # the service page of the container has its map
    assert q_service.service_page(cur, FOLDER, 'web-1')['has_flows'] is True
    assert q_map.ipmap(cur, FOLDER, 'web-1')['kpi']['requests'] == 1


def test_live_stream_names_modules_like_the_map(monkeypatch):
    place = (-6.2, 106.8, 'Jakarta', 'ID')
    hub = live_map.LiveHub(types.SimpleNamespace())
    monkeypatch.setattr(hub, 'locate', lambda ip: place)
    clock = [100.0]
    monkeypatch.setattr(live_map.time, 'time', lambda: clock[0])
    for module in ('monishield-https-1', 'ns-svc-8080', None): hub.add(JAKARTA, module)
    clock[0] = 101.0
    assert sorted(p[3] for p in hub.since(0)[1]) == ['-', 'monishield-https-1', 'ns-svc']
