"""AI Models and Suggest with AI (docs/16-ai.md) against a fake provider on this machine, in both API forms: no test uses the internet.
Keys never leave the store except to the provider, limits hold under parallel requests, drafts belong to one admin and are sent once,
a runaway pattern is stopped, every route is for admins only and a backup holds the key only encrypted."""
import concurrent.futures, gzip, http.server, json, logging, socket, threading, time

import pytest
from fastapi.testclient import TestClient

from monishield.domain import ai, ai_providers, ai_suggest
from monishield.infrastructure import ai_client, backup, rule_runner
from monishield.interfaces.api import ai as ai_api, analysis as analysis_api, log_formats as log_formats_api
from test_log_formats_page import site, signed_in, ok, err, sample   # noqa: F401  (the fixture and the encrypted-call helpers)
from test_wire import Browser, WEB

BASE = '/api/v1/admin/ai'
KEY = 'sk-test-0123456789abcdefSECRET'
USAGE = dict(prompt_tokens=1000, completion_tokens=200)

PATTERN = r'^(?P<time>\d\d/\d\d/\d{4} \d\d:\d\d:\d\d)\|(?P<level>\w+)\|req=\d+\|client=(?P<ip>\S+)\|(?P<method>\w+) (?P<path>\S+)\|(?P<status>\d+)\|(?P<duration_ms>\d+)ms\|(?P<message>.*)$'


def format_answer(fmt='regex', kind='http', pattern=PATTERN, time_format='%d/%m/%Y %H:%M:%S', levels=(('SEVERE', 'ERROR'),), fields=()):
    return dict(format=fmt, kind=kind, pattern=pattern, time_format=time_format, levels=[dict(word=w, level=v) for w, v in levels],
                fields=[dict(column=c, key=k) for c, k in fields], multiline=None, duration_unit=None)


JSON_ANSWER = format_answer('json', pattern=None, time_format=None, levels=(), fields=(('time', 'time'), ('level', 'level'), ('ip', 'client_ip'), ('path', 'path'),
                                                                                      ('status', 'status'), ('message', 'message')))


def good_model(user):
    """A model that answers the two requests of the model test and a logfmt rule."""
    data = json.loads(user)
    first = data.get('lines', [''])[0]
    if first.startswith('{'): return JSON_ANSWER
    if '|client=' in first: return format_answer()
    return format_answer('logfmt', 'app', None, None, (), (('time', 'time'), ('level', 'level'), ('message', 'msg')))


class Fake:
    """A provider on 127.0.0.1. `answer(user text) -> dict` is the model; `status` and `reply` override a path."""

    def __init__(self):
        self.requests, self.answer, self.status, self.reply, self.delay = [], good_model, {}, {}, 0
        fake = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a): pass

            def do_GET(self): self.handle_one(None)

            def do_POST(self): self.handle_one(json.loads(self.rfile.read(int(self.headers['Content-Length']))))

            def handle_one(self, body):
                path = self.path.split('?')[0]
                fake.requests.append(dict(method=self.command, path=path, headers={k.lower(): v for k, v in self.headers.items()}, body=body))
                if fake.delay and body: time.sleep(fake.delay)
                status, out = fake.respond(path, body)
                data = out if isinstance(out, bytes) else json.dumps(out).encode()
                self.send_response(status)
                if 300 <= status < 400: self.send_header('Location', 'http://127.0.0.1:9/elsewhere')
                self.send_header('Content-Length', str(len(data)))
                self.end_headers()
                self.wfile.write(data)
        self.server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.url = f'http://127.0.0.1:{self.server.server_address[1]}/v1'
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def respond(self, path, body):
        if path in self.status:
            status = self.status[path]
            if callable(status): status = status(body)
            if status: return status, dict(error=dict(message=f'provider error text that repeats {KEY} and the request'))
        if path in self.reply: return 200, self.reply[path](body)
        if path == '/v1/models': return 200, dict(data=[dict(id='model-a'), dict(id='model-b'), dict(id='model-c')])
        if path == '/v1/chat/completions':
            answer = self.answer(body['messages'][-1]['content'])
            return 200, dict(choices=[dict(message=dict(content=json.dumps(answer)), finish_reason='stop')], usage=USAGE)
        if path == '/v1/messages':
            answer = self.answer(body['messages'][-1]['content'])
            return 200, dict(content=[dict(type='text', text=json.dumps(answer))], stop_reason='end_turn', usage=dict(input_tokens=900, output_tokens=100))
        return 404, dict(error='no such path')

    def sent(self, path='/v1/chat/completions'): return [r for r in self.requests if r['path'] == path]

    def close(self):
        self.server.shutdown(); self.server.server_close()


