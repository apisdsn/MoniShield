"""Security page (TRD §5.3)."""
import re


from monishield.domain import detect, services as profile
from monishield.infrastructure.queries.sql import H, _all, _has
from .tables import NG, SEV, SEV_SQL, cells, first, services

CLOUD = re.compile(r'CLOUD|OCEAN|AMAZON|AWS|AZURE|MICROSOFT|HETZNER|OVH|LINODE|VULTR|ALIBABA|TENCENT|HOSTING|DATACENTER', re.I)  # old: finding 5


# CRS rules for Log4Shell (JNDI lookup, file 944): a dedicated finding like the old rules' "Log4Shell / RCE" finding
LOG4J = {r['id'] for r in detect.DATA['rules'] if 'log4' in r['msg'].lower()}
LEGACY_CRITICAL = ('SQL Injection', 'XSS', 'Path Traversal / LFI')
ROWS = 50   # rows of each table in the page answer: the page shows that many first, the rest comes from the table endpoint


def security(cur, folder, cfg):
    """Security. cfg.attack_rules = 'crs' (default, Stage 21): CAPEC/family categories from OWASP CRS rules; 'legacy': the old system's rules."""
    own = re.compile(cfg.blocklist_exclude_org, re.I) if cfg.blocklist_exclude_org else None
    crs = cfg.attack_rules == 'crs'
    U, I, HR = ('agg_crs_url', 'agg_crs_ip', 'agg_crs_hour') if crs else ('agg_attack_url', 'agg_attack_ip', 'agg_attack_hour')
    svc = services(cur, folder)
    atk = _all(cur, f"SELECT category, {'severity' if crs else SEV_SQL}, hits, top_ip, status_counts, upstreams, {'rules' if crs else '[]::INTEGER[]'} FROM {U} WHERE folder = ?", folder)
    aip = _all(cur, f'SELECT a.ip, a.hits, a.cats, i.org FROM {I} a LEFT JOIN ip_info i USING (ip) WHERE a.folder = ? ORDER BY a.hits DESC, a.ip', folder)
    login = _all(cur, """SELECT l.ip, l.fail, l.lock, l.accounts, i.org FROM agg_login_ip l LEFT JOIN ip_info i USING (ip)
                         WHERE l.folder = ? AND (l.fail > 0 OR l.lock > 0) ORDER BY l.lock DESC, l.fail DESC, l.ip""", folder)
    acct = _all(cur, 'SELECT account, flags FROM agg_account WHERE folder = ?', folder)
    sev = {}
    for r in atk: sev[r[0]] = max(sev.get(r[0], 1), r[1])
    sev_of = (lambda c: sev.get(c, 1)) if crs else (lambda c: SEV.get(c, 1))
    ok2 = lambda st: any(c.startswith('2') for c in st)
    in_category = lambda c: [r for r in atk if r[0] == c]
    summarize = lambda rs: dict(hits=sum(r[2] for r in rs), ips=sorted({r[3] for r in rs}), upstreams=sorted({u for r in rs for u in r[5]}),
                              statuses=sorted({c for r in rs for c in r[4]}))
    per_cat, per_org = {}, {}
    for r in atk: per_cat[r[0]] = per_cat.get(r[0], 0) + r[2]
    for ip, hits, cats, org in aip: per_org[org or 'Unknown'] = per_org.get(org or 'Unknown', 0) + hits   # 'Unknown': the UI shows its own word
    ranked = lambda d, n=None: [list(x) for x in sorted(d.items(), key=lambda kv: (-kv[1], kv[0]))[:n]]
    top = cells(cur, [dict(ip=ip, hits=hits, max_severity=max(sev_of(c) for c in cats)) for ip, hits, cats, org in aip[:10]], ('ip',))
    top_login = cells(cur, [dict(ip=r[0], fail=r[1]) for r in sorted(login, key=lambda r: (-r[1], r[0]))[:10] if r[1]], ('ip',))
    if crs:   # findings: Log4Shell = URLs matching CRS Log4j rules; critical categories = the 3 largest severity-3 categories (besides Log4Shell)
        is_log4 = lambda r: not LOG4J.isdisjoint(r[6])   # tested on the row itself: looking a row up in `log4` compares whole rows
        log4 = [r for r in atk if is_log4(r)]
        critical = [c for c, n in ranked({c: n for c, n in per_cat.items() if sev_of(c) == 3}) if not all(is_log4(r) for r in in_category(c))][:3]
        by_crit = [dict(category=c, **summarize([r for r in in_category(c) if not is_log4(r)])) for c in critical]
    else:
        log4 = in_category('Log4Shell / RCE')
        by_crit = [dict(category=c, **summarize(in_category(c))) for c in LEGACY_CRITICAL if in_category(c)]
    return dict(
        available=True, nginx=_has(svc, NG), auth=_has(svc, profile.current().auth),
        scheme='crs' if crs else 'legacy',
        rule_msgs=detect.rule_msgs(rid for r in atk for rid in r[6]) if crs else {},   # Stage 24: descriptions for the CRS Rules column
        crs=dict(version=detect.DATA['version'], paranoia=detect.PARANOIA, rules=len(detect.rules(detect.PARANOIA)), threshold=detect.THRESHOLD) if crs else None,
        kpi=dict(attack_requests=sum(r[2] for r in atk), attack_ips=len(aip), critical_hits=sum(r[2] for r in atk if r[1] == 3),
                 attack_urls_2xx=sum(1 for r in atk if r[1] >= 2 and ok2(r[4])), login_fail_ips=len(login),
                 accounts_ok_after_fail=sum('Sukses Setelah ≥3 Gagal' in f for _, f in acct), accounts_ok_other_ip=sum('Sukses Dari IP Berbeda' in f for _, f in acct),
                 resets=sum(r[2] for r in login)),
        by_category=[[c, n, sev_of(c)] for c, n in ranked(per_cat)],
        by_hour=_all(cur, f"SELECT {H.format('hour_wib')}, n FROM {HR} WHERE folder = ? ORDER BY hour_wib", folder),
        top_ips=top, by_owner=ranked(per_org, 10),
        login_by_hour=_all(cur, f"SELECT {H.format('hour_wib')}, fail FROM agg_login_hour WHERE folder = ? AND fail > 0 ORDER BY hour_wib", folder),
        login_top_ips=[dict(**r['ip'], fail=r['fail']) for r in top_login],
        findings=dict(
            log4shell=summarize(log4) if log4 else None,
            by_critical_category=by_crit,
            rancher_probe_hits=sum(r[2] for r in atk if r[1] >= 2 and any('rancher' in u for u in r[5])),
            cloud_owners=sorted({org for ip, hits, cats, org in aip if org and CLOUD.search(org) and any(sev_of(c) >= 2 for c in cats)}),
            # login IPs of the site's own network (S4_BLOCKLIST_EXCLUDE_ORG); empty when it is not set
            own_network_login_ips=[r[0] for r in login if own and r[4] and own.search(r[4])],
            multi_account_ips=[r[0] for r in login if len({u.split('@')[0] for u in r[3]}) >= 3],
            accounts_other_ip=[a for a, f in acct if 'Sukses Dari IP Berbeda' in f]),
        tables={t: first(cur, t, folder, limit=ROWS, scheme='crs' if crs else 'legacy') for t in ('attack-urls', 'attack-ips', 'accounts', 'login-ips', 'ip-4xx')})
