"""Table endpoint (TRD §5.4): one contract for 25 tables that can be paged, filtered, and sorted.

Each table = one SELECT over an aggregate table (parameters $f folder, $s service, $m module) + a list of text columns
for `q` + a list of sortable columns. Table name, sort column, and direction are NEVER interpolated from
input: all are matched against the lists below, the rest goes through bound parameters (TRD §8.1).
"""
import dataclasses, re


from monishield.domain import log_formats, services as profile, timezone
from monishield.infrastructure.queries.sql import ip_cell, reject

NG = 'nginx-ingress-controller'
MAX_LIMIT, MAX_Q = 500, 200
T = "strftime({}, '%Y-%m-%d %H:%M')"   # local TIMESTAMP -> text in the old format
UTC = "strftime({} + to_minutes($tz), '%Y-%m-%d %H:%M')"   # UTC column -> local text ($tz = S4_TIMEZONE_OFFSET minutes)

# Severity of the OLD rules' attack categories (SEV constant in the template); CRS rules carry their own severity (Stage 21).
SEV = {'Log4Shell / RCE': 3, 'SQL Injection': 3, 'Path Traversal / LFI': 3, 'XSS': 3,
       'Probe file sensitif': 2, 'Scan CMS / WordPress': 2, 'Probe PHP / CGI': 2, 'UA tool/scanner otomatis': 1}
_in = lambda n: ', '.join("'" + c.replace("'", "''") + "'" for c, s in SEV.items() if s == n)
SEV_SQL = f'CASE WHEN category IN ({_in(3)}) THEN 3 WHEN category IN ({_in(2)}) THEN 2 ELSE 1 END'


@dataclasses.dataclass(frozen=True)
class Table:
    sql: str
    limit: int                 # default limit = that table's limit in the old system
    order: str                 # default order (old order), always ending on a unique key so pages are stable
    text: tuple                # columns searched by `q`
    sort: tuple                # sortable columns
    ip: str = None             # main IP column: its owner is also searched by `q`, its location is available for rows
    ip_lists: tuple = ()       # columns holding IP lists
    per_service: bool = False  # requires the `service` parameter
    fix: object = None         # row shape adjustment
    extra: tuple = None        # (column, SQL reading the CTE `page`, key columns): a column too costly to build for every row


def _flow(r):
    r['pods'] = [[p['pod'], p['n']] for p in r['pods']]
    location = dict(city=r['_city'], region=r['_region'], cc=r['_country']) if r['_lat'] is not None else None
    r['location'] = location or ('internal' if r['_cc'] == '-' else None)   # None = unknown


EP = """SELECT key, requests, n4xx, n5xx, p50, p95, p99, dur_max AS max, (n4xx + n5xx) / requests AS error_rate
        FROM agg_endpoint WHERE folder = $f AND service = $s AND dur_n >= 5"""