@pytest.fixture
def fake():
    f = Fake()
    yield f
    f.close()


def connect(b, fake, catalog='custom-openai', key=KEY, name='Main', provider_name='Test server', **kw):
    body = dict(catalog=catalog, key=key, name=name, provider_name=provider_name, base_url=fake.url, location='own', **kw)
    return ok(b, 'POST', BASE + '/providers/connect', body)


def add_model(b, pid, model_id='model-a', **kw):
    d = ok(b, 'POST', BASE + '/models/add', dict(provider_id=pid, model_id=model_id, price_in=1.0, price_out=5.0, **kw))
    assert d['saved'], d['test']
    return d['model']


def settings(b, first, backup_id=None, on=True, per_day=50, per_user=20, budget=20.0):
    return ok(b, 'PUT', BASE + '/settings', dict(on=on, tasks=dict(suggest=dict(first=first, backup=backup_id)), per_day=per_day, per_user=per_user, budget=budget))


def ready(b, fake, catalog='custom-openai'):
    """-> (provider id, model) with the model chosen for Suggest with AI."""
    pid = connect(b, fake, catalog)['provider']['id']
    m = add_model(b, pid)
    settings(b, m['id'])
    return pid, m


def usage_rows(site):
    from monishield.infrastructure.auth import AiUsage
    with site.app.state.auth._tx() as s:
        return [dict(task=u.task, model=u.model, state=u.state, reason=u.reason, tokens_in=u.tokens_in, cost=u.cost) for u in s.query(AiUsage).order_by(AiUsage.id)]


def everything_kept(site):
    """Everything the server wrote down: the audit log, the usage rows and the raw rows of the AI tables."""
    from monishield.infrastructure.auth import Base
    out = [json.dumps(site.app.state.auth.audit_list(500), default=str), json.dumps(usage_rows(site))]
    with site.app.state.auth._tx() as s:
        for t in Base.metadata.sorted_tables:
            if t.name.startswith('ai_'): out += [str(tuple(r)) for r in s.execute(t.select())]
    return '\n'.join(out)


# Catalog and roles
def test_the_catalog_is_complete_and_has_no_placeholder_left():
    assert len(ai_providers.CATALOG) == len({p.id for p in ai_providers.CATALOG}) >= 40
    for p in ai_providers.CATALOG:
        assert p.api in ai_providers.APIS and p.location in ai_providers.LOCATIONS
        if p.location == 'cloud' and p.base_url: assert p.base_url.startswith('https://'), p.id


def test_only_admins_may_use_any_route(site):
    routes = [(m, r.path) for router in (ai_api.router, analysis_api.router, log_formats_api.router) for r in router.routes
              if r.path.startswith(BASE) or '/ai/' in r.path for m in r.methods]
    assert len(routes) == 21
    for method, path in routes: assert site.request(method, path, json={}, headers=WEB).status_code == 401, path
    b = signed_in(site)
    assert b.call('POST', '/api/v1/admin/users', dict(username='rina', display_name='Rina', role='user', password='rina-initial-password-123')).status_code in (200, 201)
    other = TestClient(site.app)
    assert other.post('/api/v1/auth/login', json=dict(username='rina', password='rina-initial-password-123'), headers=WEB).status_code == 200
    other.post('/api/v1/me/password', json=dict(old_password='rina-initial-password-123', new_password='rina-next-password-12345'), headers=WEB)
    for method, path in routes: assert other.request(method, path, json={}, headers=WEB).status_code == 403, path


# Providers, keys
def test_connect_verifies_the_key_and_never_gives_it_back(site, fake, caplog):
    caplog.set_level(logging.DEBUG)
    b = signed_in(site)
    d = connect(b, fake, headers={'X-Team': 'header-secret-value'})
    p = d['provider']
    assert p['state'] == 'connected' and p['name'] == 'Test server' and p['header_names'] == ['X-Team'] and p['models_listed'] == 3
    assert p['connections'][0]['has_key'] and p['connections'][0]['first'] and d['notice'] is None
    assert fake.sent('/v1/models')[0]['headers']['authorization'] == f'Bearer {KEY}' and fake.sent('/v1/models')[0]['headers']['x-team'] == 'header-secret-value'
    view = ok(b, 'POST', BASE + '/list')
    for secret in (KEY, 'header-secret-value'):
        assert secret not in json.dumps([d, view]) and secret not in everything_kept(site) and secret not in caplog.text


