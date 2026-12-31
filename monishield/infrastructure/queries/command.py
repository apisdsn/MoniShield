"""Command Center (Stage 22, DRD §12, TRD §12): world map screen + main KPIs + "needs attention".

One endpoint for the whole page (TRD §12: later a Kafka stream can be added as a source without changing the view).
Data comes from existing folder aggregates (map = the IP Map response); no new computation. Attention items
are sent as key + numbers, their text comes from the dictionary (two languages).
Stage 24: previous-folder KPIs (▲/▼ change), hourly charts (requests, 5xx, attacks), and extra attention items
(pod restarts, failed uptime checks, failed PDFs, expired-JWT spike, services whose errors spiked).
2026-10-07: average of comparable folders as the comparison (`baseline`), also used by notifications (monishield/alerts.py).
"""

from monishield.domain import alerts, analysis, services as profile
from monishield.infrastructure.queries.sql import H, _all, _one, local
from .map import ipmap
from .path import breakdown
from .tables import NG, SEV_SQL, http_service


# ASSUMPTION (Stage 24): "spike" threshold vs the previous folder = at least 2× AND an increase of at least N.
# Service errors use the configurable per-service thresholds instead (S4_ALERT_SERVICE_SPIKE, default 2× and +50).
JUMP_FACTOR, JUMP_MIN_JWT = 2, 20


def _kpi(cur, folder, crs, svc=None, access=None):
    """One folder's numbers: main KPIs + inputs for attention items. All from the aggregates of their source pages.
    `svc` = the service of the HTTP cards (requests, 5xx): by default the folder's own (nginx-ingress-controller, else its busiest
    access log, tables.http_service); every folder of a comparison uses its own."""
    if svc is None: svc = (http_service(cur, folder, access) or {}).get('service')
    U, I = ('agg_crs_url', 'agg_crs_ip') if crs else ('agg_attack_url', 'agg_attack_ip')
    sev = 'severity' if crs else SEV_SQL
    ng = cur.execute('SELECT requests, n5xx, lines FROM agg_service WHERE folder = ? AND service = ? AND lines > 0', [folder, svc]).fetchone() if svc else None
    err, lines, corrupt = cur.execute('SELECT coalesce(sum(err), 0), coalesce(sum(lines), 0), coalesce(sum(files_corrupt), 0) FROM agg_service WHERE folder = ?',
                                      [folder]).fetchone()
    atk_req, crit_req = cur.execute(f'SELECT coalesce(sum(hits), 0), coalesce(sum(hits) FILTER (WHERE {sev} = 3), 0) FROM {U} WHERE folder = ?', [folder]).fetchone()
    login_ips, resets = cur.execute('SELECT count(*), coalesce(sum(lock), 0) FROM agg_login_ip WHERE folder = ? AND (fail > 0 OR lock > 0)', [folder]).fetchone()
    up = _all(cur, 'SELECT kind, count(*) FROM v_upstream_error WHERE folder = ? GROUP BY kind ORDER BY 2 DESC, 1', folder)
    pdf_fail, pdf_tpl = cur.execute('SELECT coalesce(sum(fail), 0), count(*) FILTER (WHERE fail > 0) FROM agg_report WHERE folder = ?', [folder]).fetchone()
    uk_n, uk_fail = cur.execute('SELECT coalesce(sum(n), 0), coalesce(sum(fail), 0) FROM agg_uk_hour WHERE folder = ?', [folder]).fetchone()
    return dict(
        kpi=dict(requests=ng[0] if ng else None, n5xx=ng[1] if ng else None, errors=err, upstream_errors=sum(n for _, n in up),
                 attack_ips=_one(cur, f'SELECT count(*) FROM {I} WHERE folder = ?', folder), login_fail_ips=login_ips),
        http_service=svc if ng else None, ng_lines=ng[2] if ng else 0, lines=lines, corrupt=corrupt, atk_req=atk_req, crit_req=crit_req, resets=resets, up=up,
        top5=cur.execute('SELECT upstream, n5xx FROM agg_upstream WHERE folder = ? AND n5xx > 0 ORDER BY n5xx DESC, upstream LIMIT 1', [folder]).fetchone(),
        restarts=_one(cur, 'SELECT count(*) FROM v_restart WHERE folder = ?', folder), pdf_fail=pdf_fail, pdf_tpl=pdf_tpl, uk_n=uk_n, uk_fail=uk_fail,
        jwt=_one(cur, "SELECT coalesce(sum(n), 0) FROM agg_jwt WHERE folder = ? AND bucket <> 'Refresh Token Kedaluwarsa'", folder),
        svc={s: (e, ln) for s, e, ln in _all(cur, 'SELECT service, err, lines FROM agg_service WHERE folder = ?', folder)})


