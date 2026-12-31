"""Aggregates derived in Python because they use the old system's functions as they are (rules.py), or
depend on order of appearance and unquote_plus(), which have no exact SQL equivalent.

Input is small query results (attack lines, login events, minutes with 5xx, correlated events), not the whole log.
Each function: delete this folder's rows, insert the new ones. Called inside the caller's transaction.
"""
import collections
from urllib.parse import unquote_plus

from monishield.domain import detect, rules, services, timezone
from monishield.infrastructure.db import insert_rows

C = collections.Counter
def local_minute(expr):   # UTC column -> local minute as text 'YYYY-MM-DD HH:MM:SS' (cut to [:16]); S4_TIMEZONE_OFFSET
    return f"date_trunc('minute', {expr} + to_minutes({timezone.current().minutes}))::VARCHAR"


def _map(d): return {str(k): int(v) for k, v in d.items()}   # a MAP(VARCHAR, INTEGER) value (db.insert_rows takes the dict)


def attack(con, folder):  # old:71 add_attack + the atk/atk_ip/atk_h part of summarize()
    rows = con.execute(f"""SELECT a.attack_cat, {local_minute('a.ts_utc')}, a.ip, a.method, a.path, a.status::VARCHAR, a.bytes, a.ua, a.upstream
                           FROM nginx_access a JOIN ingest_file f USING (file_id)
                           WHERE a.folder = ? AND a.attack_cat IS NOT NULL ORDER BY f.relpath, a.line_no""", [folder]).fetchall()
    atk, atk_ip, atk_h = {}, {}, C()
    for cat, h, ip, meth, path, st, size, ua, up in rows:
        h = h[:16]
        k = (cat, f'{meth} {unquote_plus(path)[:200]}')
        a = atk.setdefault(k, dict(n=0, ips=C(), st=C(), size=set(), up=set(), ua=ua[:100], first=h, last=h))
        a['n'] += 1; a['ips'][ip] += 1; a['st'][st] += 1; a['size'].add(int(size)); a['up'].add(up)
        a['first'] = min(a['first'], h); a['last'] = max(a['last'], h)
        i = atk_ip.setdefault(ip, dict(n=0, cat=C(), st=C(), ua=C(), first=h, last=h))
        i['n'] += 1; i['cat'][cat] += 1; i['st'][st] += 1; i['ua'][ua[:100]] += 1
        i['first'] = min(i['first'], h); i['last'] = max(i['last'], h)
        atk_h[h[:13]] += 1
    for t in ('agg_attack_url', 'agg_attack_ip', 'agg_attack_hour'): con.execute(f'DELETE FROM {t} WHERE folder = ?', [folder])
    insert_rows(con, 'agg_attack_url', [
        [folder, cat, mp, a['n'], len(a['ips']), a['ips'].most_common(1)[0][0], _map(dict(sorted(a['st'].items()))), sorted(a['size'])[:5], sorted(a['up']),
         a['ua'], a['first'], a['last']] for (cat, mp), a in atk.items()])
    insert_rows(con, 'agg_attack_ip', [
        [folder, ip, a['n'], _map(a['cat']), _map(dict(sorted(a['st'].items()))), a['ua'].most_common(1)[0][0], a['first'], a['last']] for ip, a in atk_ip.items()])
    insert_rows(con, 'agg_attack_hour', [[folder, h + ':00:00', n] for h, n in atk_h.items()])


# Tables with the crs_* columns. http_access (common formats, step 1c) may lack a method, a User-Agent, a size, a status or an
# upstream: the method counts as 'GET' (CRS only reads it for the request line), the others as '' / 0 / the service name.
CRS_TABLES = ('nginx_access', 'http_access')
_NULLS = dict(method="coalesce(a.method, 'GET')", ua="coalesce(a.ua, '')", bytes='coalesce(a.bytes, 0)', status='coalesce(a.status, 0)',
              upstream='coalesce(a.upstream, a.service)')


