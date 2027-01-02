"""Masking before anything is sent to an AI model (domain/masking.py): private values never leave, times and codes stay."""
import json, random, time, urllib.parse

import pytest

from monishield.domain import masking
from monishield.domain.masking import mask

# private values planted into lines: every one must be gone from what is sent, in every writing
PRIVATE = {
    'ip': ['203.0.113.42', '10.20.30.40', '172.16.254.3', '2001:db8:85a3::8a2e:370:7334', 'fe80::1ff:fe23:4567:890a'],
    'email': ['rina.w@shop-corp.co.id', 'john+billing@acme-pay.io', 'ops@intranet'],
    'host': ['db-primary.prod.acme.internal', 'api.acmepay.io', 'mail01.acme.co.id'],
    'mac': ['3c:22:fb:11:22:33', 'A4-83-E7-9C-01-BB'],
    'id': ['550e8400-e29b-41d4-a716-446655440000', '9f86d081884c7d659a2feaa0c55ad015', '884213907'],
    'phone': ['+62 812-3456-7890', '0812-3344-5566'],
    'card': ['4111 1111 1111 1111', '5500005555555559'],
    'secret': ['S3cr3t!Passw0rd', 'eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.dBjftJeZ4CVPmB92K27uhbUJU1p1r', 'sk-test-9aXk2LmQp7RtVw3Z', 'Zm9vYmFyYmF6cXV4MTIzNA=='],
    'user': ['budi.santoso', 'siti_rahayu'],
}
KEY_OF = dict(secret='password', user='username')
USER_ONLY = ('user', 'secret')   # found by their key, not by their shape


def writings(kind, value):
    """One private value as it can appear in a log line."""
    key = KEY_OF.get(kind, 'value')
    q = urllib.parse.quote(value, safe='')
    yield f'2026-12-30T14:03:11Z INFO {key}={value} status=200'
    yield json.dumps({'time': '2026-12-30T14:03:11Z', key: value, 'msg': 'done'})
    yield json.dumps({'msg': json.dumps({key: value})})                          # escaped JSON inside a string
    yield json.dumps({'log': json.dumps({'msg': json.dumps({key: value})})})     # escaped twice
    yield f'GET /search?{key}={q}&page=1 HTTP/1.1'
    yield f'GET /redirect?to={urllib.parse.quote(f"/x?{key}={q}", safe="")} HTTP/1.1'   # encoded twice


@pytest.mark.parametrize('kind,value', [(k, v) for k, values in PRIVATE.items() for v in values])
def test_no_writing_of_a_private_value_leaves(kind, value):
    for line in writings(kind, value):
        out = mask([line]).text(0)
        forms = {value, urllib.parse.quote(value, safe=''), json.dumps(value)[1:-1]}
        once = urllib.parse.unquote(out)
        for form in forms:
            assert form not in out and form not in once and form not in urllib.parse.unquote(once), (line, out)


def test_planted_values_in_random_lines():
    rnd = random.Random(7)
    everything = [(k, v) for k, values in PRIVATE.items() for v in values]
    templates = {'user': ['user={v} logged in', 'Failed password for {v} from host', '"username":"{v}"', 'open /home/{v}/data'],
                 'secret': ['password={v} accepted', 'Authorization: Bearer {v}', '"token": "{v}"', 'X-Api-Key: {v}']}
    plain = ['value={v};', 'call from {v} failed', '[{v}] done', '"v":"{v}"', 'x={v},y=2', '<{v}>', '{v}']
    for _ in range(200):
        picked = rnd.sample(everything, 5)
        lines = ['2026-12-30 14:03:11 ERROR ' + rnd.choice(templates.get(k, plain)).replace('{v}', v) for k, v in picked]
        lines.append('later: ' + ' / '.join(v for k, v in picked))   # the same values again, with no key before them
        sent = '\n'.join(mask(lines).texts())
        for _, v in picked: assert v not in sent, (lines, sent)


def test_same_value_same_replacement_and_same_shape():
    r = mask(['trx=88213 client=203.0.113.9 rina@shop.example', 'trx=88213 client=203.0.113.9 host web01.acme.io', 'trx=99001 client=203.0.113.77'])
    a, b, c = r.texts()
    assert a == 'trx=10001 client=192.0.2.1 user1@example.com'
    assert b == 'trx=10001 client=192.0.2.1 host host1.example.com'
    assert c == 'trx=10002 client=192.0.2.2'
    assert r.counts == dict(id=3, ip=3, email=1, host=1)
    assert r.unmask['10001'] == '88213' and r.unmask['192.0.2.1'] == '203.0.113.9'
    assert masking.unmask_text('client 192.0.2.1 and 192.0.2.10', r.unmask) == 'client 203.0.113.9 and 192.0.2.10'


def test_segments_mark_what_was_replaced():
    r = mask(['from 203.0.113.9 ok'])
    assert r.lines[0] == [['from ', None], ['192.0.2.1', 'ip'], [' ok', None]]


def test_many_addresses_use_the_three_documentation_ranges():
    r = mask([f'10.{n // 256}.{n % 256}.1' for n in range(600)])
    assert r.text(0) == '192.0.2.1' and r.text(254) == '198.51.100.1' and r.text(508) == '203.0.113.1'
    assert len(set(r.texts())) == 600


