"""The HTTP check of this server (infrastructure/http_check.py) against local servers. The loopback rule is lifted with
`allow_loopback`, which the application never passes; certificates are made here and trusted through the checker's test-only context."""
import datetime, ipaddress, socket, ssl, threading, time

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from monishield.domain import endpoints
from monishield.infrastructure import http_check

UTC = datetime.timezone.utc


class Server:
    """A TCP server that gives each connection to `handle(connection, request path)`; `requests` = the request heads it got."""

    def __init__(self, handle, tls=None, host='127.0.0.1'):
        self.handle, self.tls, self.requests, self.accepted = handle, tls, [], 0
        self.sock = socket.socket()
        self.sock.bind((host, 0))
        self.sock.listen(16)
        self.port = self.sock.getsockname()[1]
        threading.Thread(target=self._accept, daemon=True).start()

    def url(self, path='/', host='127.0.0.1'): return f"{'https' if self.tls else 'http'}://{host}:{self.port}{path}"

    def _accept(self):
        while True:
            try: conn, _ = self.sock.accept()
            except OSError: return
            self.accepted += 1
            threading.Thread(target=self._one, args=(conn,), daemon=True).start()

    def _one(self, conn):
        try:
            conn.settimeout(5)
            if self.tls: conn = self.tls.wrap_socket(conn, server_side=True)
            head = b''
            while b'\r\n\r\n' not in head:
                chunk = conn.recv(4096)
                if not chunk: return
                head += chunk
            self.requests.append(head.decode('latin-1'))
            self.handle(conn, head.split()[1].decode())
        except (OSError, ssl.SSLError): pass
        finally: conn.close()

    def close(self): self.sock.close()


def answer(conn, status='200 OK', body=b'Welcome to the shop', headers=''):
    conn.sendall(f'HTTP/1.1 {status}\r\nContent-Length: {len(body)}\r\nConnection: close\r\n{headers}\r\n'.encode() + body)


def routes(conn, path):
    if path == '/503': answer(conn, '503 Service Unavailable')
    elif path == '/loop': answer(conn, '302 Found', b'', 'Location: /loop\r\n')
    elif path == '/moved': answer(conn, '301 Moved', b'', 'Location: /ok?token=secret\r\n')
    elif path == '/metadata': answer(conn, '302 Found', b'', 'Location: http://169.254.169.254/latest/meta-data/\r\n')
    elif path == '/file': answer(conn, '302 Found', b'', 'Location: file:///etc/passwd\r\n')
    elif path == '/big': answer(conn, body=b'x' * (http_check.MAX_BODY + 100) + b'needle')
    elif path == '/garbage': conn.sendall(b'this is not HTTP\r\n\r\n')
    else: answer(conn)


@pytest.fixture
def web():
    s = Server(routes)
    yield s
    s.close()


def check(url, expect=200, contains=None, loopback=True, **kw): return http_check.HttpChecker(**kw).check(url, expect, contains, allow_loopback=loopback)


def test_up_with_the_plain_request(web):
    r = check(web.url('/ok?a=1'), contains='Welcome')
    assert r['ok'] and r['code'] == 200 and r['reason'] is None and r['ms'] >= 0 and r['cert'] is None
    head = web.requests[0]
    assert head.startswith('GET /ok?a=1 HTTP/1.1\r\n') and f'Host: 127.0.0.1:{web.port}\r\n' in head and 'User-Agent: MoniShield-Check\r\n' in head
    assert 'Cookie' not in head and 'Accept-Encoding' not in head


def test_the_loopback_rule(web):
    for url in (web.url(), web.url(host='localhost')):
        r = check(url, loopback=False)
        assert (r['ok'], r['reason'], r['code']) == (False, 'blocked', None)
    assert web.accepted == 0                                # refused before any connection


def test_status_text_and_size(web):
    r = check(web.url('/503'))
    assert (r['reason'], r['code'], r['ok']) == ('status', 503, False)
    assert check(web.url('/503'), expect=503)['ok']
    assert check(web.url(), contains='Goodbye')['reason'] == 'content'
    assert check(web.url('/big'), contains='needle')['reason'] == 'content'      # read up to 256 KB only
    assert check(web.url('/garbage'))['reason'] == 'error'