# Average as comparison (owner request 2026-10-07, suggestion 5): fairer than only yesterday's folder. Average
# of comparable PREVIOUS folders (max. WINDOW): log lines ≥ 50 % of this folder (ingress KPIs: ingress lines).
# Fewer than MIN_FOLDERS comparable folders -> no average (the caller uses yesterday's folder).
WINDOW, MIN_FOLDERS = 7, 3
NGX_KEYS = {'requests', 'n5xx', 'upstream_errors', 'attack_ips'}


def baseline(cur, folder, crs, a, access=None):
    """-> dict(window, folders, n_all, n_nginx, kpi={key: average|None}, atk_req, jwt, svc={service: average err})."""
    prev = [str(r[0]) for r in cur.execute('SELECT folder FROM folder_state WHERE folder < ? ORDER BY folder DESC LIMIT ?', [folder, WINDOW]).fetchall()]
    ks = [_kpi(cur, f, crs, access=access) for f in prev]
    ok_all = [k for k in ks if a['lines'] and k['lines'] >= 0.5 * a['lines']]
    ok_ngx = [k for k in ks if a['ng_lines'] and k['ng_lines'] >= 0.5 * a['ng_lines']]

    def avg(vals):
        vals = [v for v in vals if v is not None]
        return round(sum(vals) / len(vals), 1) if len(vals) >= MIN_FOLDERS else None
    kpi = {key: avg([k['kpi'][key] for k in (ok_ngx if key in NGX_KEYS else ok_all)]) for key in a['kpi']}
    svc = {s: avg([k['svc'].get(s, (0, 0))[0] for k in ok_all]) for s in a['svc']}
    return dict(window=WINDOW, folders=prev, n_all=len(ok_all), n_nginx=len(ok_ngx), kpi=kpi,
                atk_req=avg([k['atk_req'] for k in ok_ngx]), jwt=avg([k['jwt'] for k in ok_all]), svc=svc)


def _access_table(svc):
    """Raw table of the service's requests: the ingress, the frontend, or any access log of log-formats.toml."""
    return 'nginx_access' if svc == NG else 'fe_access' if svc == profile.current().frontend else 'http_access'


def _jump(cur_n, prev_n, min_add):
    return prev_n is not None and cur_n >= JUMP_FACTOR * prev_n and cur_n - prev_n >= min_add


