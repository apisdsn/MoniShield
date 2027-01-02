"""Suggest with AI for Log Formats and Analysis Settings (docs/16-ai.md), in two steps: `prepare` shows exactly what would be sent
(masked) and keeps it as a draft on the server; `send` sends what the admin left ticked of that draft, never text from the browser,
then checks the answer on the original data. Nothing is saved: the pages' own Save buttons do that.

A draft belongs to one admin, lives DRAFT_SECONDS and is sent once."""
import json, re, secrets, threading, time

from monishield.application import log_format_service, sources
from monishield.application.ai_service import not_ready
from monishield.domain import ai, ai_suggest, analysis, format_check, log_formats, masking
from monishield.domain.errors import Fail

DRAFT_SECONDS, MAX_DRAFTS = 600, 20
TASK = 'suggest'


class Drafts:
    def __init__(self, clock=time.monotonic):
        self.clock, self._lock, self._items = clock, threading.Lock(), {}

    def _prune(self):
        now = self.clock()
        for k in [k for k, d in self._items.items() if d['expires'] <= now]: del self._items[k]
        while len(self._items) >= MAX_DRAFTS: del self._items[next(iter(self._items))]   # the oldest makes room

    def add(self, user, kind, **data):
        with self._lock:
            self._prune()
            key = secrets.token_urlsafe(16)
            self._items[key] = dict(data, user=user['user_id'], kind=kind, expires=self.clock() + DRAFT_SECONDS, sent=False)
            return key

    def get(self, key, user, kind, use=False):
        with self._lock:
            d = self._items.get(key) if isinstance(key, str) else None
            if not d or d['user'] != user['user_id'] or d['kind'] != kind or d['expires'] <= self.clock() or (use and d['sent']):
                raise Fail('draft_expired', 'This preview has expired or was already sent. Prepare it again.', 409)
            if use: d['sent'] = True
            return d


