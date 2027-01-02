"""One check of an endpoint from this server (docs/14-endpoints.md). An admin gives the addresses, so:

- the name is resolved once per hop, the check is refused when ANY resolved address is not allowed (domain/endpoints.py), and the
  connection goes to a checked address itself, with the original name for SNI, Host and certificate verification (no second lookup,
  so a name cannot change its answer in between);
- redirects are followed at most 5 times and every hop is checked the same way; only http and https; an address on the internet
  cannot redirect the check to an internal one;
- one time budget for everything: a watchdog shuts the connection down, so an answer that drips in cannot hold a thread;
- no proxy from the environment, no cookies; the body is read only when a text must be in it (at most 256 KB).

Nothing of the answer is kept, logged or returned but the status code, the time and the certificate's dates and issuer. The result
holds a reason code, never an error text (those hold addresses)."""
import datetime, errno, http.client, ipaddress, socket, ssl, threading, time, urllib.parse

from cryptography import x509
from cryptography.x509.oid import NameOID

from monishield.domain import endpoints as rules

TIMEOUT = 10.0
MAX_REDIRECTS, MAX_BODY, MAX_LOCATION = 5, 256 * 1024, 2000
USER_AGENT = 'MoniShield-Check'
REDIRECTS = (301, 302, 303, 307, 308)
UNREACHABLE = (errno.ENETUNREACH, errno.EHOSTUNREACH, errno.ENETDOWN, errno.EHOSTDOWN, errno.EADDRNOTAVAIL)
_SAFE = "/%:=&?~#+!$'()*,;@[]-._"


class Refused(Exception):
    """A check that ends with a reason code."""
    def __init__(self, reason): super().__init__(reason); self.reason = reason


class Budget:
    """The time left for one check, and the watchdog that shuts its connections down when it is used up."""
    def __init__(self, seconds):
        self.end, self.expired, self.sockets, self.lock = time.monotonic() + seconds, False, [], threading.Lock()
        self.timer = threading.Timer(seconds, self._expire)
        self.timer.daemon = True
        self.timer.start()

    def left(self):
        s = self.end - time.monotonic()
        if s <= 0 or self.expired: raise Refused('timeout')
        return s

    def watch(self, sock):
        """A copy of the descriptor, because wrapping in TLS (and http.client) take the socket object away."""
        with self.lock: self.sockets.append(sock.dup())

    def _expire(self):
        with self.lock:
            self.expired = True
            for s in self.sockets:
                try: s.shutdown(socket.SHUT_RDWR)
                except OSError: pass

    def close(self):
        self.timer.cancel()
        with self.lock:
            for s in self.sockets: s.close()
            self.sockets = []


def split(url):
    """One hop -> (scheme, host, port, netloc, path with query). Refused('blocked') for anything but http and https."""
    try:
        p = urllib.parse.urlsplit(url)
        host, port = p.hostname, p.port
        if p.scheme.lower() not in ('http', 'https') or not host or '@' in p.netloc or port == 0 or len(url) > MAX_LOCATION: raise Refused('blocked')
        if ':' not in host: host = host.encode('idna').decode('ascii')
    except (ValueError, UnicodeError): raise Refused('blocked') from None
    netloc = (f'[{host}]' if ':' in host else host) + (f':{port}' if port else '')
    target = urllib.parse.quote(p.path or '/', safe=_SAFE) + ('?' + urllib.parse.quote(p.query, safe=_SAFE) if p.query else '')
    return p.scheme.lower(), host, port or (443 if p.scheme.lower() == 'https' else 80), netloc, target


def name_matches(cert, host):
    try: san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    except x509.ExtensionNotFound: return False
    try: return ipaddress.ip_address(host) in san.get_values_for_type(x509.IPAddress)
    except ValueError: pass
    host = host.lower().rstrip('.')
    for name in (n.lower().rstrip('.') for n in san.get_values_for_type(x509.DNSName)):
        if name == host or (name.startswith('*.') and '.' in host and host.split('.', 1)[1] == name[2:]): return True
    return False


def read_cert(der, host, problem=None):
    """-> dict(expires_at (aware), issuer, name_ok, problem) or None."""
    try:
        cert = x509.load_der_x509_certificate(der)
        named = cert.issuer.get_attributes_for_oid(NameOID.ORGANIZATION_NAME) or cert.issuer.get_attributes_for_oid(NameOID.COMMON_NAME)
        expires = getattr(cert, 'not_valid_after_utc', None) or cert.not_valid_after.replace(tzinfo=datetime.timezone.utc)
        return dict(expires_at=expires, issuer=str(named[0].value)[:100] if named else None, name_ok=name_matches(cert, host), problem=problem)
    except Exception: return None   # noqa: BLE001  a certificate that cannot be read