def crs(con, folder):  # Stage 21, TRD §4.6: OWASP CRS classification per unique (method, path, UA), then CAPEC aggregates
    """Fill the crs_* columns of this folder's nginx_access and http_access and agg_crs_url/ip/hour. Old rules (attack_cat, agg_attack_*) are untouched."""
    found = []
    for table in CRS_TABLES:
        con.execute(f'UPDATE {table} SET crs_rules = NULL, capec = NULL, crs_attack = NULL, crs_severity = NULL, crs_score = NULL '
                    'WHERE folder = ? AND crs_score IS NOT NULL', [folder])
        for meth, path, ua in con.execute(f"SELECT DISTINCT {_NULLS['method']}, a.path, {_NULLS['ua']} FROM {table} a WHERE a.folder = ?", [folder]).fetchall():
            r = detect.classify(meth, path, ua, detect.PARANOIA)
            if r: found.append([table, meth, path, ua, r['rules'], r['capec'], r['attack'], r['severity'], r['score']])
    if found:
        con.execute('CREATE OR REPLACE TEMP TABLE _crs (tbl VARCHAR, method VARCHAR, path VARCHAR, ua VARCHAR, rules INTEGER[], capec VARCHAR, attack VARCHAR, sev TINYINT, score SMALLINT)')
        insert_rows(con, '_crs', found)
        for table in CRS_TABLES:
            con.execute(f"""UPDATE {table} a SET crs_rules = c.rules, capec = c.capec, crs_attack = c.attack, crs_severity = c.sev, crs_score = c.score
                            FROM _crs c WHERE c.tbl = '{table}' AND a.folder = ? AND {_NULLS['method']} = c.method AND a.path = c.path AND {_NULLS['ua']} = c.ua""", [folder])
        con.execute('DROP TABLE _crs')
    rows = []
    for table in CRS_TABLES:
        rows += con.execute(f"""SELECT a.capec, a.crs_attack, a.crs_severity, a.crs_rules, {local_minute('a.ts_utc')}, a.ip, {_NULLS['method']}, a.path, {_NULLS['status']}::VARCHAR,
                                       {_NULLS['bytes']}, {_NULLS['ua']}, {_NULLS['upstream'] if table == 'http_access' else 'a.upstream'}
                                FROM {table} a JOIN ingest_file f USING (file_id)
                                WHERE a.folder = ? AND a.crs_score IS NOT NULL ORDER BY f.relpath, a.line_no""", [folder]).fetchall()
    url, ipa, hour = {}, {}, C()
    for capec, fam, sev, rids, h, ip, meth, path, st, size, ua, up in rows:   # same shape as attack() above
        h, cat = h[:16], f'{capec}/{fam}'   # category = CAPEC/CRS family: XSS and PHP injection are both CAPEC-242, kept apart
        a = url.setdefault((cat, f'{meth} {unquote_plus(path)[:200]}'),
                           dict(n=0, ips=C(), st=C(), size=set(), up=set(), ua=ua[:100], first=h, last=h, fam=C(), sev=0, rules=set()))
        a['n'] += 1; a['ips'][ip] += 1; a['st'][st] += 1; a['size'].add(int(size)); a['up'].add(up); a['fam'][fam] += 1
        a['sev'] = max(a['sev'], sev); a['rules'].update(rids); a['first'] = min(a['first'], h); a['last'] = max(a['last'], h)
        i = ipa.setdefault(ip, dict(n=0, cat=C(), st=C(), ua=C(), first=h, last=h, sev=0))
        i['n'] += 1; i['cat'][cat] += 1; i['st'][st] += 1; i['ua'][ua[:100]] += 1; i['sev'] = max(i['sev'], sev)
        i['first'] = min(i['first'], h); i['last'] = max(i['last'], h)
        hour[h[:13]] += 1
    for t in ('agg_crs_url', 'agg_crs_ip', 'agg_crs_hour'): con.execute(f'DELETE FROM {t} WHERE folder = ?', [folder])
    insert_rows(con, 'agg_crs_url', [
        [folder, cat, mp, a['fam'].most_common(1)[0][0], a['sev'], sorted(a['rules']), a['n'], len(a['ips']), a['ips'].most_common(1)[0][0],
         _map(dict(sorted(a['st'].items()))), sorted(a['size'])[:5], sorted(a['up']), a['ua'], a['first'], a['last']] for (cat, mp), a in url.items()])
    insert_rows(con, 'agg_crs_ip', [
        [folder, ip, a['n'], _map(a['cat']), a['sev'], _map(dict(sorted(a['st'].items()))), a['ua'].most_common(1)[0][0], a['first'], a['last']]
        for ip, a in ipa.items()])
    insert_rows(con, 'agg_crs_hour', [[folder, h + ':00:00', n] for h, n in hour.items()])


def accounts(con, folder):  # old:251 accounts(); login events of the auth service in read order
    lev = con.execute(f"""SELECT {local_minute('s.ts_utc')}, lower(split_part(s.login_account, '@', 1)), s.login_ip, s.login_kind
                          FROM spring_line s JOIN ingest_file f USING (file_id)
                          WHERE s.folder = ? AND s.service = ? AND s.login_kind IS NOT NULL ORDER BY f.relpath, s.line_no""", [folder, services.current().auth]).fetchall()
    per = collections.defaultdict(list)
    for ts, user, ip, kind in lev: per[user].append((ts[:16], user, ip, kind))
    # rules.accounts() truncates its result to 150 rows; called per account so the aggregate is not truncated (TRD K4).
    rows = [r for ev in per.values() for r in rules.accounts(ev)]
    con.execute('DELETE FROM agg_account WHERE folder = ?', [folder])
    insert_rows(con, 'agg_account', [[folder, *r] for r in rows])