TABLES = {
    'endpoints': Table('SELECT key, requests AS n FROM agg_endpoint WHERE folder = $f AND service = $s', 20, 'n DESC, key', ('key',), ('key', 'n'), per_service=True),
    'endpoint-errors': Table('SELECT status, key, n FROM agg_endpoint_error WHERE folder = $f AND service = $s', 20, 'n DESC, status, key',
                             ('status', 'key'), ('status', 'key', 'n'), per_service=True),
    'endpoint-perf': Table(EP, 25, 'p95 DESC, key', ('key',), ('key', 'requests', 'p50', 'p95', 'p99', 'max', 'error_rate'), per_service=True),
    'endpoint-error-rate': Table(EP + ' AND requests >= 20 AND n4xx + n5xx > 0', 20, 'error_rate DESC, key', ('key',),
                                 ('key', 'requests', 'n4xx', 'n5xx', 'error_rate'), per_service=True),
    'slow': Table("SELECT seq, duration_ms, key, status FROM agg_slow WHERE folder = $f AND $s = $sl", 15, 'duration_ms DESC, seq',
                  ('key', 'status'), ('duration_ms', 'key', 'status'), per_service=True),
    'ips': Table('SELECT ip, requests AS n FROM agg_ip WHERE folder = $f AND service = $s', 15, 'n DESC, ip', ('ip',), ('ip', 'n'), ip='ip', per_service=True),
    'user-agents': Table(f"SELECT ua90 AS ua, n FROM agg_ua WHERE folder = $f AND $s = '{NG}'", 12, 'n DESC, ua', ('ua',), ('ua', 'n'), per_service=True),
    # `service` optional: without a service = messages across services (Overview)
    'messages': Table("""SELECT service, level, msg_key, n, sample_raw AS sample FROM agg_message
                         WHERE folder = $f AND (CAST($s AS VARCHAR) IS NULL OR service = $s)""", 40, 'n DESC, service, msg_key',
                      ('service', 'msg_key'), ('service', 'level', 'msg_key', 'n')),
    # the top 3 pods are listed for the rows of the page only (`extra`): listing them for every pair was most of the page's time
    'flows': Table("""SELECT ip AS src, upstream, regexp_replace(upstream, '-\\d+$', '') AS module, sum(n) AS requests
                      FROM agg_flow WHERE folder = $f AND (CAST($m AS VARCHAR) IS NULL OR regexp_replace(upstream, '-\\d+$', '') = $m)
                      GROUP BY ip, upstream""", 100, 'requests DESC, src, upstream', ('src', 'module', '_city', '_region', '_country'),
                   ('src', 'module', 'requests'), ip='src', fix=_flow,
                   extra=('pods', """SELECT f.ip AS src, f.upstream, list(struct_pack(pod := f.pod, n := f.n) ORDER BY f.n DESC, f.pod)[:3] AS pods
                                     FROM agg_flow f JOIN page p ON p.src = f.ip AND p.upstream = f.upstream WHERE f.folder = $f GROUP BY f.ip, f.upstream""",
                          ('src', 'upstream'))),
    'attack-urls': Table(f"""SELECT category, {SEV_SQL} AS severity, method_path, hits, ip_count, top_ip, status_counts, sizes, upstreams, ua_first AS ua,
                                    {T.format('first_wib')} AS first, {T.format('last_wib')} AS last
                             FROM agg_attack_url WHERE folder = $f""", 300, 'severity DESC, hits DESC, category, method_path',
                         ('category', 'method_path', 'top_ip', 'status_counts', 'upstreams', 'ua'), ('category', 'severity', 'method_path', 'hits', 'ip_count', 'first', 'last'),
                         ip='top_ip'),
    'attack-ips': Table(f"""SELECT ip, hits, cats, list_max(list_transform(map_keys(cats), category -> {SEV_SQL})) AS max_severity, status_counts,
                                   ua_top AS ua, {T.format('first_wib')} AS first, {T.format('last_wib')} AS last
                            FROM agg_attack_ip WHERE folder = $f""", 100, 'hits DESC, ip', ('ip', 'cats', 'status_counts', 'ua'),
                        ('ip', 'hits', 'max_severity', 'first', 'last'), ip='ip'),
    'accounts': Table(f"""SELECT account, fail, lock, ok, fail_ips, ok_ips, flags, {T.format('first_wib')} AS first, {T.format('last_wib')} AS last, notes
                          FROM agg_account WHERE folder = $f""", 150,
                      "list_contains(flags, 'Sukses Dari IP Berbeda') DESC, len(flags) DESC, fail DESC, account",   # old order:268
                      ('account', 'fail_ips', 'ok_ips', 'flags', 'notes'), ('account', 'fail', 'lock', 'ok', 'first', 'last'), ip_lists=('fail_ips', 'ok_ips')),
    'login-ips': Table(f"""SELECT ip, fail, lock, ok, list_sort(accounts) AS accounts, {T.format('first_wib')} AS first, {T.format('last_wib')} AS last
                           FROM agg_login_ip WHERE folder = $f AND (fail > 0 OR lock > 0)""", 100, 'lock DESC, fail DESC, ip',
                       ('ip', 'accounts'), ('ip', 'fail', 'lock', 'ok', 'first', 'last'), ip='ip'),
    'ip-4xx': Table(f"SELECT ip, n4xx AS n, ua_first_4xx AS ua FROM agg_ip WHERE folder = $f AND service = '{NG}' AND n4xx > 0", 20, 'n DESC, ip',
                    ('ip', 'ua'), ('ip', 'n'), ip='ip'),
    'c401': Table(f"""SELECT ip AS client, key AS endpoint, n, peak_per_min, {T.format('first_wib')} AS first, {T.format('last_wib')} AS last
                      FROM agg_c401 WHERE folder = $f""", 30, 'n DESC, client, endpoint', ('client', 'endpoint'),
                  ('client', 'endpoint', 'n', 'peak_per_min', 'first', 'last'), ip='client'),
    'pdf-templates': Table('SELECT template, ok, fail FROM agg_report WHERE folder = $f', MAX_LIMIT, 'fail DESC, ok DESC, template', ('template',), ('template', 'ok', 'fail')),
    'dns': Table('SELECT domain, n FROM v_dns WHERE folder = $f', 20, 'n DESC, domain', ('domain',), ('domain', 'n')),
    'upstreams': Table('SELECT upstream, requests, n5xx FROM agg_upstream WHERE folder = $f', 12, 'requests DESC, upstream', ('upstream',), ('upstream', 'requests', 'n5xx')),
    'incidents': Table(f"""SELECT seq, {T.format('start_wib')} AS start, {T.format('end_wib')} AS "end", n, upstreams, statuses
                           FROM agg_incident WHERE folder = $f""", MAX_LIMIT, 'seq', ('upstreams', 'statuses'), ('seq', 'start', 'n')),
    'upstream-errors': Table(f"""SELECT {UTC.format('ts_utc')} AS time, kind, upstream_host AS pod, request, ts_utc AS _ts, file_id AS _file, line_no AS _line
                                 FROM v_upstream_error WHERE folder = $f""", 200, '_ts DESC, _file DESC, _line DESC', ('kind', 'pod', 'request'), ('time', 'kind', 'pod')),
    'uptime-targets': Table('SELECT target, n FROM agg_uk_target WHERE folder = $f', 5, 'n DESC, target', ('target',), ('target', 'n')),
    'backend-pods': Table("""SELECT p.upstream, p.addr AS pod, p.attempts AS requests, p.attempts / sum(p.attempts) OVER (PARTITION BY p.upstream) AS share,
                                    p.n5xx, coalesce(r.n, 0) AS retries
                             FROM agg_pod p LEFT JOIN (SELECT upstream, addr_first, sum(n) AS n FROM agg_retry WHERE folder = $f GROUP BY ALL) r
                                  ON r.upstream = p.upstream AND r.addr_first = p.addr
                             WHERE p.folder = $f""", MAX_LIMIT, 'upstream, pod', ('upstream', 'pod'), ('upstream', 'pod', 'requests', 'share', 'n5xx', 'retries')),
    'restarts': Table(f"""SELECT {UTC.format('ts_utc')} AS time, service, pod, restart_app AS app, restart_seconds AS seconds, ts_utc AS _ts
                          FROM v_restart WHERE folder = $f""", MAX_LIMIT, 'service, time, pod, app, seconds', ('service', 'pod', 'app'), ('time', 'service', 'pod', 'seconds')),
    'activity': Table('SELECT key, n FROM agg_activity WHERE folder = $f', 20, 'n DESC, key', ('key',), ('key', 'n')),
    'trace': Table(f"""SELECT ip AS client, status, error, key, n, url, upstream, ua, {T.format('first_wib')} AS first, {T.format('last_wib')} AS last, max_ms
                       FROM agg_trace WHERE folder = $f""", 300, 'n DESC, client, status, error, key', ('client', 'status', 'error', 'url', 'ua'),
                   ('client', 'status', 'error', 'n', 'max_ms', 'first', 'last'), ip='client'),
}