def command(cur, folder, cfg, module=None):
    crs = cfg.attack_rules == 'crs'
    access = analysis.of(cfg).access_log
    a = _kpi(cur, folder, crs, access=access)
    prev_f = cur.execute('SELECT max(folder) FROM folder_state WHERE folder < ?', [folder]).fetchone()[0]
    p = _kpi(cur, prev_f, crs, access=access) if prev_f else None
    base = baseline(cur, folder, crs, a, access)
    use_avg = base['n_all'] >= MIN_FOLDERS   # spikes are judged against the average when there are enough comparable folders

    att = []   # order: red first, then yellow; each item links to the page that explains it
    if a['atk_req']: att.append(dict(key='attack_critical' if a['crit_req'] else 'attack', tone='err' if a['crit_req'] else 'warn', tab='security',
                                     n=a['crit_req'] or a['atk_req'], ips=a['kpi']['attack_ips']))
    if a['up']: att.append(dict(key='upstream', tone='err', tab='root-causes', n=a['kpi']['upstream_errors'], kind=a['up'][0][0]))
    if a['kpi']['n5xx']: att.append(dict(key='n5xx', tone='err', tab='availability', n=a['kpi']['n5xx'],
                                         upstream=a['top5'][0] if a['top5'] else None, top=a['top5'][1] if a['top5'] else 0))
    if a['uk_fail']: att.append(dict(key='uptime', tone='err', tab='availability', n=a['uk_fail'], total=a['uk_n']))
    # services whose errors spiked vs the comparable-folder average (or the previous folder when there is not enough data yet);
    # thresholds per service from S4_ALERT_SERVICE_SPIKE, the same ones the notifications use
    th = alerts.parse_service_spike(cfg.alert_service_spike)
    rising = []
    for s, (e, ln) in a['svc'].items():
        if use_avg: pe = base['svc'].get(s)
        else:
            pe, pl = p['svc'].get(s, (None, 0)) if p else (None, 0)
            if pl < 0.5 * ln: pe = None
        if pe is not None and alerts.is_spike(e, pe, alerts.service_threshold(th, s)): rising.append((e - pe, s, e, pe))
    for _, s, e, pe in sorted(rising, reverse=True)[:3]:
        att.append(dict(key='svc_jump', tone='err', tab='service', service=s, n=e, prev=pe, prev_folder=str(prev_f),
                        basis='avg' if use_avg else 'prev', days=base['n_all']))
    if a['kpi']['login_fail_ips']: att.append(dict(key='login', tone='warn', tab='security', n=a['kpi']['login_fail_ips'], resets=a['resets']))
    if a['restarts']: att.append(dict(key='restarts', tone='warn', tab='pods', n=a['restarts']))
    if a['pdf_fail']: att.append(dict(key='pdf', tone='warn', tab='root-causes', n=a['pdf_fail'], templates=a['pdf_tpl']))
    # expired-JWT spike: only when yesterday's folder is comparable (lines ≥ 50 % of today)
    jb = base['jwt'] if use_avg else (p['jwt'] if p and p['lines'] >= 0.5 * a['lines'] else None)
    if jb is not None and _jump(a['jwt'], jb, JUMP_MIN_JWT):
        att.append(dict(key='jwt', tone='warn', tab='root-causes', n=a['jwt'], prev=jb, prev_folder=str(prev_f), basis='avg' if use_avg else 'prev', days=base['n_all']))
    if a['corrupt']: att.append(dict(key='files', tone='warn', tab='pods', n=a['corrupt']))
    att.sort(key=lambda x: x['tone'] != 'err')

    # per hour (WIB): ingress requests, 5xx (from the raw table like the Availability page), attack requests
    hr = 'agg_crs_hour' if crs else 'agg_attack_hour'
    svc = a['http_service']
    req = dict(_all(cur, f"SELECT {H.format('hour_wib')}, total FROM agg_hour WHERE folder = ? AND service = ? AND total > 0", folder, svc)) if svc else {}
    n5 = dict(_all(cur, f"""SELECT {H.format(f"date_trunc('hour', {local('ts_utc')})")} AS h, count(*) FROM {_access_table(svc)}
                           WHERE folder = ? AND status BETWEEN 500 AND 599{'' if svc == NG or svc == profile.current().frontend else ' AND service = ?'} GROUP BY h""",
                    folder, *([] if svc == NG or svc == profile.current().frontend else [svc]))) if req else {}
    atk = dict(_all(cur, f"SELECT {H.format('hour_wib')}, n FROM {hr} WHERE folder = ?", folder))
    hours = sorted(set(req) | set(n5) | set(atk))

    # the map's points get their requests per layer; the path's cells hold the exact numbers the browser filters (Stage 64)
    ip_map = ipmap(cur, folder, module)
    layers = dict(total=0, cells=[])
    if ip_map['available']:
        layers, per_point = breakdown(cur, folder, crs, ip_map['module'])
        for x in ip_map['points']: x['layers'] = per_point.get((x['lat'], x['lon']), {})

    return dict(available=True, scheme='crs' if crs else 'legacy', kpi=a['kpi'], path=layers,
                prev=dict(folder=str(prev_f), kpi=p['kpi'],
                          comparable=dict(nginx=bool(a['ng_lines']) and p['ng_lines'] >= 0.5 * a['ng_lines'], all=p['lines'] >= 0.5 * a['lines'])) if p else None,
                baseline=dict(window=base['window'], n_all=base['n_all'], n_nginx=base['n_nginx'], kpi=base['kpi'], folders=base['folders']),
                by_hour=dict(hours=hours, requests=[req.get(h, 0) for h in hours], n5xx=[n5.get(h, 0) for h in hours], attacks=[atk.get(h, 0) for h in hours]),
                http_service=svc, attention=att, map=ip_map)
