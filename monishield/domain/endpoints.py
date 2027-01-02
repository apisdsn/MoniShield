"""Endpoints & SSL (docs/14-endpoints.md): the rules of the addresses that are checked and of their results. Pure: no I/O.

An endpoint is checked from `places`: 'monishield' (this server, number 0) and/or registered collectors (their id). A state is kept
per endpoint and place; one endpoint status comes from the states of the places that reported recently."""
import datetime, ipaddress, math, re, socket, urllib.parse

from monishield.domain.errors import Fail

SELF = 'monishield'             # the place "this server" in the API; 0 in the store
INTERVALS, ALERT_AFTER, CERT_DAYS = (1, 5, 15), (1, 2, 3), (30, 14, 7, 3)
DEFAULT_CERT_DAYS = [14, 3]
MAX_ENDPOINTS, MAX_NAME, MAX_URL, MAX_CONTAINS = 100, 60, 500, 200
SLOW_MS = 1500                  # a good answer slower than this is "slow"
DAYS = 30                       # the bars and the uptime
CERT_WARN, CERT_ERR = 14, 3     # days left
STALE_EXTRA = datetime.timedelta(minutes=2)   # a place is "waiting" after 3 intervals plus this without a result
METADATA = {ipaddress.ip_address(a) for a in ('fd00:ec2::254', '100.100.100.200')}   # cloud metadata outside the link-local ranges
THIS_NET = ipaddress.ip_network('0.0.0.0/8')
# reasons of a failed check (the page turns each into a sentence; `status` comes with the code)
REASONS = ('refused', 'timeout', 'dns', 'unreachable', 'tls_expired', 'tls_name', 'tls_untrusted', 'tls', 'status', 'content', 'blocked', 'too_many_redirects', 'error')
_HOST = re.compile(r'[a-z0-9_]([a-z0-9_-]{0,62})?(\.[a-z0-9_]([a-z0-9_-]{0,62})?)*\.?')
_BAD_URL = set('"\'`\\$<>')     # `$` is expanded by the collector's configuration


def _bad(code, message): raise Fail(code, message)


# Addresses
def address_allowed(ip, allow_loopback=False):
    """May a check connect to this address? Private ranges are fine (internal hosts are the point); link-local (with the cloud
    metadata address), unspecified, multicast and reserved ranges never; loopback only where `allow_loopback` says so."""
    try: a = ipaddress.ip_address(str(ip).split('%')[0])
    except ValueError: return False
    if a.version == 6:
        if a.ipv4_mapped: a = a.ipv4_mapped
        elif a.sixtofour and not address_allowed(a.sixtofour): return False
    if a.is_loopback: return allow_loopback
    if a.is_link_local or a.is_unspecified or a.is_multicast or a.is_reserved or a in METADATA: return False
    return not (a.version == 4 and a in THIS_NET)


def address_public(ip):
    """Is this an address on the internet (not private, loopback or shared)? Only such an answer may follow a redirect of a public site."""
    try: a = ipaddress.ip_address(str(ip).split('%')[0])
    except ValueError: return False
    return (getattr(a, 'ipv4_mapped', None) or a).is_global


def literal(host):
    """The IP address a host text stands for without a lookup (also the short and hexadecimal IPv4 forms), or None."""
    try: return str(ipaddress.ip_address(host))
    except ValueError: pass
    if re.fullmatch(r'(0x[0-9a-f]+|\d+)(\.(0x[0-9a-f]+|\d+)){0,3}', host):
        try: return socket.inet_ntoa(socket.inet_aton(host))
        except OSError: return None
    return None