# Stage 21 (TRD §4.6): when cfg.attack_rules = 'crs', the two attack tables are read from the OWASP CRS aggregates (category = CAPEC/family,
# severity from the CRS rules, column `rules` = rule IDs). The old aggregates stay for the legacy view (attack_rules = 'legacy').
CRS_TABLES = {
    'attack-urls': Table(f"""SELECT category, severity, method_path, hits, ip_count, top_ip, status_counts, sizes, upstreams, ua_first AS ua, rules,
                                    {T.format('first_wib')} AS first, {T.format('last_wib')} AS last
                             FROM agg_crs_url WHERE folder = $f""", 300, 'severity DESC, hits DESC, category, method_path',
                         ('category', 'method_path', 'top_ip', 'status_counts', 'upstreams', 'ua', 'rules'), ('category', 'severity', 'method_path', 'hits', 'ip_count', 'first', 'last'),
                         ip='top_ip'),
    'attack-ips': Table(f"""SELECT ip, hits, cats, max_severity, status_counts, ua_top AS ua, {T.format('first_wib')} AS first, {T.format('last_wib')} AS last
                            FROM agg_crs_ip WHERE folder = $f""", 100, 'hits DESC, ip', ('ip', 'cats', 'status_counts', 'ua'),
                        ('ip', 'hits', 'max_severity', 'first', 'last'), ip='ip'),
}


