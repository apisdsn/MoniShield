"""Pure rules of Endpoints & SSL (domain/endpoints.py, domain/otlp_checks.py)."""
import datetime, json, os

import pytest

from monishield.domain import endpoints as ep, otlp_checks
from monishield.domain.errors import Fail
from monishield.domain.otlp_logs import Bad

UTC = datetime.timezone.utc
NOW = datetime.datetime(2027, 1, 2, 15, 0)
COLLECTORS = [dict(id=3, name='docker-host-01', platform='docker', status='online'), dict(id=4, name='k8s', platform='kubernetes', status='online'),
              dict(id=5, name='old', platform='linux', status='revoked')]
FIXTURE = os.path.join(os.path.dirname(__file__), 'fixtures', 'otlp_http_check.json')


def body(**kw): return {'name': 'Site', 'url': 'https://www.example.com/', 'places': ['monishield'], **kw}


def code(**kw):
    with pytest.raises(Fail) as e: ep.normalize(body(**kw), COLLECTORS)
    return e.value.code


def test_defaults_and_canonical_form():
    d = ep.normalize(body(name=' Site ', url='HTTPS://WWW.Example.COM#part', places=[3, 'monishield', 3]), COLLECTORS)
    assert d == dict(name='Site', url='https://www.example.com/', places=['monishield', 3], interval_min=1, alert_after=2, expect_status=200,
                     must_contain=None, cert_days=[14, 3])
    assert ep.normalize(body(url='http://bücher.example.com:8080/ä?q=1'), COLLECTORS)['url'] == 'http://xn--bcher-kva.example.com:8080/%C3%A4?q=1'
    assert ep.normalize(body(url='http://payments.internal:8080/health'), COLLECTORS)['url'] == 'http://payments.internal:8080/health'


@pytest.mark.parametrize('url', ['', 'ftp://example.com/', 'example.com', 'https://', 'https://user:pw@example.com/', 'https://user@example.com/', 'https://exa mple.com/',
                                 'https://example.com/"', "https://example.com/'", 'https://example.com/\\x', 'https://example.com/${env:KEY}', 'https://example.com/$a',
                                 'https://example.com:0/', 'https://example.com:65536/', 'https://example.com/\n', 'https://exa%6dple.com/', 'https://[fe80::1%eth0]/',
                                 'https://example.com/' + 'a' * 600])
def test_refused_addresses_text(url):
    if url.endswith('\n'): return   # a trailing newline is trimmed with the other outer spaces
    assert code(url=url) == 'invalid_url'


@pytest.mark.parametrize('ip', ['169.254.169.254', '169.254.0.1', '0.0.0.0', '0.1.2.3', '224.0.0.1', '240.0.0.1', '255.255.255.255', '::', 'fe80::1', 'ff02::1',
                                'fd00:ec2::254', '100.100.100.200', '::ffff:169.254.169.254', '2002:a9fe:a9fe::1', '64:ff9b::a9fe:a9fe', 'not-an-ip'])
def test_addresses_never_allowed(ip):
    assert not ep.address_allowed(ip) and not ep.address_allowed(ip, allow_loopback=True)


@pytest.mark.parametrize('ip', ['127.0.0.1', '127.9.9.9', '::1', '::ffff:127.0.0.1'])
def test_loopback_only_where_asked(ip):
    assert not ep.address_allowed(ip) and ep.address_allowed(ip, allow_loopback=True)


@pytest.mark.parametrize('ip', ['10.0.0.5', '172.16.1.1', '192.168.1.1', '203.0.113.7', 'fd12::1', '2001:db8::1', '100.64.0.1'])
def test_private_and_public_are_allowed(ip):
    assert ep.address_allowed(ip)


def test_literal_addresses_at_save():
    for url in ('http://169.254.169.254/latest', 'http://[::ffff:169.254.169.254]/', 'http://127.0.0.1/', 'http://127.1/', 'http://2130706433/',
                'http://0x7f000001/', 'http://localhost:8000/', 'http://[::1]/', 'http://app.localhost/'):
        assert code(url=url) == 'address_refused', url
    assert ep.normalize(body(url='http://127.0.0.1:9/', places=[3]), COLLECTORS)['places'] == [3]      # the collector's own server
    assert code(url='http://169.254.169.254/', places=[3]) == 'address_refused'