def test_redirects_are_followed_and_checked_again(web):
    assert check(web.url('/moved'))['ok'] and web.requests[-1].startswith('GET /ok?token=secret ')
    assert check(web.url('/loop'))['reason'] == 'too_many_redirects'
    assert web.accepted == 2 + http_check.MAX_REDIRECTS + 1
    r = check(web.url('/metadata'))
    assert (r['reason'], r['code']) == ('blocked', None)
    assert check(web.url('/file'))['reason'] == 'blocked'


def test_every_resolved_address_must_be_allowed_and_is_the_one_used(web):
    def resolver(addresses, calls):
        def look(host, port, **kw):
            calls.append(host)
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, '', (a, port)) for a in addresses]
        return look
    calls = []
    assert check(web.url(host='app.example.com'), resolver=resolver(['127.0.0.1'], calls))['ok']
    assert calls == ['app.example.com'] and f'Host: app.example.com:{web.port}\r\n' in web.requests[0]     # one lookup, the name in Host
    r = check(web.url(host='app.example.com'), resolver=resolver(['127.0.0.1', '169.254.169.254'], []))
    assert r['reason'] == 'blocked' and web.accepted == 1
    assert check('http://nowhere.example.com/', resolver=resolver([], []))['reason'] == 'dns'
    assert check('http://10.0.0.1/', resolver=lambda *a, **k: (_ for _ in ()).throw(socket.gaierror()))['reason'] == 'dns'


def test_a_public_site_cannot_redirect_to_an_internal_one(monkeypatch):
    def handle(conn, path): answer(conn, '302 Found', headers=f'Location: http://internal.example.com:{inner.port}/\r\n')
    asked = []
    def secret(conn, path): asked.append(path); answer(conn)
    inner, outer = Server(secret), Server(handle)
    look = lambda host, port, **kw: [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('127.0.0.2' if host.startswith('internal') else '127.0.0.1', port))]   # noqa: E731
    inner.sock.close(); inner = Server(secret, host='127.0.0.2')
    try:
        assert check(outer.url(host='shop.example.com'), resolver=look)['ok'] and asked == ['/']   # internal to internal is fine
        monkeypatch.setattr(http_check.rules, 'address_public', lambda ip: ip == '127.0.0.1')
        assert check(outer.url(host='shop.example.com'), resolver=look)['reason'] == 'blocked' and asked == ['/']
    finally: inner.close(); outer.close()


def test_public_addresses():
    pub = endpoints.address_public
    assert pub('198.41.0.4') and pub('2606:4700::1111') and pub('::ffff:198.41.0.4')
    assert not any(pub(a) for a in ('10.0.0.1', '172.16.0.1', '192.168.1.1', '100.64.0.1', '127.0.0.1', 'fd00::1', '::1', '::ffff:10.0.0.1', 'x'))


def test_refused_connection():
    s = socket.socket(); s.bind(('127.0.0.1', 0)); port = s.getsockname()[1]; s.close()
    assert check(f'http://127.0.0.1:{port}/')['reason'] == 'refused'


@pytest.mark.parametrize('what', ['silent', 'drip header', 'drip body', 'dns'])
def test_one_budget_for_everything(what):
    def handle(conn, path):
        if what == 'silent': time.sleep(3); return
        conn.sendall(b'HTTP/1.1 200 OK\r\n' if what == 'drip header' else b'HTTP/1.1 200 OK\r\nContent-Length: 1000\r\n\r\n')
        for _ in range(60):
            conn.sendall(b'X-A: 1\r\n' if what == 'drip header' else b'a')
            time.sleep(0.05)
    server = Server(handle)
    slow_dns = dict(resolver=lambda *a, **k: time.sleep(3) or []) if what == 'dns' else {}
    t = time.monotonic()
    r = check(server.url(), contains='needle' if what == 'drip body' else None, timeout=0.5, **slow_dns)
    assert r['reason'] == 'timeout' and not r['ok'] and time.monotonic() - t < 2
    server.close()


# Certificates
def make_key(): return ec.generate_private_key(ec.SECP256R1())