class HttpChecker:
    def __init__(self, timeout=TIMEOUT, context=ssl.create_default_context, resolver=socket.getaddrinfo):
        self.timeout, self.context, self.resolver = timeout, context, resolver   # the last two are replaced by tests only

    def check(self, url, expect_status, must_contain, allow_loopback=False):
        """-> dict(ok, ms, code, reason, cert). `ms` = until the headers of the final answer; None when there was none."""
        budget, out = Budget(self.timeout), dict(ok=False, ms=None, code=None, reason=None, cert=None)
        try: self._run(budget, url, expect_status, must_contain, allow_loopback, out)
        except Refused as e: out['reason'] = e.reason
        except (TimeoutError, socket.timeout): out['reason'] = 'timeout'
        except ssl.SSLError: out['reason'] = 'tls'
        except ConnectionRefusedError: out['reason'] = 'refused'
        except OSError as e: out['reason'] = 'unreachable' if e.errno in UNREACHABLE else 'error'
        except Exception: out['reason'] = 'error'   # noqa: BLE001  a broken answer; the text could hold the address
        finally: budget.close()
        if budget.expired and not out['ok']: out['reason'] = 'timeout'   # what the shut-down connection raised does not matter
        return out

    def _run(self, budget, url, expect_status, must_contain, allow_loopback, out):
        start, public = time.monotonic(), False
        for hop in range(MAX_REDIRECTS + 1):
            scheme, host, port, netloc, target = split(url)
            addresses = self._resolve(budget, host, port)
            if not all(rules.address_allowed(a[1][0], allow_loopback) for a in addresses): raise Refused('blocked')
            if hop == 0: public = all(rules.address_public(a[1][0]) for a in addresses)
            elif public and not all(rules.address_public(a[1][0]) for a in addresses): raise Refused('blocked')   # a site on the internet must not send us to an internal one
            stream, address = self._connect(budget, addresses)
            try:
                if scheme == 'https':
                    stream = self._tls(budget, stream, address, host, out, first=hop == 0)
                conn = http.client.HTTPConnection(host, port)
                conn.sock = stream
                stream.settimeout(budget.left())
                conn.putrequest('GET', target, skip_host=True, skip_accept_encoding=True)
                for name, value in (('Host', netloc), ('User-Agent', USER_AGENT), ('Accept', '*/*'), ('Connection', 'close')): conn.putheader(name, value)
                conn.endheaders()
                resp = conn.getresponse()
                budget.left()
                location = resp.getheader('location')
                if resp.status in REDIRECTS and location:
                    url = urllib.parse.urljoin(url, location)
                    resp.close()
                    continue
                out['ms'], out['code'] = int((time.monotonic() - start) * 1000), resp.status
                if resp.status != expect_status: out['reason'] = 'status'
                elif must_contain and not self._contains(budget, resp, must_contain.encode()): out['reason'] = 'content'
                else: out['ok'] = True
                resp.close()
                return
            finally: stream.close()
        raise Refused('too_many_redirects')

    def _resolve(self, budget, host, port):
        """-> [(family, sockaddr)]. The lookup runs aside, so that a slow name server cannot use more than the budget."""
        found = []

        def look():
            try: found.append(self.resolver(host, port, type=socket.SOCK_STREAM))
            except (OSError, UnicodeError): found.append([])
        t = threading.Thread(target=look, name='check-dns', daemon=True)
        t.start()
        t.join(budget.left())
        if not found: raise Refused('timeout')
        if not found[0]: raise Refused('dns')
        return [(a[0], a[4]) for a in found[0]]

    def _connect(self, budget, addresses):
        last = None
        for i, (family, address) in enumerate(addresses):
            left = budget.left()
            sock = socket.socket(family, socket.SOCK_STREAM)
            try:
                sock.settimeout(left / (len(addresses) - i))   # an address that does not answer leaves time for the next
                sock.connect(address)
                budget.watch(sock)
                return sock, (family, address)
            except OSError as e:
                sock.close()
                last = e
        raise last

    def _tls(self, budget, sock, address, host, out, first):
        """The verified handshake. When it fails on the first host of the address, a second one without verification, on the same
        checked address, only reads the certificate (no request is sent)."""
        try:
            sock.settimeout(budget.left())
            stream = self.context().wrap_socket(sock, server_hostname=host)
        except ssl.SSLCertVerificationError as e:
            sock.close()
            problem = 'tls_expired' if e.verify_code == 10 else 'tls_name' if e.verify_code in (62, 64) else 'tls_untrusted'
            if first:
                cert = self._peek(budget, address, host)
                out['cert'] = dict(cert or dict(expires_at=None, issuer=None, name_ok=problem != 'tls_name'), problem=problem)
            raise Refused(problem) from None
        except BaseException:
            sock.close()
            raise
        if first: out['cert'] = read_cert(stream.getpeercert(binary_form=True), host)
        return stream

    def _peek(self, budget, address, host):
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE
        try:
            sock, _ = self._connect(budget, [address])
            with ctx.wrap_socket(sock, server_hostname=host) as stream: return read_cert(stream.getpeercert(binary_form=True), host)
        except (OSError, ssl.SSLError, Refused): return None

    def _contains(self, budget, resp, needle):
        data = b''
        while len(data) < MAX_BODY:
            budget.left()
            chunk = resp.read1(min(65536, MAX_BODY - len(data)))
            if not chunk: break
            data += chunk
            if needle in data: return True
        budget.left()
        return False