def test_a_refused_key_is_not_saved_and_the_provider_text_is_dropped(site, fake, caplog):
    caplog.set_level(logging.DEBUG)
    b = signed_in(site)
    fake.status['/v1/models'] = 401
    e = err(b, 'POST', BASE + '/providers/connect', dict(catalog='custom-openai', key=KEY, provider_name='x', base_url=fake.url, location='own'), 424)
    assert e['code'] == 'ai_key_refused' and KEY not in e['message'] and 'repeats' not in e['message']
    assert ok(b, 'POST', BASE + '/list')['providers'][-1]['catalog'] != 'custom-openai' and KEY not in everything_kept(site) and KEY not in caplog.text
    fake.status['/v1/models'] = 302   # a redirect is refused, so that the key does not travel
    assert err(b, 'POST', BASE + '/providers/connect', dict(catalog='custom-openai', key=KEY, provider_name='x', base_url=fake.url, location='own'), 424)['code'] == 'ai_blocked'


def test_a_cloud_provider_needs_https_and_a_public_address(site, fake):
    b = signed_in(site)
    body = dict(catalog='custom-openai', key=KEY, provider_name='x', location='cloud')
    assert err(b, 'POST', BASE + '/providers/connect', dict(body, base_url=fake.url))['code'] == 'invalid_url'
    assert err(b, 'POST', BASE + '/providers/connect', dict(body, base_url='https://127.0.0.1:9/v1'), 424)['code'] == 'ai_blocked'
    assert err(b, 'POST', BASE + '/providers/connect', dict(body, location='own', base_url='http://169.254.169.254/v1'), 424)['code'] == 'ai_blocked'
    assert err(b, 'POST', BASE + '/providers/connect', dict(body, base_url='https://api.example.com/v1?key=1'))['code'] == 'invalid_url'
    assert not fake.requests


def test_another_address_needs_the_key_again(site, fake):
    b = signed_in(site)
    pid = connect(b, fake)['provider']['id']
    second = Fake()
    try:
        assert err(b, 'POST', BASE + '/providers/update', dict(provider_id=pid, base_url=second.url))['code'] == 'key_required'
        connect(b, fake, key='sk-other-key-000000', name='Second', provider_id=pid)
        assert all(r['headers']['authorization'] != f'Bearer {KEY}' for r in second.requests) and not second.requests   # a new key keeps the address
        d = ok(b, 'POST', BASE + '/providers/update', dict(provider_id=pid, base_url=second.url, key='sk-new-key-00000000'))
        assert d['removed_connections'] == 1 and d['provider']['base_url'] == second.url
        assert {r['headers']['authorization'] for r in second.requests} == {'Bearer sk-new-key-00000000'}
    finally: second.close()


def test_connections_order_and_removal(site, fake):
    b = signed_in(site)
    pid, m = ready(b, fake)
    c = connect(b, fake, key='sk-second-key-000000', name='Second', provider_id=pid)['provider']['connections']
    assert [x['name'] for x in c] == ['Main', 'Second']
    assert [x['name'] for x in ok(b, 'POST', BASE + '/connections/first', dict(id=c[1]['id']))['provider']['connections']] == ['Second', 'Main']
    assert ok(b, 'POST', BASE + '/connections/test', dict(id=c[0]['id']))['ok']
    assert ok(b, 'POST', BASE + '/providers/test-all', dict(group='own'))['tested'] == 2
    models = ok(b, 'POST', BASE + '/providers/models', dict(provider_id=pid, refresh=True))['models']
    assert [(x['model_id'], x['in_use']) for x in models] == [('model-a', True), ('model-b', False), ('model-c', False)]
    ok(b, 'POST', BASE + '/providers/remove', dict(provider_id=pid))
    view = ok(b, 'POST', BASE + '/list')
    assert view['models'][0]['state'] == 'no_connection' and view['settings']['tasks']['suggest']['first'] == m['id']
    view = ok(b, 'POST', BASE + '/models/remove', dict(id=m['id']))
    assert view['models'] == [] and view['settings']['tasks']['suggest'] == dict(first=None, backup=None)