def owners(cur, ips):
    """{ip: IP cell + owner} for a set of IPs (TRD §5.1), one query."""
    ips = list({i for i in ips if i})
    if not ips: return {}
    got = {r[0]: r for r in cur.execute(f"SELECT ip, asn, cc, org FROM ip_info WHERE ip IN ({', '.join('?' * len(ips))})", ips).fetchall()}
    return {ip: ip_cell(*got[ip]) if ip in got else ip_cell(ip) for ip in ips}


def cells(cur, rows, cols=(), lists=()):
    """Replace the IP columns in `rows` (list of dicts) with IP cell + owner."""
    own = owners(cur, [r[c] for r in rows for c in cols] + [ip for r in rows for c in lists for ip in r[c]])
    for r in rows:
        for c in cols: r[c] = own[r[c]] if r[c] else None
        for c in lists: r[c] = [own[ip] for ip in r[c]]
    return rows


def table_of(name, scheme='crs'):
    """Table definition; attack tables follow the detection rules in use (cfg.attack_rules)."""
    return CRS_TABLES[name] if scheme == 'crs' and name in CRS_TABLES else TABLES.get(name)


def page(cur, name, folder, service=None, module=None, q='', sort=None, dir='desc', limit=None, offset=0, scheme='crs'):
    """One table page. The caller has already validated `name`, `sort`, `dir`; only bound values here."""
    t = table_of(name, scheme)
    limit = t.limit if limit is None else limit
    join = f""", i.org AS _org, i.cc AS _cc, i.city AS _city, i.region AS _region, i.country AS _country, i.lat AS _lat
               FROM t LEFT JOIN ip_info i ON i.ip = t."{t.ip}\"""" if t.ip else ' FROM t'
    head = f'WITH t AS ({t.sql}), u AS (SELECT t.*{join}) '
    text = [f'CAST("{c}" AS VARCHAR)' for c in t.text] + (['_org'] if t.ip else [])
    cond = f"contains(lower(concat_ws(' ', {', '.join(text)})), $q)" if q else 'TRUE'
    order = (f'"{sort}" {"ASC" if dir == "asc" else "DESC"} NULLS LAST, ' if sort else '') + t.order
    run = lambda sql: cur.execute(sql, {k: v for k, v in dict(f=folder, s=service, m=module, q=q.lower(), sl=profile.current().events, tz=timezone.current().minutes).items() if re.search(rf'\${k}\b', sql)})
    total, matched = run(f'{head}SELECT count(*), count(*) FILTER (WHERE {cond}) FROM u').fetchone()
    rows_sql = f'SELECT * FROM u WHERE {cond} ORDER BY {order} LIMIT {int(limit)} OFFSET {int(offset)}'
    if t.extra:
        column, sql, keys = t.extra
        rows_sql = f'{head.rstrip()}, page AS ({rows_sql}), x AS ({sql}) SELECT page.*, x.{column} FROM page JOIN x USING ({", ".join(keys)}) ORDER BY {order}'
        res = run(rows_sql)
    else:
        res = run(head + rows_sql)
    names = [d[0] for d in res.description]
    rows = [dict(zip(names, r)) for r in res.fetchall()]
    for r in rows:
        if t.fix: t.fix(r)
        for k in [k for k in r if k.startswith('_')]: del r[k]
    cells(cur, rows, (t.ip,) if t.ip else (), t.ip_lists)
    return dict(table=name, total=total, matched=matched, limit=limit, offset=offset, rows=rows)