class AiSuggest:
    def __init__(self, ctx):
        self.ctx, self.drafts = ctx, Drafts()

    def _prepared(self, ready):
        return dict(sent_to=dict(ready['first'], backup=ready['backup']), requests_today=ready['requests_today'], per_day=ready['per_day'])

    # Log format
    def prepare_format(self, source, namespace, service, failed, user, ip):
        ready = self.ctx.ai.readiness(TASK, user)
        if ready['reason']: return dict(ready=False, reason=ready['reason'])
        namespace = namespace or None
        if log_formats.override_key(namespace, service) is None: raise Fail('invalid_parameter', 'The service name cannot be written in a rule.', 400)
        folder, lines = log_format_service._lines(self.ctx, source, namespace, service)
        where = dict(source=source, namespace=namespace, service=service)
        pool, previous = lines, None
        if failed:
            last = self.drafts.get(failed, user, 'format')
            if any(last[k] != v for k, v in where.items()) or not last.get('unread'): raise Fail('draft_expired', 'This preview has expired or was already sent. Prepare it again.', 409)
            pool, lines, previous = last['unread'], last['lines'], last['previous']
        picked = [pool[i] for i in ai_suggest.pick(pool)]
        if not picked: return dict(ready=False, reason='no_lines')
        hosts, users = self.ctx.ai_reads.known_names(self.ctx.sources[source])
        masked = masking.mask(picked, known_hosts=hosts, known_users=users)
        draft = self.drafts.add(user, 'format', **where, lines=lines, masked=masked.texts(), previous=previous)
        self.ctx.auth.audit('ai.prepare', user, f"format source={source} service={service} lines={len(picked)} by {user['username']}", ip)
        return dict(ready=True, draft=draft, service=service, folder=folder, counts=masked.counts,
                    lines=[dict(segments=segments, original=original[:masking.LINE_MAX]) for segments, original in zip(masked.lines, picked)],
                    **self._prepared(ready))

    @staticmethod
    def _kept(keep, count):
        if not isinstance(keep, list) or not keep or any(isinstance(i, bool) or not isinstance(i, int) or not 0 <= i < count for i in keep):
            raise Fail('invalid_parameter', 'keep names at least one of the prepared items.', 400)
        return sorted(set(keep))

    def _try(self, answer, match, lines):
        """-> (rule table or None, result of the runner). The pattern only runs in the runner's own process."""
        try: table = ai_suggest.rule_dict(answer, match)
        except log_formats.FormatError as e: return None, dict(ok=False, error=str(e).split(': ', 1)[-1])
        try: return table, self.ctx.rule_runner.run(table, lines)
        except ai.AiError as e: raise ai.failed(e.reason) from None

    def send_format(self, draft, keep, user, ip):
        d = self.drafts.get(draft, user, 'format')
        keep = self._kept(keep, len(d['masked']))
        ready = self.ctx.ai.readiness(TASK, user)
        if ready['reason']: return dict(ready=False, reason=ready['reason'])
        match = log_formats.override_key(d['namespace'], d['service'])
        with self.ctx.ai.one_at_a_time(user):
            d = self.drafts.get(draft, user, 'format', use=True)
            payload = dict(lines=[d['masked'][i] for i in keep])
            if d['previous']: payload['previous_rule_did_not_read_these_lines'] = d['previous']
            ask = lambda p: self.ctx.ai.ask(TASK, user, ai_suggest.FORMAT_SYSTEM, json.dumps(p, ensure_ascii=False), ai_suggest.FORMAT_SCHEMA)
            answer = ask(payload)
            table, result = self._try(answer['data'], match, d['lines'])
            repaired = False
            if not result['ok'] or not result['read']:   # one repair request, with the reason
                error = ' '.join((result.get('error') or 'The rule read none of the lines.').split())
                try: again = ask(dict(payload, previous_answer=answer['data'], error=error))
                except Fail:
                    if not result['ok']: raise
                else:
                    second, tried = self._try(again['data'], match, d['lines'])
                    if tried['ok'] and (not result['ok'] or tried['read'] >= result['read']): table, result, answer, repaired = second, tried, again, True
            if not result['ok']: raise Fail('ai_invalid_rule', 'The suggested rule cannot be used.', 424)
        current = log_formats.match(log_format_service.rules_now(), d['namespace'], d['service']) or log_formats.Rule('*', 'plain', 'app')
        d['unread'] = result['unread']
        d['previous'] = {k: v for k, v in table.items() if k != 'match'}   # without the service name
        self.ctx.auth.audit('ai.suggest', user, f"format source={d['source']} service={d['service']} read={result['read']}/{result['total']} by {user['username']}", ip)
        return dict(ready=True, draft=draft, model=answer['model'], rule=table, repaired=repaired, read=result['read'], total=result['total'],
                    current_read=format_check.count(current, d['lines'])[0], columns=result['columns'],
                    unread=[x[:format_check.TEXT_MAX] for x in result['unread'][:ai_suggest.UNREAD_SHOWN]], unread_count=result['unread_count'],
                    reads_well=bool(result['total']) and result['read'] >= ai_suggest.READS_WELL * result['total'])

    # Analysis settings
    def prepare_analysis(self, source, user, ip):
        if not sources.valid(source): raise Fail('invalid_parameter', 'source must be s3, kafka or collector.', 400)
        ready = self.ctx.ai.readiness(TASK, user)
        if ready['reason']: return dict(ready=False, reason=ready['reason'])
        data = self.ctx.ai_reads.lists(self.ctx.sources[source], analysis.current(source))
        if not data['folder'] or not data['services']: return dict(ready=False, reason='no_lines')
        texts = ([s['name'] for s in data['services']] + [f['name'] for f in data['fields']] + [p['path'] for p in data['paths']]
                 + [m['text'] for m in data['messages']])
        hosts, users = self.ctx.ai_reads.known_names(self.ctx.sources[source])
        masked = masking.mask(texts, known_hosts=hosts, known_users=users)
        segments = iter(masked.lines)
        plain = lambda seg: ''.join(t for t, _ in seg)
        names = {s['name']: plain(next(segments)) for s in data['services']}   # original service name -> as sent
        services = [dict(s, name=names[s['name']]) for s in data['services']]
        sent = lambda name: names.get(name, name)
        fields, field_of = [], {}
        for f in data['fields']:
            shown = plain(next(segments))
            field_of[shown] = f
            fields.append(dict(name=shown, share=f['share'], services=[sent(x) for x in f['services']]))
        paths = [dict(service=sent(p['service']), method=p['method'], path=next(segments), status=p['status'], count=p['count']) for p in data['paths']]
        messages, seen = [], {}
        for m in data['messages']:
            seg = next(segments)
            seg = _cut(seg, 200)
            key = (sent(m['service']), re.sub(r'\d+', '#', plain(seg)))
            if key in seen:
                seen[key]['count'] += m['count']
                continue
            seen[key] = dict(service=key[0], segments=seg, count=m['count'])
            messages.append(seen[key])
        messages = sorted(messages, key=lambda x: -x['count'])[:20]
        lists = dict(services=services, fields=fields, paths=paths, messages=messages)
        draft = self.drafts.add(user, 'analysis', source=source, folder=data['folder'], lists=lists, names=names, fields=field_of,
                                unmask=masked.unmask, auto=data['auto'], access_share=data['access_share'])
        self.ctx.auth.audit('ai.prepare', user, f"analysis source={source} by {user['username']}", ip)
        return dict(ready=True, draft=draft, folder=data['folder'], lists=lists, counts=masked.counts, **self._prepared(ready))

    def send_analysis(self, draft, keep, user, ip):
        d = self.drafts.get(draft, user, 'analysis')
        if not isinstance(keep, list) or not keep or any(k not in ai_suggest.LISTS for k in keep):
            raise Fail('invalid_parameter', 'keep names at least one of services, fields, paths and messages.', 400)
        ready = self.ctx.ai.readiness(TASK, user)
        if ready['reason']: return dict(ready=False, reason=ready['reason'])
        with self.ctx.ai.one_at_a_time(user):
            d = self.drafts.get(draft, user, 'analysis', use=True)
            payload, alias = _payload(d, keep)
            answer = self.ctx.ai.ask(TASK, user, ai_suggest.ANALYSIS_SYSTEM, json.dumps(payload, ensure_ascii=False), ai_suggest.ANALYSIS_SCHEMA)
        result = self._suggestion(d, answer['data'], alias)
        self.ctx.auth.audit('ai.suggest', user, f"analysis source={d['source']} metrics={len(result['metrics'])} dropped={result['dropped']} by {user['username']}", ip)
        return dict(ready=True, model=answer['model'], folder=d['folder'], **result)

    def _suggestion(self, d, answer, alias):
        """The model's answer -> what the page offers. Every name must be one MoniShield sent; every number is MoniShield's own."""
        back = {shown: original for original, shown in alias.items()}
        service = lambda v: back.get(v) if isinstance(v, str) else None
        restore = lambda v: masking.unmask_text(v, d['unmask']) if isinstance(v, str) else ''
        settings, auto = analysis.current(d['source']), d['auto']

        access = service(answer.get('access_log')) or analysis.AUTO
        apps = answer.get('app_logs')
        apps = list(dict.fromkeys(x for x in map(service, apps) if x)) if isinstance(apps, list) else []
        apps = apps or analysis.AUTO
        field = d['fields'].get(answer.get('request_id')) if isinstance(answer.get('request_id'), str) else None
        rid = field['name'] if field and log_formats.FIELD.fullmatch(field['name']) else analysis.AUTO

        now_access = auto['access_log'] if settings.access_log == analysis.AUTO else settings.access_log
        now_apps = auto['app_logs'] if settings.app_logs == analysis.AUTO else list(settings.app_logs)
        roles = [
            dict(key='access_log', value=access, auto_value=auto['access_log'], services=None,
                 same_as_now=settings.access_log == analysis.AUTO if access == analysis.AUTO else access == now_access,
                 share=d['access_share'].get(auto['access_log'] if access == analysis.AUTO else access)),
            dict(key='app_logs', value=apps, auto_value=auto['app_logs'], services=len(auto['app_logs'] if apps == analysis.AUTO else apps), share=None,
                 same_as_now=settings.app_logs == analysis.AUTO if apps == analysis.AUTO else sorted(apps) == sorted(now_apps)),
            dict(key='request_id', value=rid, auto_value=auto['request_id'], services=len(field['services']) if field else None,
                 share=field['share'] if field else None,
                 same_as_now=rid == settings.request_id or (settings.request_id == analysis.AUTO and rid == auto['request_id'])),
        ]
        same = lambda m: (m.service, m.match, m.method, m.path, m.status, m.text.lower())
        names = {m.name.lower() for m in settings.business}
        rules = {same(m) for m in settings.business}
        metrics, dropped = [], 0
        items = answer.get('business') if isinstance(answer.get('business'), list) else []
        for item in items:
            try:
                if not isinstance(item, dict) or not (svc := service(item.get('service'))): raise analysis.AnalysisError('unknown service')
                table = dict(name=restore(item.get('name')), service=svc, match=item.get('match'))
                for k in ('method', 'path', 'status', 'text'):
                    if item.get(k): table[k] = restore(item[k]) if k in ('path', 'text') else item[k]
                m = analysis.metric_from(table, 'metric')
            except (analysis.AnalysisError, TypeError):
                dropped += 1
                continue
            if m.name.lower() in names or same(m) in rules or len(metrics) >= ai_suggest.MAX_METRICS_SUGGESTED:
                dropped += 1
                continue
            names.add(m.name.lower()); rules.add(same(m)); metrics.append(m)
        counts = self.ctx.ai_reads.count(self.ctx.sources[d['source']], metrics, d['folder'])
        return dict(roles=roles, dropped=dropped,
                    metrics=[dict(rule=m.public(), count=counts[m.name], selected=counts[m.name] > 0) for m in metrics])