@pytest.mark.parametrize('line', [
    '2026-12-30T14:03:11.123456+07:00 INFO ready',
    '2026-12-30 14:03:11,123 WARN slow',
    '10/Oct/2026:13:55:36 +0700 "GET /index.html HTTP/1.1" 200 512 12ms',
    '30/12/2026 14:03:11|SEVERE|POST /pay/confirm|502|1840ms|card token expired',
    '30-12-26 02:19:14 JOB NIGHTLY-7 DONE RC=0',
    'Oct  9 13:55:36 ERROR: disk at 93%',
    '{"ts":1712345678.123,"time":1712345678901,"level":"info","status":201,"duration_ms":0.012345}',
    '1712345678 20261230T120000 20261230 took 45000ms, 512000 B, port 54321',
    'java.lang.NullPointerException at com.acme.pay.PayService.run(PayService.java:42)',
    'o.s.b.w.embedded.tomcat.TomcatWebServer : Tomcat started on port 8080, version 10.1.2',
    'org.springframework.web.servlet loaded app.py and config.yaml from nginx/1.25.3',
    'trx=-|client=-|-|-|-|queue checked, 0 waiting',
    'connect to localhost:5432 failed, retry in 5s',
])
def test_times_codes_versions_and_names_stay(line):
    assert mask([line]).text(0) == line


@pytest.mark.parametrize('line,gone', [
    ('server=nginx-7 down', 'nginx-7'), ('{"host":"db01"}', 'db01'), ('namespace: payments-prod', 'payments-prod'),
    ('Oct  9 13:55:36 web-01 sshd[1]: ok', 'web-01'), ('ip-10-0-12-9 joined', '10-0-12-9'), ('mongodb://app:p%40ss@mongo:27017/x', 'p%40ss'),
    ('GET /u?name=Rina%20Wijaya&lang=id', 'Rina%20Wijaya'), ('10.0.0.1 - rwijaya [10/Oct/2026:13:55:36 +0700] "GET / HTTP/1.1" 200 5', 'rwijaya'),
    ('open C:\\Users\\rwijaya\\file', 'rwijaya'), ('<password>hunter2x</password>', 'hunter2x'), ('mysql --password hunter2x -h x', 'hunter2x'),
    ('Set-Cookie: sid=abc123; Path=/', 'abc123'), ("{'pin': '4821'}", '4821'), ('password="my pa;ss word" next', 'pa;ss'),
    ('-----BEGIN PRIVATE KEY-----MIIEvQIBADANBg', 'MIIEvQ'), ('order_id=1712345678', '1712345678'), ('phone: 6281234567890', '6281234567890'),
    ('trx12345678 failed', '12345678'), ('Invalid user oracle from 203.0.113.5', 'oracle'),
])
def test_values_found_by_their_place(line, gone):
    assert gone not in mask([line]).text(0)


def test_known_names_are_replaced_wherever_they_stand():
    r = mask(['worker on appnode finished for rwijaya', 'APPNODE again'], known_hosts=['appnode', 'default'], known_users=['rwijaya'])
    assert 'appnode' not in ' '.join(r.texts()).lower() and 'rwijaya' not in r.text(0)


def test_a_line_is_masked_before_it_is_cut():
    line = 'x' * (masking.LINE_MAX - 8) + ' rina@shop.example end'
    out = mask([line]).text(0)
    assert len(out) <= masking.LINE_MAX and 'rina' not in out and 'shop' not in out
    long = 'y' * (masking.INPUT_MAX - 5) + 'rina@shop.example'   # the reader cut the line at INPUT_MAX: the end is not looked at, so not sent
    assert len(mask([long[:masking.INPUT_MAX]]).text(0)) <= masking.LINE_MAX


@pytest.mark.parametrize('unit', ['a', '1', 'a.', '1.', ':', '::1', '=', 'key=', '"', '\\"', '%25', '%', '@', 'a@', '/', 'a-', 'Bearer ', '://', '?a=', 'eyJa.',
                                  '1 ', '+1 ', 'password: ', '<a>', 'user ', 'A1_', 'http://a@', 'ff:'])
def test_time_grows_linearly(unit):
    line = (unit * (masking.INPUT_MAX // len(unit) + 1))[:masking.INPUT_MAX]
    start = time.perf_counter()
    mask([line])
    assert time.perf_counter() - start < 3


@pytest.mark.parametrize('line,value', [
    ('customer 1271010101900001 verified', '1271010101900001'),        # a national identity number in the range of epoch microseconds
    ('pay to account 1234567890 done', '1234567890'),                   # an account number in the range of epoch seconds
    ('transfer 1801234567890 accepted', '1801234567890'),
    ('card 2221000000000009 accepted', '2221000000000009'),
    ('mysql -u root -pHunter22 orders', 'Hunter22'),
    ('GET /invite/Ab3xY9kQ HTTP/1.1', 'Ab3xY9kQ'),
    ('user=Jane Doe login ok', 'Doe'),
])
def test_values_that_look_like_something_harmless(line, value):
    assert value not in mask([line]).text(0)


@pytest.mark.parametrize('line', [
    '1700000000.123 200 GET /', '{"ts":1700000000123,"a":1}', '{"startTimeUnixNano":"1700000000000000000"}',
    'type=SYSCALL msg=audit(1700000000.123:45)', 'created_at=1700000000 exp: 1700000001'])
def test_epoch_times_stay_where_a_time_is_expected(line):
    assert mask([line]).text(0) == line