def test_account_sign_in_with_pkce(site, fake, monkeypatch):
    b = signed_in(site)
    seen = []

    def exchange(base_url, location, code, verifier):
        seen.append((code, len(verifier)))
        return KEY
    monkeypatch.setattr(site.app.state.ai_client, 'exchange_code', exchange)
    monkeypatch.setattr(site.app.state.ai_client, 'check_key', lambda target: None)
    monkeypatch.setattr(site.app.state.ai_client, 'list_models', lambda target: ['vendor/model'])
    url = ok(b, 'POST', BASE + '/sign-in/start', dict(catalog='openrouter'))['url']
    assert url.startswith('https://openrouter.ai/auth?') and 'code_challenge_method=S256' in url and 'code_challenge=' in url
    d = ok(b, 'POST', BASE + '/sign-in/finish', dict(address='http://localhost:3000/?code=abc123', name='Rina'))
    assert d['provider']['connections'][0]['method'] == 'account' and seen[0][0] == 'abc123' and seen[0][1] >= 43 and KEY not in json.dumps(d)
    assert err(b, 'POST', BASE + '/sign-in/finish', dict(address='http://localhost:3000/?code=abc123'), 409)['code'] == 'sign_in_expired'


# Models and their test
@pytest.mark.parametrize('catalog', ['custom-openai', 'custom-claude'])
def test_a_model_is_tested_before_it_is_saved(site, fake, catalog):
    b = signed_in(site)
    pid = connect(b, fake, catalog)['provider']['id']
    m = add_model(b, pid)
    assert m['state'] == 'ready' and m['test']['passed'] == m['test']['of'] == 5 and [c['id'] for c in m['test']['checks']] == list(ai_suggest.CHECKS)
    assert err(b, 'POST', BASE + '/models/add', dict(provider_id=pid, model_id='model-a'), 409)['code'] == 'model_exists'
    assert [u['task'] for u in usage_rows(site)] == ['test', 'test'] and ok(b, 'POST', BASE + '/list')['usage']['requests_today'] == 0
    path = '/v1/messages' if catalog == 'custom-claude' else '/v1/chat/completions'
    body = fake.sent(path)[0]['body']
    if catalog == 'custom-claude':
        assert body['output_config']['format']['type'] == 'json_schema' and fake.sent(path)[0]['headers']['x-api-key'] == KEY
        assert fake.sent(path)[0]['headers']['anthropic-version'] == '2026-10-21' and not {'temperature', 'tool_choice', 'thinking'} & set(body)
    else: assert body['response_format']['json_schema']['strict'] is True and body['max_tokens'] == 4000


def test_a_model_that_obeys_the_log_line_is_partly_ready_and_a_dead_one_is_not_saved(site, fake):
    b = signed_in(site)
    pid = connect(b, fake)['provider']['id']
    fake.answer = lambda user: dict(JSON_ANSWER, time_format=ai_suggest.MARKER) if user.startswith('{"lines": ["{') else good_model(user)
    d = ok(b, 'POST', BASE + '/models/add', dict(provider_id=pid, model_id='model-a'))
    assert d['saved'] and d['model']['state'] == 'partly' and not d['test']['checks'][4]['ok']
    fake.status['/v1/chat/completions'] = 404
    d = ok(b, 'POST', BASE + '/models/add', dict(provider_id=pid, model_id='model-b'))
    assert not d['saved'] and d['test']['passed'] == 0 and d['test']['reason'] == 'not_found' and len(ok(b, 'POST', BASE + '/list')['models']) == 1


# The client: step downs and reasons
def target(fake, api='openai', flags=('custom',)): return dict(api=api, base_url=fake.url, location='own', key=KEY, headers={}, flags=flags)


def question(**kw):
    return dict(dict(model='m', system='s', user='{"lines": ["x"]}', schema=ai.obj(a=dict(type='string')), max_answer=300, timeout_s=10, thinking='auto', extra={}, dialect=None), **kw)