def incidents(con, folder):  # old:271 incidents(); minutes with 5xx per (upstream, status)
    # order of first appearance, like the old Counter: sets the upstream/status order within each incident
    inc = {(ts[:16], up, st): n for ts, up, st, n in con.execute(
        f"""SELECT {local_minute('a.ts_utc')} AS ts, a.upstream, a.status::VARCHAR, count(*) FROM nginx_access a JOIN ingest_file f USING (file_id)
            WHERE a.folder = ? AND a.status BETWEEN 500 AND 599 GROUP BY ALL ORDER BY min((f.relpath, a.line_no))""", [folder]).fetchall()}
    con.execute('DELETE FROM agg_incident WHERE folder = ?', [folder])
    rows = rules.incidents(inc)
    insert_rows(con, 'agg_incident', [[folder, i, a, b, n, _map(u), _map(st)] for i, (a, b, n, u, st) in enumerate(rows, 1)])


def correlation(con, folder):  # old:481 correlate(); TRD §3.5
    """Join this folder's events-service events with nginx requests (ALL folders) by request id.

    A request id that appears more than once: the last one in read order (relpath, line_no) is used,
    like the old system's REQ dict. Fills agg_corr, agg_trace, and the events service's agg_hour.
    """
    for t in ('agg_corr', 'agg_trace'): con.execute(f'DELETE FROM {t} WHERE folder = ?', [folder])
    con.execute("DELETE FROM agg_hour WHERE folder = ? AND service = ?", [folder, services.current().events])
    total = con.execute('SELECT count(*) FROM sl_event WHERE folder = ?', [folder]).fetchone()[0]
    if not total: return
    con.execute("""CREATE OR REPLACE TEMP TABLE _corr AS
        WITH ids AS (SELECT DISTINCT request_id FROM sl_event WHERE folder = $f AND request_id IS NOT NULL),
        req AS (SELECT a.request_id, arg_max(struct_pack(ts := a.ts_utc, ip := a.ip, method := a.method, path := a.path, upstream := a.upstream, ua := a.ua),
                                             (f.relpath, a.line_no)) AS r
                FROM nginx_access a JOIN ingest_file f USING (file_id) SEMI JOIN ids USING (request_id) GROUP BY a.request_id)
        SELECT g.relpath, e.line_no, e.method || ' ' || e.path_key AS pk, e.status, e.duration_ms, e.failed, e.err_name, e.err_message,
               date_trunc('minute', req.r.ts + to_minutes($tz)) AS ts, req.r.ip AS ip, req.r.method AS method, req.r.path AS path, req.r.upstream AS upstream, req.r.ua AS ua
        FROM sl_event e JOIN ingest_file g USING (file_id) JOIN req USING (request_id) WHERE e.folder = $f""", {'f': folder, 'tz': timezone.current().minutes})
    matched = con.execute('SELECT count(*) FROM _corr').fetchone()[0]
    con.execute('INSERT INTO agg_corr VALUES (?, ?, ?)', [folder, matched, total])
    con.execute("""INSERT INTO agg_hour SELECT ?, ?, date_trunc('hour', ts), count(*), count(*) FILTER (WHERE failed) FROM _corr GROUP BY ALL""", [folder, services.current().events])
    tr = {}
    for pk, st, d, failed, name, msg, ts, ip, meth, path, up, ua in con.execute(
            """SELECT pk, status, duration_ms, failed, err_name, err_message, ts::VARCHAR, ip, method, path, upstream, ua
               FROM _corr WHERE failed OR duration_ms >= 5000 ORDER BY relpath, line_no""").fetchall():
        ts = ts[:16]; err = f'{name}: {msg}' if failed else ''  # None -> the text 'None', like the old f-string; 'Lambat … dtk' stays: SQL matches LIKE 'Lambat%'
        key = (ip, st, err or f'Lambat {d / 1000:.1f} dtk', pk)
        t = tr.setdefault(key, dict(n=0, first=ts, last=ts, url=f'{meth} ' + unquote_plus(path)[:300], up=up, ua=ua[:120], d=0))
        t['n'] += 1; t['first'] = min(t['first'], ts); t['last'] = max(t['last'], ts); t['d'] = max(t['d'], d)
    insert_rows(con, 'agg_trace', [
        [folder, k[0], k[1], k[2], k[3], t['n'], t['url'], t['up'], t['ua'], t['first'], t['last'], t['d']] for k, t in tr.items()])
    con.execute('DROP TABLE _corr')