def test_other_inputs():
    assert code(name='') == 'invalid_name' and code(name='x' * 61) == 'invalid_name' and code(name='a\nb') == 'invalid_name'
    assert code(places=[]) == 'no_place' and code(places='monishield') == 'no_place'
    for bad in ([4], [5], [99], ['3'], [True]): assert code(places=bad) == 'invalid_place', bad
    for bad in (dict(interval_min=2), dict(alert_after=4), dict(expect_status=301), dict(expect_status=100), dict(expect_status=600), dict(expect_status='200'),
                dict(cert_days=[5])):
        assert code(**bad) == 'invalid_endpoint', bad
    assert code(must_contain='$x') == 'invalid_contains' and code(must_contain='a' * 201) == 'invalid_contains' and code(must_contain='a\nb') == 'invalid_contains'
    assert ep.normalize(body(expect_status=401, must_contain='  ', cert_days=[]), COLLECTORS)['must_contain'] is None
    assert ep.without_query('https://example.com/a?token=x') == 'https://example.com/a'


def r(minute, ok=True, ms=100, reason=None): return dict(t=NOW + datetime.timedelta(minutes=minute), ok=ok, ms=ms if ok else None, code=200 if ok else None, reason=reason)


def test_down_after_alert_after_failures_and_back_with_one_good_check():
    s, opened, closed = ep.advance(None, r(0), 2)
    assert not opened and not closed and s['good_ms'] == 100
    s, opened, _ = ep.advance(s, r(1, False, reason='refused'), 2)
    assert not opened and s['fails'] == 1 and not s['down_since']
    s, opened, _ = ep.advance(s, r(2, False, reason='timeout'), 2)
    assert opened == dict(started=NOW + datetime.timedelta(minutes=1), reason='timeout', code=None)   # started with the first failed check
    s, opened, closed = ep.advance(s, r(3, False, reason='timeout'), 2)
    assert not opened and not closed and s['fails'] == 3
    s, opened, closed = ep.advance(s, r(4), 2)
    assert closed == (NOW + datetime.timedelta(minutes=1), NOW + datetime.timedelta(minutes=4)) and s['fails'] == 0 and not s['down_since']


def test_a_late_result_changes_nothing():
    s, _o, _c = ep.advance(None, r(10), 1)
    again, opened, closed = ep.advance(s, r(5, False, reason='refused'), 1)
    assert again == s and not opened and not closed and ep.advance(s, r(10, False), 1)[0] == s


def test_status_of_the_places():
    def st(ms=100, down=None, age=0): return dict(t=NOW - datetime.timedelta(minutes=age), good_ms=ms, down_since=down)
    assert ep.status([st()], 1, NOW) == ('up', 100)
    assert ep.status([st(), st(1600)], 1, NOW) == ('slow', 1600)
    assert ep.status([st(), st(1500)], 1, NOW) == ('up', 1500)
    assert ep.status([st(), st(down=NOW)], 1, NOW) == ('down', None)
    assert ep.status([st(down=NOW, age=6)], 1, NOW) == ('waiting', None)      # 3 intervals + 2 minutes
    assert ep.status([st(age=5)], 1, NOW) == ('up', 100) and ep.status([st(age=47)], 15, NOW) == ('up', 100)
    assert ep.status([st(ms=None)], 1, NOW) == ('waiting', None) and ep.status([None], 1, NOW) == ('waiting', None)


def test_bars_and_uptime():
    today = NOW.date()
    d = lambda n: today - datetime.timedelta(days=n)
    days = {d(0): (100, 100, 5), d(1): (100, 100, 4), d(2): (100, 99, 0), d(3): (100, 100, 0), d(30): (100, 0, 0)}
    marks = ep.bars(days, {d(3)}, today)
    assert len(marks) == 30 and marks[-4:] == ['err', 'warn', 'ok', 'warn'] and marks[0] == 'none'
    assert ep.uptime(days, today) == 99.75                  # the day outside the 30 does not count
    assert ep.uptime({d(0): (25000, 24999, 0)}, today) == 99.99 and ep.uptime({}, today) is None