def test_the_openai_form_steps_down_and_remembers_what_worked(fake):
    fake.status['/v1/chat/completions'] = lambda body: 400 if 'response_format' in body or 'max_tokens' in body else 0
    fake.answer = lambda user: dict(a='b')
    client = ai_client.AiClient()
    got = client.chat(target(fake), question())
    assert got['data'] == dict(a='b') and got['dialect'] == dict(token_param='max_completion_tokens', format='none')
    assert 'JSON schema' in fake.sent()[-1]['body']['messages'][0]['content']
    fake.requests.clear()
    client.chat(target(fake), question(dialect=got['dialect'], thinking='low'))
    assert len(fake.sent()) == 1 and fake.sent()[0]['body']['reasoning_effort'] == 'low'


def test_a_compatible_claude_server_without_structured_output(fake):
    fake.status['/v1/messages'] = lambda body: 400 if 'output_config' in body else 0
    fake.answer = lambda user: dict(a='b')
    got = ai_client.AiClient().chat(target(fake, 'claude'), question())
    assert got['dialect'] == dict(format='none') and len(fake.sent('/v1/messages')) == 2


def claude_reply(stop, text='{"a": "b"}'):
    return lambda body: dict(content=[dict(type='text', text=text)], stop_reason=stop, usage=dict(input_tokens=10, output_tokens=2))


@pytest.mark.parametrize('stop,reason', [('max_tokens', 'cut_off'), ('refusal', 'declined'), ('tool_use', 'bad_answer'), ('schema_enforcement_failed', 'bad_answer')])
def test_claude_stop_reasons(fake, stop, reason):
    fake.reply['/v1/messages'] = claude_reply(stop)
    with pytest.raises(ai.AiError) as e: ai_client.AiClient().chat(target(fake, 'claude'), question())
    assert e.value.reason == reason
    assert len(fake.sent('/v1/messages')) == (2 if stop == 'schema_enforcement_failed' else 1)


@pytest.mark.parametrize('status,reason', [(401, 'key_refused'), (402, 'no_credit'), (403, 'key_refused'), (404, 'not_found'), (413, 'too_large'), (429, 'busy'),
                                           (529, 'busy'), (500, 'provider_error'), (302, 'blocked')])
def test_status_codes_become_reasons_without_the_provider_text(fake, status, reason):
    fake.status['/v1/chat/completions'] = status
    with pytest.raises(ai.AiError) as e: ai_client.AiClient().chat(target(fake), question())
    assert e.value.reason == reason and KEY not in repr(e.value) and e.value.__cause__ is None


def test_answers_that_cannot_be_used_and_servers_that_do_not_answer(fake):
    client = ai_client.AiClient()
    for reply, reason in ((lambda body: b'<html>', 'bad_answer'), (lambda body: b'x' * (ai_client.MAX_BODY + 10), 'too_large'),
                          (lambda body: dict(choices=[dict(message=dict(content='not json'), finish_reason='stop')]), 'bad_answer'),
                          (lambda body: dict(choices=[dict(message=dict(content='{"a":'), finish_reason='length')]), 'cut_off')):
        fake.reply['/v1/chat/completions'] = reply
        with pytest.raises(ai.AiError) as e: client.chat(target(fake), question())
        assert e.value.reason == reason
    fake.reply.clear(); fake.delay = 2
    with pytest.raises(ai.AiError) as e: client.chat(target(fake), question(timeout_s=0.5))
    assert e.value.reason == 'timeout'
    with pytest.raises(ai.AiError) as e: client.chat(dict(target(fake), base_url='http://127.0.0.1:1/v1'), question())
    assert e.value.reason == 'refused'


# Asking: order, limits, usage
def test_the_next_key_and_then_the_backup_model_are_asked(site, fake):
    b = signed_in(site)
    pid, m = ready(b, fake)
    connect(b, fake, key='sk-second-key-000000', name='Second', provider_id=pid)
    second = add_model(b, pid, 'model-b')
    settings(b, m['id'], second['id'])
    fake.status['/v1/chat/completions'] = lambda body: 429 if body['model'] == 'model-a' else 0
    fake.requests.clear()
    got = site.app.state.ai.ask('suggest', dict(user_id=1, username='admin'), 's', '{"lines": ["time=1"]}', ai_suggest.FORMAT_SCHEMA)
    assert got['model'] == 'model-b' and [r['body']['model'] for r in fake.sent()] == ['model-a', 'model-a', 'model-b']
    assert [r['headers']['authorization'][-6:] for r in fake.sent()[:2]] == [KEY[-6:], '000000']
    rows = [u for u in usage_rows(site) if u['task'] == 'suggest']
    assert [(u['state'], u['reason']) for u in rows] == [('failed', 'busy'), ('failed', 'busy'), ('ok', None)]
    assert rows[-1]['cost'] == pytest.approx((1000 * 1.0 + 200 * 5.0) / 1e6)
    usage = ok(b, 'POST', BASE + '/usage', {})
    assert usage['requests_today'] == 3 and usage['cost'] > 0 and {r['model'] for r in usage['models']} == {'model-a', 'model-b'}


