"""What Suggest with AI reads of one source (AiReads port): the lists for Analysis Settings, the counts of suggested business
rules and the names the site knows (to mask them). Everything here stays on the server until domain/masking.py has replaced the
private values."""
import collections, json

from monishield.domain import analysis, formats, log_formats
from monishield.infrastructure.queries import analysis as q

MAX_SERVICES, MAX_FIELDS, MAX_PATHS, MAX_MESSAGES = 20, 40, 20, 100   # messages are grouped again after masking
SAMPLE = 200
FIELD_FORMATS = ('json', 'logfmt', 'caddy-json')


def _keys(line, fmt):
    """The field names of one line (nested objects: dotted, two levels)."""
    if fmt == 'logfmt': return {k for k, _ in formats.LOGFMT.findall(line)}
    i = line.find('{')
    if i < 0: return set()
    try: o = json.loads(line[i:])
    except (ValueError, RecursionError): return set()
    if not isinstance(o, dict): return set()
    out = set()
    for k, v in o.items():
        if isinstance(v, dict): out.update(f'{k}.{x}' for x in v)
        else: out.add(k)
    return out


class AiReads:
    def __init__(self, ctx): self.ctx = ctx

    def known_names(self, sctx):
        """-> (host and namespace names, user names) the source's data holds."""
        cur = sctx.con.cursor()
        try:
            hosts = [r[0] for r in cur.execute("SELECT DISTINCT ns FROM ingest_file WHERE ns <> '' LIMIT 500").fetchall()]
            users = [r[0] for r in cur.execute('SELECT user_name FROM app_line WHERE user_name IS NOT NULL UNION '
                                               'SELECT user_name FROM http_access WHERE user_name IS NOT NULL LIMIT 500').fetchall()]
            return hosts, users
        finally: cur.close()

    def count(self, sctx, metrics, folder):
        cur = sctx.con.cursor()
        try: return q.count_rules(cur, folder, metrics)
        finally: cur.close()

    def lists(self, sctx, settings):
        """-> dict(folder, services, fields, paths, messages, auto (what Auto picks), access_share) of the newest folder."""
        cur = sctx.con.cursor()
        try:
            folder = q.newest_folder(cur)
            if not folder: return dict(folder=None, services=[])
            lines = q.service_lines(cur, folder)
            fmts = q.formats(cur, folder)
            top = sorted((s for s, n in lines.items() if n), key=lambda s: (-lines[s], s))[:MAX_SERVICES]
            default = analysis.Settings()
            access = q.access(cur, folder, default)
            auto = dict(access_log=access['service'] if access else None,
                        app_logs=q.app_services(cur, folder, default, access['service'] if access else None), request_id=None)
            total_lines = sum(lines.values()) or 1
            share = {s: round(n / total_lines, 3) for s, n in lines.items()}
            paths = []
            for service in top:
                sql, pairs = q.requests_sql(service)
                rows = cur.execute(f'SELECT method, path_key, status // 100 AS cls, count(*) AS n FROM ({sql}) WHERE path_key IS NOT NULL AND status IS NOT NULL '
                                   f'GROUP BY 1, 2, 3 ORDER BY n DESC, 2 LIMIT {MAX_PATHS}', q._args(folder, service, pairs)).fetchall()
                paths += [dict(service=service, method=m or '', path=p, status=f'{int(c)}xx', count=n) for m, p, c, n in rows]
            paths = sorted(paths, key=lambda p: (-p['count'], p['service'], p['path']))[:MAX_PATHS]
            rows = cur.execute(f'SELECT service, any_value(message), count(*) AS n FROM app_line WHERE folder = ? AND message IS NOT NULL '
                               f'GROUP BY service, msg_key ORDER BY n DESC, 1, 2 LIMIT {MAX_MESSAGES}', [folder]).fetchall()
            messages = [dict(service=s, text=m.split('\n', 1)[0], count=n) for s, m, n in rows if s in top and m.strip()]
        finally: cur.close()

        found, by_service, parsed = collections.Counter(), collections.defaultdict(set), 0
        for service in top:
            if fmts.get(service) not in FIELD_FORMATS: continue
            _, newest = self.ctx.loglines.tail(sctx.cfg, [folder], None, service, SAMPLE)
            for line in newest:
                keys = _keys(line, fmts[service])
                if not keys: continue
                parsed += 1
                for k in keys:
                    if len(k) <= 100 and log_formats.FIELD.fullmatch(k):
                        found[k] += 1; by_service[k].add(service)
        fields = [dict(name=k, share=round(n / parsed, 3), services=sorted(by_service[k])) for k, n in sorted(found.items(), key=lambda x: (-x[1], x[0]))[:MAX_FIELDS]]
        auto['request_id'] = next((n for n in analysis.ID_FIELDS if n in found), None)
        return dict(folder=folder, services=[dict(name=s, lines=lines[s], format=fmts.get(s)) for s in top], fields=fields, paths=paths, messages=messages,
                    auto=auto, access_share=share)