def business(con, folder):  # old:190-194 + text lines (per-file counters)
    biz, act = C(), C()
    prof = services.current(); bmap, otp_check = prof.business_map, prof.endpoint_of('otp_verified')
    for pk, st, name, n in con.execute("SELECT method || ' ' || path_key, status::VARCHAR, err_name, count(*) FROM sl_event WHERE folder = ? GROUP BY ALL", [folder]).fetchall():
        if st[0] == '2' and pk in bmap: biz[bmap[pk]] += n
        if pk == otp_check and st[0] != '2': biz['otp_failed'] += n
        if name == 'MulterError': biz['uploads_rejected_too_large'] += n
        if name == 'UnsupportedMediaTypeError': biz['uploads_rejected_file_type'] += n
        if st[0] == '2' and pk.split()[0] in ('POST', 'PATCH', 'PUT', 'DELETE') and pk not in bmap: act[pk] += n
    for key, n in con.execute("SELECT c.key, sum(c.n) FROM file_counter c JOIN ingest_file f USING (file_id) WHERE f.folder = ? AND c.kind = 'biz' GROUP BY c.key", [folder]).fetchall():
        biz[key] += int(n)
    for t in ('agg_biz', 'agg_activity'): con.execute(f'DELETE FROM {t} WHERE folder = ?', [folder])
    insert_rows(con, 'agg_biz', [[folder, k, n] for k, n in biz.items()])
    insert_rows(con, 'agg_activity', [[folder, k, n] for k, n in act.items()])


def jwt(con, folder):  # old:223-224; age buckets via rules.jwt_bucket()
    out = C()
    for svc, ms, n in con.execute('SELECT service, jwt_expired_ms, count(*) FROM spring_line WHERE folder = ? AND jwt_expired_ms IS NOT NULL GROUP BY ALL', [folder]).fetchall():
        out[svc, rules.jwt_bucket(ms)] += n
    for svc, n in con.execute('SELECT service, count(*) FROM spring_line WHERE folder = ? AND refresh_expired GROUP BY service', [folder]).fetchall():
        out[svc, 'Refresh Token Kedaluwarsa'] += n
    con.execute('DELETE FROM agg_jwt WHERE folder = ?', [folder])
    insert_rows(con, 'agg_jwt', [[folder, svc, b, n] for (svc, b), n in out.items()])


def layer_sql(attack):
    """SQL: the layer of one request (Command Center, Path of a Request), the first rule that matches. `attack` = SQL condition
    of a request the attack rules flagged."""
    return (f"CASE WHEN {attack} THEN 'attack' WHEN status = 429 THEN 'limit' WHEN status IN (401, 403) THEN 'denied' "
            "WHEN status BETWEEN 400 AND 499 THEN 'missing' WHEN status BETWEEN 500 AND 599 THEN 'error' ELSE 'ok' END")


# (table, upstream, flagged by the CRS rules, flagged by the old rules): the old rules only classify the ingress log
LAYER_SOURCES = (('nginx_access', 'upstream', 'crs_rules IS NOT NULL', 'attack_cat IS NOT NULL'),
                 ('http_access', 'coalesce(upstream, service)', 'crs_rules IS NOT NULL', 'false'))


def layers(con, folder):
    """path_layer: the requests of agg_flow (same two tables, same upstream) per source IP and layer. After crs()."""
    parts = ' UNION ALL '.join(f'SELECT ip, {up} AS upstream, {layer_sql(crs_hit)} AS layer, {layer_sql(old_hit)} AS layer_old FROM {table} WHERE folder = $f'
                               for table, up, crs_hit, old_hit in LAYER_SOURCES)
    con.execute('DELETE FROM path_layer WHERE folder = $f', {'f': folder})
    con.execute(f'INSERT INTO path_layer SELECT $f, ip, upstream, layer, layer_old, count(*) FROM ({parts}) GROUP BY ALL', {'f': folder})


STEPS = (attack, crs, layers, accounts, incidents, correlation, business, jwt)


def affected_by(con, changed):
    """OTHER folders whose events-service events share a request id with nginx in the folders that just changed (TRD §3.5).

    ponytail: only catches matches that are ADDED. When an nginx file is deleted from folder F, other folders that
    matched it are not refreshed (cross-folder matches = 0 on real data); `derive --all` fixes it.
    """
    if not changed: return []
    marks = ', '.join('?' * len(changed))
    return [str(r[0]) for r in con.execute(f"""SELECT DISTINCT e.folder FROM sl_event e
        WHERE e.folder NOT IN ({marks}) AND e.request_id IN (SELECT request_id FROM nginx_access WHERE folder IN ({marks}))
        ORDER BY 1""", list(changed) * 2).fetchall()]