def _cut(segments, limit):
    """The first `limit` characters of masked segments."""
    out, room = [], limit
    for text, kind in segments:
        if room <= 0: break
        out.append([text[:room], kind]); room -= len(text)
    return out


def _payload(d, keep):
    """-> (what is sent, original service name -> name as sent). Without the list of service names, services are numbered."""
    lists, names = d['lists'], d['names']
    if 'services' in keep: alias, rename = dict(names), (lambda text: text)
    else:
        numbered = {shown: f'service-{i}' for i, shown in enumerate(names.values(), 1)}
        alias = {original: numbered[shown] for original, shown in names.items()}
        rx = re.compile(r'(?<![A-Za-z0-9])(?:' + '|'.join(re.escape(x) for x in sorted(numbered, key=len, reverse=True)) + r')(?![A-Za-z0-9])', re.I)
        lower = {k.lower(): v for k, v in numbered.items()}
        rename = lambda text: rx.sub(lambda m: lower[m[0].lower()], text)
    plain = lambda seg: rename(''.join(t for t, _ in seg))
    one = lambda name: name if 'services' in keep else rename(name)
    payload = {}
    if 'services' in keep: payload['services'] = lists['services']
    if 'fields' in keep: payload['fields'] = [dict(name=f['name'], share=f['share'], services=[one(x) for x in f['services']]) for f in lists['fields']]
    if 'paths' in keep: payload['paths'] = [dict(service=one(p['service']), method=p['method'], path=plain(p['path']), status=p['status'], count=p['count']) for p in lists['paths']]
    if 'messages' in keep: payload['messages'] = [dict(service=one(m['service']), text=plain(m['segments']), count=m['count']) for m in lists['messages']]
    return payload, alias