def parse_url(url):
    """The address as it is stored and requested -> (text, scheme, host, port). http/https only, no user or password, the fragment
    is dropped, a name outside ASCII becomes punycode. Fail('invalid_url') otherwise."""
    if not isinstance(url, str) or not url.strip(): _bad('invalid_url', 'Enter the address, for example https://www.example.com/.')
    u = url.strip()
    if len(u) > MAX_URL: _bad('invalid_url', f'The address is longer than {MAX_URL} characters.')
    if any(c.isspace() or not c.isprintable() or c in _BAD_URL for c in u): _bad('invalid_url', 'The address must not contain spaces, quotes, backslashes or "$".')
    try:
        p = urllib.parse.urlsplit(u)
        host, port = p.hostname, p.port
    except ValueError: _bad('invalid_url', 'The address is not valid.')
    scheme = p.scheme.lower()
    if scheme not in ('http', 'https'): _bad('invalid_url', 'The address must start with http:// or https://.')
    if '@' in p.netloc: _bad('invalid_url', 'The address must not contain a user name or password.')
    if not host: _bad('invalid_url', 'The address has no host name.')
    if port == 0: _bad('invalid_url', 'The port must be between 1 and 65535.')
    if ':' in host:
        if '%' in host or literal(host) is None: _bad('invalid_url', 'The address is not valid.')
        netloc = f'[{host}]'
    else:
        try: host = host.encode('idna').decode('ascii').lower()
        except UnicodeError: _bad('invalid_url', 'The host name is not valid.')
        if len(host) > 253 or not _HOST.fullmatch(host): _bad('invalid_url', 'The host name is not valid.')
        netloc = host
    if port is not None: netloc += f':{port}'
    safe = "/%:=&?~#+!()*,;@[]-._"
    text = f'{scheme}://{netloc}{urllib.parse.quote(p.path or "/", safe=safe)}'
    if p.query: text += '?' + urllib.parse.quote(p.query, safe=safe)
    if len(text) > MAX_URL: _bad('invalid_url', f'The address is longer than {MAX_URL} characters.')
    return text, scheme, host, port or (443 if scheme == 'https' else 80)


def without_query(url):
    """For users who are not admins, and for places where a token in the query must not appear."""
    return url.split('?', 1)[0]


def host_of(url): return urllib.parse.urlsplit(url).netloc


# Definition
def choices(collectors):
    """The collectors that can check (not a Kubernetes one: its DaemonSet would check once per node; not a revoked one)."""
    return [c for c in collectors if c['platform'] != 'kubernetes' and c['status'] != 'revoked']


def _int(body, key, default, allowed, message):
    v = body.get(key)
    v = default if v is None else v
    if isinstance(v, bool) or not isinstance(v, int) or v not in allowed: _bad('invalid_endpoint', message)
    return v


def normalize(body, collectors):
    """Input of the Add and Edit dialogs -> the definition to store, or Fail. `collectors` = all registered collectors."""
    name = (body.get('name') or '').strip() if isinstance(body.get('name'), str) else ''
    if not name or len(name) > MAX_NAME or not name.isprintable(): _bad('invalid_name', f'The name must be 1–{MAX_NAME} characters.')
    url, _scheme, host, _port = parse_url(body.get('url'))
    ids = {c['id'] for c in choices(collectors)}
    places = body.get('places')
    if not isinstance(places, list) or not places: _bad('no_place', 'Choose at least one place to check from.')
    if not all(p == SELF or (isinstance(p, int) and not isinstance(p, bool) and p in ids) for p in places):
        _bad('invalid_place', 'A chosen collector cannot check endpoints.')
    places = ([SELF] if SELF in places else []) + sorted({p for p in places if p != SELF})
    ip = literal(host)
    loopback = SELF not in places
    if (ip is not None and not address_allowed(ip, loopback)) or (not loopback and (host.rstrip('.') == 'localhost' or host.rstrip('.').endswith('.localhost'))):
        _bad('address_refused', 'This address cannot be checked: link-local, metadata, multicast and reserved addresses are refused, and MoniShield cannot check its own loopback address.')
    expect = _int(body, 'expect_status', 200, range(200, 600), 'The expected status must be 200–299 or 400–599.')
    if 300 <= expect < 400: _bad('invalid_endpoint', 'The expected status must be 200–299 or 400–599.')
    contains = body.get('must_contain')
    contains = contains.strip() if isinstance(contains, str) else ''
    if len(contains) > MAX_CONTAINS or '$' in contains or (contains and not contains.isprintable()):
        _bad('invalid_contains', f'The expected text is at most {MAX_CONTAINS} characters, on one line and without "$".')
    days = body.get('cert_days')
    days = DEFAULT_CERT_DAYS if days is None else days
    if not isinstance(days, list) or not all(isinstance(d, int) and d in CERT_DAYS for d in days): _bad('invalid_endpoint', 'Certificate alerts can be 30, 14, 7 or 3 days.')
    return dict(name=name, url=url, places=places, interval_min=_int(body, 'interval_min', 1, INTERVALS, 'The interval must be 1, 5 or 15 minutes.'),
                alert_after=_int(body, 'alert_after', 2, ALERT_AFTER, 'Alert after 1, 2 or 3 failed checks.'), expect_status=expect,
                must_contain=contains or None, cert_days=sorted(set(days), reverse=True))