def make_cert(cn, issuer_cert, issuer_key, key, names=(), days=(-1, 60), ca=False):
    now = datetime.datetime.now(UTC)
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn), x509.NameAttribute(NameOID.ORGANIZATION_NAME, 'Example Org')])
    b = (x509.CertificateBuilder().subject_name(subject).issuer_name(issuer_cert.subject if issuer_cert else subject).public_key(key.public_key())
         .serial_number(x509.random_serial_number()).not_valid_before(now + datetime.timedelta(days=days[0])).not_valid_after(now + datetime.timedelta(days=days[1]))
         .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True))
    if ca:
        b = b.add_extension(x509.KeyUsage(False, False, False, False, False, True, True, False, False), critical=True)
    if names:
        b = b.add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address(n)) if n[0].isdigit() else x509.DNSName(n) for n in names]), critical=False)
    b = b.add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
    b = b.add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(issuer_key.public_key()), critical=False)
    return b.sign(issuer_key, hashes.SHA256())


@pytest.fixture(scope='module')
def pki(tmp_path_factory):
    tmp = tmp_path_factory.mktemp('pki')
    ca_key = make_key()
    ca = make_cert('Test CA', None, ca_key, ca_key, ca=True, days=(-100, 400))
    (tmp / 'ca.pem').write_bytes(ca.public_bytes(serialization.Encoding.PEM))

    def server(name, signed=True, **kw):
        key = make_key()
        cert = make_cert('site', ca if signed else None, ca_key if signed else key, key, **kw)
        (tmp / f'{name}.pem').write_bytes(cert.public_bytes(serialization.Encoding.PEM) + key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(tmp / f'{name}.pem')
        return Server(routes, tls=ctx)
    return server, lambda: ssl.create_default_context(cafile=str(tmp / 'ca.pem'))


def test_a_good_certificate(pki):
    server, context = pki
    s = server('good', names=('127.0.0.1',), days=(-1, 61))
    r = check(s.url(), context=context)
    assert r['ok'] and r['cert']['issuer'] == 'Example Org' and r['cert']['name_ok'] and r['cert']['problem'] is None
    assert 60 < (r['cert']['expires_at'] - datetime.datetime.now(UTC)).total_seconds() / 86400 <= 61
    s.close()


@pytest.mark.parametrize('kind,reason,kw', [('expired', 'tls_expired', dict(names=('127.0.0.1',), days=(-30, -2))),
                                            ('wrong name', 'tls_name', dict(names=('other.example.com',))),
                                            ('self-signed', 'tls_untrusted', dict(names=('127.0.0.1',), signed=False))])
def test_bad_certificates_are_read_without_a_request(pki, kind, reason, kw):
    server, context = pki
    s = server(kind.replace(' ', '-'), **kw)
    r = check(s.url(), context=context)
    assert (r['ok'], r['reason'], r['code']) == (False, reason, None)
    assert r['cert']['problem'] == reason and r['cert']['expires_at'] and r['cert']['issuer'] == 'Example Org' and r['cert']['name_ok'] == (reason != 'tls_name')
    assert s.requests == []                                 # nothing was sent, not even on the second handshake
    s.close()


def test_the_certificate_of_the_configured_host_only(pki, web):
    server, context = pki
    s = server('hop', names=('127.0.0.1',))
    to_https = Server(lambda c, p: answer(c, '302 Found', b'', f'Location: {s.url()}\r\n'))
    r = check(to_https.url(), context=context)
    assert r['ok'] and r['cert'] is None                    # an http address has "No TLS", whatever it redirects to
    assert check(s.url().replace('https', 'https', 1), context=context)['cert']
    assert check(web.url().replace('http:', 'https:'), context=context)['reason'] == 'tls'
    s.close(); to_https.close()


def test_names_and_hops():
    for bad in ('ftp://example.com/', 'https://user@example.com/', 'https://example.com:0/', 'gopher://x', 'http://' + 'a' * 3000):
        with pytest.raises(http_check.Refused): http_check.split(bad)
    assert http_check.split('HTTPS://bücher.example.com/a b?q="x"') == ('https', 'xn--bcher-kva.example.com', 443, 'xn--bcher-kva.example.com', '/a%20b?q=%22x%22')