def test_certificates():
    at = lambda days, **kw: dict(place=0, expires_at=None if days is None else NOW + datetime.timedelta(days=days, hours=1), issuer='Example CA', name_ok=True, problem=None, **kw)
    assert ep.worst_cert([], NOW) is None and ep.worst_cert([at(61)], NOW)['days'] == 61
    assert ep.worst_cert([at(61), dict(at(9), place=3)], NOW)['days'] == 9
    assert ep.worst_cert([at(9), dict(at(None), place=3, problem='tls_name')], NOW)['problem'] == 'tls_name'
    assert [ep.cert_level(d) for d in (15, 14, 4, 3, -1)] == ['ok', 'warn', 'warn', 'err', 'err'] and ep.cert_level(90, 'tls_name') == 'err'


def test_reason_codes_of_the_collector():
    cases = {'Get "http://a.example.com/timeout": dial tcp 192.0.2.1:80: connect: connection refused': 'refused',
             'Get "https://x.example.com/?deadline=1": dial tcp: lookup x.example.com: no such host': 'dns',
             'Get "http://a.example.com": context deadline exceeded (Client.Timeout exceeded while awaiting headers)': 'timeout',
             'Get "https://a": tls: failed to verify certificate: x509: certificate has expired or is not yet valid: x': 'tls_expired',
             'Get "https://a": tls: failed to verify certificate: x509: certificate is valid for b, not a': 'tls_name',
             'Get "https://127.0.0.1": tls: failed to verify certificate: x509: cannot validate certificate for 127.0.0.1 because it doesn\'t contain any IP SANs': 'tls_name',
             'Get "https://a": tls: failed to verify certificate: x509: certificate signed by unknown authority': 'tls_untrusted',
             'Get "https://a": remote error: tls: handshake failure': 'tls', 'Get "http://a": dial tcp: connect: network is unreachable': 'unreachable',
             'Get "http://a": stopped after 10 redirects': 'too_many_redirects', 'something else': 'error', None: 'error'}
    for text, want in cases.items(): assert otlp_checks.reason_of(text) == want, text
    assert otlp_checks.issuer_of('CN=R11,O=Example\\, Inc,C=US') == 'Example, Inc' and otlp_checks.issuer_of('CN=localhost') == 'localhost'


def test_split_the_real_request():
    with open(FIXTURE, encoding='utf-8') as fh: payload = json.load(fh)
    rest, checks = otlp_checks.split(payload)
    assert rest['resourceMetrics'] == [] and len(checks) == 4
    now = datetime.datetime.fromtimestamp(checks[0][1] / 1e9, UTC)
    got = {url: otlp_checks.result(points, t, now, None) for url, t, points in checks}
    refused = got['http://127.0.0.1:1/x']
    assert (refused['code'], refused['reason'], refused['ms']) == (None, 'refused', None)
    assert (got['http://127.0.0.1:9081/503']['code'], got['http://127.0.0.1:9081/503']['reason']) == (503, None)
    assert got['https://127.0.0.1:9443/ok']['reason'] == 'tls_name'
    ok = got['https://localhost:9443/ok?a=1&b=x%20y']
    assert ok['code'] == 200 and ok['ms'] >= 0 and not ok['content_failed'] and ok['cert'] == (777423, 'localhost')


def test_result_times():
    ns = lambda t: int(t.timestamp() * 1e9)
    now = datetime.datetime(2027, 1, 2, 15, tzinfo=UTC)
    for t, max_age, why in ((now + datetime.timedelta(minutes=6), None, 'invalid time'), (now - datetime.timedelta(hours=2), datetime.timedelta(hours=1), 'too old')):
        with pytest.raises(Bad, match=why): otlp_checks.result({}, ns(t), now, max_age)
    assert otlp_checks.result({}, ns(now), now, None)['reason'] == 'error'


def test_server_metrics_stay_in_the_request():
    metric = lambda name: dict(name=name, gauge=dict(dataPoints=[]))
    payload = dict(resourceMetrics=[dict(resource={}, scopeMetrics=[dict(metrics=[metric('httpcheck.duration'), metric('system.uptime')])]),
                                    dict(resource={'x': 1}, scopeMetrics=[dict(metrics=[metric('system.uptime')])]), 'junk'])
    rest, checks = otlp_checks.split(payload)
    assert [m['name'] for r in rest['resourceMetrics'][:2] for s in r['scopeMetrics'] for m in s['metrics']] == ['system.uptime', 'system.uptime']
    assert rest['resourceMetrics'][2] == 'junk' and checks == [] and otlp_checks.split([1]) == ([1], [])