def place_number(place): return 0 if place == SELF else int(place)


# Results
def advance(state, result, alert_after):
    """The state of one endpoint at one place after a check. result = dict(t, ok, ms, code, reason).
    -> (state, opened, closed): opened = dict(started, reason, code), closed = (started, ended). A result that is not newer than the
    state's last one changes nothing (it is a late one from a collector's queue)."""
    if state and result['t'] <= state['t']: return state, None, None
    s = dict(state or dict(fails=0, first_fail=None, good_t=None, good_ms=None, down_since=None))
    s.update(t=result['t'], ok=result['ok'], ms=result['ms'], code=result['code'], reason=result['reason'])
    opened = closed = None
    if result['ok']:
        if s['down_since']: closed = (s['down_since'], result['t'])
        s.update(fails=0, first_fail=None, down_since=None, good_t=result['t'], good_ms=result['ms'])
    else:
        s['fails'] += 1
        s['first_fail'] = s['first_fail'] or result['t']
        if s['fails'] >= alert_after and not s['down_since']:
            s['down_since'] = s['first_fail']   # the outage started with the first failed check of this run
            opened = dict(started=s['first_fail'], reason=result['reason'], code=result['code'])
    return s, opened, closed


def fresh(state, interval_min, now): return bool(state) and now - state['t'] <= datetime.timedelta(minutes=3 * interval_min) + STALE_EXTRA


def status(states, interval_min, now):
    """-> ('up' | 'slow' | 'down' | 'waiting', milliseconds or None) from the states of the endpoint's places."""
    live = [s for s in states if fresh(s, interval_min, now)]
    if any(s['down_since'] for s in live): return 'down', None
    good = [s['good_ms'] for s in live if s['good_ms'] is not None]
    if not good: return 'waiting', None
    return ('slow' if max(good) > SLOW_MS else 'up'), max(good)


def bars(days, outage_days, today):
    """30 marks, oldest first: 'err' an outage touched the day, 'warn' failed checks or 5 % or more slow ones, 'ok', 'none' no data.
    days = {date: (checks, good, slow)}."""
    out = []
    for i in range(DAYS - 1, -1, -1):
        d = today - datetime.timedelta(days=i)
        n, ok, slow = days.get(d, (0, 0, 0))
        out.append('err' if d in outage_days else 'none' if not n else 'warn' if ok < n or slow * 20 >= n else 'ok')
    return out


def uptime(days, today):
    """Good checks of all checks in the 30 days as a percentage with 2 decimals, rounded DOWN (99.996 is not 100); None: no data."""
    rows = [v for d, v in days.items() if today - datetime.timedelta(days=DAYS) < d <= today]
    n = sum(v[0] for v in rows)
    return math.floor(sum(v[1] for v in rows) * 10000 / n) / 100 if n else None


def days_between(start, end):
    """Local dates from start to end, both included."""
    return [start + datetime.timedelta(days=i) for i in range((end - start).days + 1)]


# Certificates
def days_left(expires_at, now): return None if expires_at is None else math.floor((expires_at - now) / datetime.timedelta(days=1))


def cert_level(days, problem=None):
    if problem in ('tls_expired', 'tls_name') or (days is not None and days <= CERT_ERR): return 'err'
    if problem: return 'err'
    return 'warn' if days is not None and days <= CERT_WARN else 'ok'


def worst_cert(certs, now):
    """The certificate to show for an endpoint: certs = [dict(place, expires_at, issuer, name_ok, problem)] of its places; a
    problem first, then the one that expires soonest, this server's before a collector's. -> dict with `days`, or None."""
    def rank(c):
        days = days_left(c['expires_at'], now)
        return (not c['problem'], days is None, days if days is not None else 0, c['place'])
    if not certs: return None
    c = min(certs, key=rank)
    return dict(c, days=days_left(c['expires_at'], now))
