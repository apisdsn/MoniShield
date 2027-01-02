"""Results of the collector's `http_check` receiver (docs/14-endpoints.md) inside an OTLP metrics request.

The receiver reports one set of points per check: `httpcheck.duration` (ms), `httpcheck.status` (one point per status class, value 1 on
the answered one, which alone has `http.status_code`), `httpcheck.error` (`error.message`, Go's text), `httpcheck.validation.failed`,
and `httpcheck.tls.cert_remaining` (seconds, with `http.tls.issuer`, only for a trusted certificate). The resource is empty, so these
metrics are taken out of the request before the server metrics are read. The error text holds the address; it is only turned into a
reason code here and is never kept. Pure: standard library and monishield.domain only."""
import datetime, re

from monishield.domain.otlp_logs import EPOCH, FUTURE, Bad, _int, pairs

PREFIX = 'httpcheck.'
MAX_POINTS, MAX_RESULTS = 20000, 1000
_QUOTED = re.compile(r'^\w+ "(?:[^"\\]|\\.)*":\s*')     # Go: Get "<address>": <reason>
_ISSUER = re.compile(r'(?:^|,)(O|CN)=((?:\\.|[^,\\])+)')


def reason_of(message):
    """Go's error text -> a reason code of domain/endpoints.py."""
    m = _QUOTED.sub('', message if isinstance(message, str) else '')
    for reason, needles in (('tls_expired', ('certificate has expired',)), ('tls_name', ('is valid for', 'valid for any names', "doesn't contain any IP SANs")),
                            ('tls_untrusted', ('unknown authority', 'certificate is not trusted')), ('tls', ('tls:', 'x509:')), ('refused', ('connection refused',)),
                            ('dns', ('no such host', 'server misbehaving')), ('unreachable', ('no route to host', 'network is unreachable')),
                            ('timeout', ('deadline exceeded', 'Client.Timeout', 'i/o timeout', 'TLS handshake timeout')), ('too_many_redirects', ('redirects',))):
        if any(n in m for n in needles): return reason
    return 'error'


def issuer_of(text):
    """'CN=R11,O=Example CA' -> the organisation, else the common name."""
    found = {k: v.replace('\\', '') for k, v in _ISSUER.findall(text if isinstance(text, str) else '')}
    return (found.get('O') or found.get('CN') or '')[:100] or None


def split(payload):
    """-> (payload without the httpcheck metrics, [(url, time in ns, {metric: [(attributes, value)]})] of the checks)."""
    items = payload.get('resourceMetrics') if isinstance(payload, dict) else None
    if not isinstance(items, list): return payload, []
    rest, found, seen = [], {}, 0
    for res in items:
        scopes = res.get('scopeMetrics') if isinstance(res, dict) else None
        if not isinstance(scopes, list): rest.append(res); continue
        kept, mine = [], False
        for scope in scopes:
            metrics = scope.get('metrics') if isinstance(scope, dict) else None
            if not isinstance(metrics, list): kept.append(scope); continue
            others = []
            for m in metrics:
                name = m.get('name') if isinstance(m, dict) else None
                if not (isinstance(name, str) and name.startswith(PREFIX)): others.append(m); continue
                mine = True
                body = m.get('gauge') or m.get('sum')
                points = body.get('dataPoints') if isinstance(body, dict) else None
                for dp in points if isinstance(points, list) else []:
                    if seen >= MAX_POINTS: break
                    seen += 1
                    _point(found, name[len(PREFIX):], dp)
            if others: kept.append(dict(scope, metrics=others))
        if not mine: rest.append(res)
        elif kept: rest.append(dict(res, scopeMetrics=kept))
    return dict(payload, resourceMetrics=rest), [(url, t, v) for (url, t), v in found.items()]


def _point(found, name, dp):
    try:
        attrs = pairs(dp.get('attributes'))
        url, t = attrs.get('http.url'), _int(dp.get('timeUnixNano'))
        v = _int(dp['asInt']) if 'asInt' in dp else float(dp['asDouble'])
    except (Bad, AttributeError, KeyError, TypeError, ValueError): return
    if not isinstance(url, str) or ((url, t) not in found and len(found) >= MAX_RESULTS): return
    found.setdefault((url, t), {}).setdefault(name, []).append((attrs, v))


def result(points, t_ns, now, max_age):
    """One check's points -> dict(t (aware), ms, code, reason (only without an answer), content_failed, cert=(seconds left, issuer)),
    or Bad('invalid time' | 'too old')."""
    if t_ns <= 0: raise Bad('invalid time')
    try: t = EPOCH + datetime.timedelta(microseconds=t_ns // 1000)
    except OverflowError: raise Bad('invalid time') from None
    if t > now + FUTURE: raise Bad('invalid time')
    if max_age and t < now - max_age: raise Bad('too old')
    duration = next((v for _a, v in points.get('duration', ())), None)
    code = next((a.get('http.status_code') for a, v in points.get('status', ()) if v == 1 and a.get('http.status_code') is not None), None)
    code = code if isinstance(code, int) and 100 <= code <= 999 else None
    reason = None
    if code is None:
        reason = next((reason_of(a.get('error.message')) for a, v in points.get('error', ()) if v), 'error')
    failed = any(v > 0 for _a, v in points.get('validation.failed', ()))
    cert = next(((v, issuer_of(a.get('http.tls.issuer'))) for a, v in points.get('tls.cert_remaining', ())), None)
    return dict(t=t, ms=int(duration) if code is not None and duration is not None and 0 <= duration < 10 ** 7 else None, code=code, reason=reason,
                content_failed=failed, cert=cert)