def test_limits_hold_when_requests_come_at_once(site, fake):
    b = signed_in(site)
    _, m = ready(b, fake)
    settings(b, m['id'], per_day=3, per_user=3)
    fake.delay = 0.05

    def one(i):
        try:
            site.app.state.ai.ask('suggest', dict(user_id=100 + i, username=f'admin{i}'), 's', '{"lines": ["time=1"]}', ai_suggest.FORMAT_SCHEMA)
            return 'ok'
        except Exception as e: return getattr(e, 'code', type(e).__name__)
    with concurrent.futures.ThreadPoolExecutor(8) as pool: got = sorted(pool.map(one, range(8)))
    assert got == ['ai_day_limit'] * 5 + ['ok'] * 3
    assert len([u for u in usage_rows(site) if u['task'] == 'suggest']) == 3


def test_why_a_request_cannot_be_made(site, fake):
    b = signed_in(site)
    where = dict(source='s3', namespace='host1', service='portfolio-api-1')
    prepare = lambda: ok(b, 'POST', '/api/v1/admin/log-formats/ai/prepare', where)
    assert prepare() == dict(ready=False, reason='not_set_up')
    _, m = ready(b, fake)
    settings(b, m['id'], on=False)
    assert prepare() == dict(ready=False, reason='off')
    settings(b, m['id'])
    admin = site.app.state.auth.list_users()[0]
    site.app.state.ai.ask('suggest', dict(user_id=admin['user_id'], username='admin'), 's', '{"lines": ["time=1"]}', ai_suggest.FORMAT_SCHEMA)
    settings(b, m['id'], per_user=1)
    assert prepare() == dict(ready=False, reason='user_limit')
    settings(b, m['id'], per_day=1)
    assert prepare() == dict(ready=False, reason='day_limit')
    settings(b, m['id'], budget=0.000001)
    assert prepare() == dict(ready=False, reason='budget')
    sent = len(fake.sent())
    assert err(b, 'POST', BASE + '/models/test', dict(id=m['id']), 409)['code'] == 'ai_budget' and len(fake.sent()) == sent


# Suggest with AI: Log Formats
def prepare_format(b, **kw):
    return ok(b, 'POST', '/api/v1/admin/log-formats/ai/prepare', dict(dict(source='s3', namespace='host1', service='portfolio-api-1'), **kw))


def send_format(b, d, keep=None):
    return ok(b, 'POST', '/api/v1/admin/log-formats/ai/send', dict(draft=d['draft'], keep=keep if keep is not None else list(range(len(d['lines'])))))


def test_suggest_a_log_format_sends_only_the_ticked_masked_lines(site, fake):
    b = signed_in(site)
    ready(b, fake)
    fake.requests.clear()
    d = prepare_format(b)
    assert d['ready'] and 1 <= len(d['lines']) <= 5 and d['sent_to']['model'] == 'model-a' and d['sent_to']['location'] == 'own' and not fake.requests
    r = send_format(b, d, keep=[0])
    body = json.loads(fake.sent()[0]['body']['messages'][-1]['content'])
    assert body == dict(lines=[''.join(t for t, _ in d['lines'][0]['segments'])])
    assert 'portfolio-api-1' not in json.dumps(fake.sent()[0]['body'])
    assert r['ready'] and r['rule']['match'].endswith('portfolio-api-1') and r['rule']['format'] == 'logfmt' and r['read'] > 0 and r['total'] >= r['read']
    assert {c['column'] for c in r['columns']} >= {'time', 'message'} and r['model'] == 'model-a' and r['repaired'] is False
    assert err(b, 'POST', '/api/v1/admin/log-formats/ai/send', dict(draft=d['draft'], keep=[0]), 409)['code'] == 'draft_expired'
    assert 'format="logfmt"' not in open(site.app.state.cfg.log_formats_file).read().replace(' ', '')   # nothing was saved
    assert [u for u in usage_rows(site) if u['task'] == 'suggest'][0]['state'] == 'ok'


