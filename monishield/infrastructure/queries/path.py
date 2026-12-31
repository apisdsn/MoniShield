"""Command Center, Stage 64: the layers of a request (Path of a Request) and the lists behind the map filter.

The population is the one the map counts (agg_flow: the requests of nginx_access and http_access of the folder, same module
expression as queries/map.py), so the map, the country list and the path always agree. Every request belongs to exactly one
layer, the first that matches (LAYERS in that order). The country is the one of the offline location of ip_info, only for an
address that can be drawn (same as the map's points); NULL = internal network or unlocated.
"""
from monishield.domain import timezone
from monishield.infrastructure.derive.steps import LAYER_SOURCES, layer_sql
from monishield.infrastructure.queries.sql import ip_cell, reject
from .map import MOD

LAYERS = ('attack', 'limit', 'denied', 'missing', 'error', 'ok')
FINDINGS = LAYERS[:-1]
TOP_IPS, LATEST = 7, 8

_COUNTRY = "CASE WHEN i.lat IS NOT NULL THEN nullif(i.country, '') END"


def _source(crs, columns=''):
    """SQL: one row per request of the folder ($f): ip, upstream, layer and `columns` (same names in both tables).

    The attack layer is what the attack rules in use flagged: CRS matches, or the old categories, which only the ingress
    log has (the common formats were never classified by the old rules)."""
    return '(' + ' UNION ALL '.join(f'SELECT ip, {up} AS upstream, {layer_sql(crs_hit if crs else old_hit)} AS layer{columns} FROM {table} WHERE folder = $f'
                                    for table, up, crs_hit, old_hit in LAYER_SOURCES) + ')'


def _counts(cur, folder, crs):
    """SQL: rows (ip, upstream, layer, n) of the folder: the aggregate of derive, or the raw rows of a folder that the next
    ingest has not derived again yet (DERIVE_VERSION)."""
    if cur.execute('SELECT 1 FROM path_layer WHERE folder = ? LIMIT 1', [folder]).fetchone():
        return f"(SELECT ip, upstream, {'layer' if crs else 'layer_old'} AS layer, n FROM path_layer WHERE folder = $f)"
    return f'(SELECT ip, upstream, layer, count(*) AS n FROM {_source(crs)} GROUP BY ALL)'


def breakdown(cur, folder, crs, module=None):
    """-> (path, points): path = {total, cells: [[country|None, layer, module, requests], …]};
    points = {(lat, lon): {layer: requests}} for the map's points."""
    rows = cur.execute(f"""
        WITH g AS (SELECT ip, {MOD} AS module, layer, n FROM {_counts(cur, folder, crs)} u WHERE CAST($m AS VARCHAR) IS NULL OR {MOD} = $m)
        SELECT {_COUNTRY} AS country, i.lat, i.lon, g.module, g.layer, sum(g.n)::BIGINT
        FROM g LEFT JOIN ip_info i USING (ip) GROUP BY ALL""", {'f': folder, 'm': module}).fetchall()
    cells, points = {}, {}
    for country, lat, lon, mod, layer, n in rows:
        cells[country, layer, mod] = cells.get((country, layer, mod), 0) + n
        if lat is not None:
            p = points.setdefault((lat, lon), {})
            p[layer] = p.get(layer, 0) + n
    out = sorted(([c, l, m, n] for (c, l, m), n in cells.items()), key=lambda x: (x[0] or '', LAYERS.index(x[1]), x[2]))
    return dict(total=sum(c[3] for c in out), cells=out), points


def request_path(cur, folder, cfg, module=None, layer=None, country=None):
    """-> {ips: the busiest source IPs of the filter, findings: its latest requests that need a look}."""
    module, layer, country = module or None, layer or None, country or None
    if layer is not None and layer not in LAYERS:
        raise reject(400, 'invalid_parameter', f'layer is one of: {", ".join(LAYERS)}.')
    if country is not None and not (len(country) == 2 and country.isascii() and country.isalpha() and country.isupper() and country != 'XX'):
        raise reject(400, 'invalid_parameter', 'country is a two-letter country code.')
    modules = {r[0] for r in cur.execute(f'SELECT DISTINCT {MOD} FROM agg_flow WHERE folder = ?', [folder]).fetchall()}
    if not modules: return dict(ips=[], findings=[])
    if module is not None and module not in modules: raise reject(404, 'not_found', 'Module not found.')
    crs = cfg.attack_rules == 'crs'
    p = dict(f=folder, m=module, l=layer, c=country)
    where = f'(CAST($m AS VARCHAR) IS NULL OR {MOD} = $m) AND (CAST($c AS VARCHAR) IS NULL OR {_COUNTRY} = $c)'
    ips = cur.execute(f"""
        SELECT g.ip, i.asn, i.cc, i.org, {_COUNTRY} AS country, g.n
        FROM (SELECT ip, sum(n)::BIGINT AS n FROM {_counts(cur, folder, crs)} r LEFT JOIN ip_info i USING (ip)
              WHERE {where} AND (CAST($l AS VARCHAR) IS NULL OR layer = $l) GROUP BY ip) g
        LEFT JOIN ip_info i USING (ip) ORDER BY g.n DESC, g.ip LIMIT {TOP_IPS}""", p).fetchall()
    # "Answered" is not a finding, so choosing it keeps all findings of the country
    fp = dict(p, l=None if layer == 'ok' else layer)
    cols = ', ts_utc, method, path, status, file_id, line_no'
    found = cur.execute(f"""
        SELECT ts_utc, method, path, status, layer, ip, {_COUNTRY} AS country
        FROM {_source(crs, cols)} r LEFT JOIN ip_info i USING (ip)
        WHERE {where} AND layer <> 'ok' AND (CAST($l AS VARCHAR) IS NULL OR layer = $l)
        ORDER BY ts_utc DESC, file_id DESC, line_no DESC LIMIT {LATEST}""", fp).fetchall()
    return dict(
        ips=[dict(ip=ip_cell(ip, asn, cc, org), country=c, org=org, n=n) for ip, asn, cc, org, c, n in ips],
        findings=[dict(ts=timezone.current().local(ts).strftime('%Y-%m-%d %H:%M:%S'), method=method, path=(path or '')[:300], status=status, layer=l, ip=ip, country=c)
                  for ts, method, path, status, l, ip, c in found])