def first(cur, name, folder, service=None, module=None, limit=None, scheme='crs'):
    """First page for a page response: {total, rows} (TRD §5.1)."""
    p = page(cur, name, folder, service=service, module=module, limit=limit, scheme=scheme)
    return dict(total=p['total'], rows=p['rows'])


def http_names(cur):
    """Services whose rule is an access log (kind http), and the ingress: the ones the HTTP cards can show."""
    rules = log_formats.current() or log_formats.default_rules(profile.current())
    pairs = cur.execute('SELECT DISTINCT ns, service FROM ingest_file').fetchall()
    return sorted({svc for ns, svc in pairs if (r := log_formats.match(rules, ns, svc)) and r.kind == 'http'} | {NG})


def http_rows(cur, folder=None, since=None, access=None):
    """The service whose numbers the HTTP cards show, per folder -> {folder 'YYYY-MM-DD': dict(service, lines, requests, n4xx, n5xx)}.
    nginx-ingress-controller when the folder has its lines (the numbers are exactly the ingress', as before); else the access-log
    service with the most requests. A folder without an access log is not in the result. One folder (`folder`) or every folder from `since`.
    `access` = the service chosen in Analysis Settings (None or 'auto' = the choice above): only that service is looked at."""
    where, args = ('a.folder = ?', [folder]) if folder else ('a.folder >= ?', [since]) if since else ('true', [])
    names = [access] if access and access != 'auto' else http_names(cur)
    rows = cur.execute(f"""SELECT folder::VARCHAR, service, lines, requests, n4xx, n5xx FROM (
                             SELECT a.folder, a.service, a.lines, a.requests, a.n4xx, a.n5xx,
                                    row_number() OVER (PARTITION BY a.folder ORDER BY (a.service = '{NG}') DESC, a.requests DESC, a.service) AS rn
                             FROM agg_service a
                             WHERE {where} AND ((a.service = '{NG}' AND a.lines > 0 AND list_contains(?, a.service)) OR (a.requests > 0 AND list_contains(?, a.service)))) WHERE rn = 1""",
                       [*args, names, names]).fetchall()
    return {f: dict(service=svc, lines=ln, requests=req, n4xx=n4, n5xx=n5) for f, svc, ln, req, n4, n5 in rows}


def http_service(cur, folder, access=None): return http_rows(cur, folder=folder, access=access).get(str(folder))


def services(cur, folder): return {r[0]: r[1] for r in cur.execute('SELECT service, lines FROM agg_service WHERE folder = ?', [folder]).fetchall()}


def _int(v, field, lo, hi):
    if not re.fullmatch(r'\d{1,6}', v) or not lo <= int(v) <= hi: raise reject(400, 'invalid_parameter', f'Invalid parameter: {field}.')
    return int(v)


def table_page(cur, folder, cfg, table, params):
    p = params
    asing = set(p) - {'service', 'module', 'q', 'sort', 'dir', 'limit', 'offset'}
    if asing: raise reject(400, 'invalid_parameter', 'Unknown parameter.')
    scheme = cfg.attack_rules
    t = table_of(table, scheme)
    if not t: raise reject(404, 'not_found', 'Table not found.')
    service, module, q, sort, dir = p.get('service'), p.get('module'), p.get('q', ''), p.get('sort'), p.get('dir', 'desc')
    if t.per_service and not service: raise reject(400, 'invalid_parameter', 'Required parameter: service.')
    if service is not None and service not in services(cur, folder): raise reject(404, 'not_found', 'Service not found.')
    if module is not None and (table != 'flows' or len(module) > 100): raise reject(400, 'invalid_parameter', 'Invalid parameter: module.')
    if len(q) > MAX_Q: raise reject(400, 'invalid_parameter', 'Invalid parameter: q.')
    if sort is not None and sort not in t.sort: raise reject(400, 'invalid_parameter', 'Invalid parameter: sort.')
    if dir not in ('asc', 'desc'): raise reject(400, 'invalid_parameter', 'Invalid parameter: dir.')
    limit = _int(p['limit'], 'limit', 1, MAX_LIMIT) if 'limit' in p else None
    offset = _int(p['offset'], 'offset', 0, 999999) if 'offset' in p else 0
    return page(cur, table, folder, service=service, module=module or None, q=q, sort=sort, dir=dir, limit=limit, offset=offset, scheme=scheme)