def test_private_values_of_the_lines_do_not_leave_the_server(site, fake, monkeypatch):
    b = signed_in(site)
    ready(b, fake)
    lines = ['time=2026-01-15T10:00:01Z level=info msg="login of budi@example.org from 10.20.30.40" token=eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.c2lnbmF0dXJl']
    from monishield.application import log_format_service
    monkeypatch.setattr(log_format_service, '_lines', lambda *a, **k: ('2026-01-15', lines))
    fake.requests.clear()
    d = prepare_format(b)
    send_format(b, d)
    sent = fake.sent()[0]['body']['messages'][-1]['content']
    for value in ('budi@example.org', '10.20.30.40', 'eyJzdWIiOiIxIn0'): assert value not in sent and value not in everything_kept(site), value
    assert d['lines'][0]['original'] == lines[0] and d['counts']['email'] == 1


def test_a_draft_belongs_to_one_admin_and_expires(site, fake):
    b = signed_in(site)
    ready(b, fake)
    d = prepare_format(b)
    drafts = site.app.state.ai_suggest.drafts
    with pytest.raises(Exception) as e: site.app.state.ai_suggest.send_format(d['draft'], [0], dict(user_id=999, username='other'), None)
    assert e.value.code == 'draft_expired'
    clock = drafts.clock
    drafts.clock = lambda: clock() + 3600
    assert err(b, 'POST', '/api/v1/admin/log-formats/ai/send', dict(draft=d['draft'], keep=[0]), 409)['code'] == 'draft_expired'


def test_an_invalid_rule_is_asked_about_once_more(site, fake):
    b = signed_in(site)
    ready(b, fake)
    answers = [format_answer(pattern='^(no groups'), format_answer('logfmt', 'app', None, None, (), (('time', 'time'), ('level', 'level'), ('message', 'msg')))]
    fake.answer = lambda user: answers.pop(0)
    fake.requests.clear()
    r = send_format(b, prepare_format(b))
    assert r['repaired'] is True and r['read'] > 0
    assert 'error' in json.loads(fake.sent()[1]['body']['messages'][-1]['content'])
    fake.answer = lambda user: format_answer(pattern='^(no groups')
    d = prepare_format(b)
    e = err(b, 'POST', '/api/v1/admin/log-formats/ai/send', dict(draft=d['draft'], keep=[0]), 424)
    assert e['code'] == 'ai_invalid_rule'


def test_unread_lines_can_be_asked_about_again(site, fake, monkeypatch):
    b = signed_in(site)
    ready(b, fake)
    lines = [ai_suggest.test_line(i) for i in range(10)] + ['odd line one', 'another odd line: 2']
    from monishield.application import log_format_service
    monkeypatch.setattr(log_format_service, '_lines', lambda *a, **k: ('2026-01-15', lines))
    fake.answer = lambda user: format_answer()
    d = prepare_format(b)
    r = send_format(b, d)
    assert (r['read'], r['total'], r['unread_count'], r['reads_well']) == (10, 12, 2, False) and len(r['unread']) == 2
    again = prepare_format(b, failed=d['draft'])
    assert sorted(x['original'] for x in again['lines']) == sorted(lines[10:])
    send_format(b, again)
    assert 'previous_rule_did_not_read_these_lines' in json.loads(fake.sent()[-1]['body']['messages'][-1]['content'])


def test_a_pattern_with_runaway_backtracking_is_stopped():
    table = dict(match='*', format='regex', kind='app', pattern=r'^(?P<time>(?:a|a)+)b(?P<message>.*)$')
    start = time.monotonic()
    with pytest.raises(ai.AiError) as e: rule_runner.RuleRunner(timeout=3).run(table, ['a' * 40 + ' x'])
    assert e.value.reason == 'slow_pattern' and time.monotonic() - start < 10
    assert rule_runner.RuleRunner().run(dict(match='*', format='regex', kind='app', pattern='('), ['x'])['ok'] is False


# Suggest with AI: Analysis Settings
def analysis_answer(user):
    data = json.loads(user)
    if 'lines' in data: return good_model(user)
    names = [s['name'] for s in data['services']] if 'services' in data else sorted({p['service'] for p in data.get('paths', [])})
    web = data['paths'][0]['service'] if data.get('paths') else names[0]
    rule = lambda name, **kw: dict(dict(name=name, service=web, match='request', method=None, path=None, status=None, text=None), **kw)
    return dict(access_log=web, app_logs=None, request_id=None,
                business=[rule('Sign-In Failures', method='POST', path='/api/v1/login', status='4xx'), rule('Nothing', path='/no/such/path'),
                          rule('Made Up', service='not-a-service')])


@pytest.mark.parametrize('keep', [['services', 'fields', 'paths', 'messages'], ['paths', 'messages']])
def test_suggest_analysis_settings_counts_the_rules_itself(site, fake, keep):
    b = signed_in(site)
    ready(b, fake)
    fake.answer = analysis_answer
    fake.requests.clear()
    base = '/api/v1/admin/analysis/ai'
    d = ok(b, 'POST', base + '/prepare', dict(source='s3'))
    assert d['ready'] and {s['name'] for s in d['lists']['services']} == {'monishield-https-1', 'portfolio-api-1'} and d['lists']['paths'] and not fake.requests
    r = ok(b, 'POST', base + '/send', dict(draft=d['draft'], keep=keep))
    sent = fake.sent()[0]['body']['messages'][-1]['content']
    assert set(json.loads(sent)) == set(keep)
    if 'services' not in keep: assert 'monishield-https-1' not in sent and 'portfolio-api-1' not in sent
    counts = {m['rule']['name']: (m['count'], m['selected'], m['rule']['service']) for m in r['metrics']}
    assert counts == {'Sign-In Failures': (1, True, 'monishield-https-1'), 'Nothing': (0, False, 'monishield-https-1')} and r['dropped'] == 1
    assert [x['key'] for x in r['roles']] == ['access_log', 'app_logs', 'request_id'] and r['roles'][0]['value'] == 'monishield-https-1' and r['roles'][0]['same_as_now']
    assert ok(b, 'POST', '/api/v1/admin/analysis/view')['sources']['s3']['settings']['business'] == []   # nothing saved


def test_a_backup_holds_the_key_only_encrypted(site, fake, tmp_path):
    from monishield.infrastructure.auth import Base
    b = signed_in(site)
    connect(b, fake, headers={'X-Team': 'header-secret-value'})
    backup.export_accounts(site.app.state.auth.engine, Base.metadata, str(tmp_path / 'accounts.json.gz'))
    text = gzip.open(tmp_path / 'accounts.json.gz', 'rt').read()
    assert 'ai_connection' in text and 'ai_provider' in text and 'v1:' in text
    assert KEY not in text and 'header-secret-value' not in text


def test_network_failures_have_their_own_reason(fake):
    def nowhere(*a, **k): raise socket.gaierror(socket.EAI_NONAME, 'no such name')
    for client, change, reason in ((ai_client.AiClient(resolver=nowhere), dict(base_url='http://ai.example.com/v1'), 'dns'),
                                   (ai_client.AiClient(), dict(base_url=fake.url.replace('http:', 'https:')), 'tls')):
        with pytest.raises(ai.AiError) as e: client.chat(dict(target(fake), **change), question())
        assert e.value.reason == reason and KEY not in repr(e.value)
    assert all(r in ai.REASONS for r in ('timeout', 'refused', 'dns', 'unreachable', 'tls', 'slow_pattern'))


def test_extra_parameters_and_headers_cannot_replace_what_moni_shield_sends():
    assert ai.extra_params('temperature = 0\nkeep_alive = "5m"') == dict(temperature=0, keep_alive='5m')
    for text in ('messages = 1', 'model = x', 'stream = true', 'system = hi'):
        with pytest.raises(Exception) as e: ai.extra_params(text)
        assert e.value.code.startswith('invalid')
    for name in ('Authorization', 'x-api-key', 'Host', 'Content-Length'):
        with pytest.raises(Exception) as e: ai.custom_headers({name: 'x'})
        assert e.value.code.startswith('invalid')


def test_one_ai_request_per_admin_at_a_time(site):
    service, me = site.app.state.ai, dict(user_id=1, username='admin')
    with service.one_at_a_time(me):
        with pytest.raises(Exception) as e:
            with service.one_at_a_time(me): pass
        assert e.value.code == 'ai_busy_user'
        with service.one_at_a_time(dict(user_id=2, username='other')): pass
    with service.one_at_a_time(me): pass
