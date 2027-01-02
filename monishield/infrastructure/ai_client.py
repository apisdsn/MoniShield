"""Requests to an AI provider (docs/16-ai.md; AiClient port), standard library only, in the two API forms: OpenAI-compatible
chat completions and the Claude Messages API.

The admin gives addresses, so a request is made like an endpoint check (net.py): the name is resolved once, every address must be
allowed, the connection goes to a checked address with the name for SNI, Host and certificate, one time budget covers everything,
no proxy, no cookies and NO redirects (a key must not travel). A cloud provider needs https and public addresses; an own server
may use http and private or loopback addresses, never link-local (cloud metadata).

Nothing of a provider's error answer is kept: a failure is a reason code (domain/ai.py REASONS), without a cause chain, because
provider texts and library errors can hold keys or log lines."""
import http.client, json, socket, ssl, urllib.parse

from monishield.domain import ai
from monishield.domain import endpoints as rules
from monishield.infrastructure.http_check import split
from monishield.infrastructure.net import UNREACHABLE, Budget, Refused, connect, resolve

USER_AGENT = 'MoniShield'
ANTHROPIC_VERSION = '2026-10-21'
MAX_BODY = 2 * 1024 * 1024
LIST_TIMEOUT = 20
MAX_PAGES, MAX_MODELS = 5, 2000
FORMATS = ('json_schema', 'json_object', 'none')
TOKEN_PARAMS = ('max_tokens', 'max_completion_tokens')
STATUS = {400: 'bad_request', 401: 'key_refused', 402: 'no_credit', 403: 'key_refused', 404: 'not_found', 413: 'too_large', 422: 'bad_request',
          429: 'busy', 529: 'busy'}


def _no_constant(_): raise ValueError('not JSON')


def _count(value): return value if isinstance(value, int) and not isinstance(value, bool) and 0 <= value < 10**9 else 0


def _schema_text(system, schema):
    return f'{system}\n\nAnswer with one JSON object only, matching this JSON schema:\n{json.dumps(schema, separators=(",", ":"))}'


class AiClient:
    def __init__(self, context=ssl.create_default_context, resolver=socket.getaddrinfo, list_timeout=LIST_TIMEOUT):
        self.context, self.resolver, self.list_timeout = context, resolver, list_timeout   # replaced by tests only

    # One request
    def _send(self, budget, method, url, location, headers, body):
        """-> the parsed JSON of a 2xx answer. AiError(reason) for everything else."""
        try:
            scheme, host, port, netloc, target = split(url)
            if location != 'own' and scheme != 'https': raise Refused('blocked')
            addresses = resolve(self.resolver, budget, host, port)
            allowed = (lambda ip: rules.address_allowed(ip, True)) if location == 'own' else rules.address_public
            if not all(allowed(a[1][0]) for a in addresses): raise Refused('blocked')
            stream, _ = connect(budget, addresses)
            try:
                if scheme == 'https':
                    stream.settimeout(budget.left())
                    stream = self.context().wrap_socket(stream, server_hostname=host)
                conn = http.client.HTTPConnection(host, port)
                conn.sock = stream
                stream.settimeout(budget.left())
                conn.putrequest(method, target, skip_host=True, skip_accept_encoding=True)
                sent = {'Host': netloc, 'User-Agent': USER_AGENT, 'Accept': 'application/json', 'Connection': 'close', **headers}
                if body is not None: sent.update({'Content-Type': 'application/json', 'Content-Length': str(len(body))})
                for name, value in sent.items(): conn.putheader(name, value)
                conn.endheaders(body)
                resp = conn.getresponse()
                budget.left()
                if not 200 <= resp.status < 300:
                    raise Refused('blocked' if 300 <= resp.status < 400 else STATUS.get(resp.status) or ('provider_error' if resp.status >= 500 else 'error'))
                data = bytearray()
                while True:
                    budget.left()
                    chunk = resp.read1(65536)
                    if not chunk: break
                    data += chunk
                    if len(data) > MAX_BODY: raise Refused('too_large')
                budget.left()
            finally: stream.close()
            try: return json.loads(bytes(data).decode('utf-8'), parse_constant=_no_constant)
            except (ValueError, RecursionError): raise Refused('bad_answer') from None
        except Refused as e: reason = e.reason
        except (TimeoutError, socket.timeout): reason = 'timeout'
        except ssl.SSLError: reason = 'tls'
        except ConnectionRefusedError: reason = 'refused'
        except OSError as e: reason = 'unreachable' if e.errno in UNREACHABLE else 'error'
        except Exception: reason = 'error'   # noqa: BLE001  a broken answer or header; the text could hold the key
        raise ai.AiError('timeout' if budget.expired else reason)

    # Addresses and headers of a target: dict(api, base_url, location, key, headers, flags)
    @staticmethod
    def _url(target, path):
        base = target['base_url'].rstrip('/')
        if target['api'] == 'claude':
            base = base.removesuffix('/v1') + '/v1'
        return base + path

    @staticmethod
    def _headers(target):
        out = dict(target.get('headers') or {})
        key = target.get('key')
        if target['api'] == 'claude':
            out['anthropic-version'] = ANTHROPIC_VERSION
            if key: out['x-api-key'] = key
        elif key:
            if 'api_key_header' in target.get('flags', ()): out['api-key'] = key
            else: out['Authorization'] = f'Bearer {key}'
        return out

    def _get(self, budget, target, path): return self._send(budget, 'GET', self._url(target, path), target['location'], self._headers(target), None)

    def _post(self, budget, target, path, body):
        return self._send(budget, 'POST', self._url(target, path), target['location'], self._headers(target), json.dumps(body).encode())

    # Models and keys
    def list_models(self, target):
        """-> model ids of the provider, sorted as it gives them."""
        budget, out, after = Budget(self.list_timeout), [], None
        try:
            for _ in range(MAX_PAGES):
                if target['api'] == 'claude':
                    data = self._get(budget, target, '/models?limit=1000' + (f'&after_id={urllib.parse.quote(after)}' if after else ''))
                else: data = self._get(budget, target, '/models')
                rows = data if isinstance(data, list) else data.get('data') if isinstance(data, dict) else None
                if not isinstance(rows, list): raise ai.AiError('bad_answer')
                out += [r['id'] for r in rows if isinstance(r, dict) and isinstance(r.get('id'), str) and 0 < len(r['id']) <= 200 and r['id'].isprintable()]
                after = data.get('last_id') if isinstance(data, dict) and data.get('has_more') else None
                if target['api'] != 'claude' or not isinstance(after, str) or len(out) >= MAX_MODELS: break
        finally: budget.close()
        return list(dict.fromkeys(out))[:MAX_MODELS]

    def check_key(self, target):
        """For a provider whose model list needs no key: ask about the key itself."""
        budget = Budget(self.list_timeout)
        try: self._get(budget, target, '/key')
        finally: budget.close()

    def exchange_code(self, base_url, location, code, verifier):
        """Account sign-in (OAuth with PKCE): the code of the address the admin ended up on -> an API key."""
        budget = Budget(self.list_timeout)
        target = dict(api='openai', base_url=base_url, location=location, key=None)
        try: data = self._post(budget, target, '/auth/keys', dict(code=code, code_verifier=verifier, code_challenge_method='S256'))
        finally: budget.close()
        key = data.get('key') if isinstance(data, dict) else None
        if not isinstance(key, str) or not key: raise ai.AiError('bad_answer')
        return key

    # One question
    def chat(self, target, req):
        """req = dict(model, system, user, schema, max_answer, timeout_s, thinking, extra, dialect)
        -> dict(data (a JSON object), tokens_in, tokens_out, dialect (what worked))."""
        budget = Budget(req['timeout_s'])
        try: return (self._claude if target['api'] == 'claude' else self._openai)(budget, target, req)
        finally: budget.close()

    def _openai(self, budget, target, req):
        dialect = req.get('dialect') or {}
        token = dialect.get('token_param') or ('max_completion_tokens' if 'max_completion_tokens' in target.get('flags', ()) else 'max_tokens')
        start = FORMATS.index(dialect.get('format') or 'json_schema')
        other = TOKEN_PARAMS[1 - TOKEN_PARAMS.index(token)]
        # stepping down on "bad request": the other name of the token limit, then a weaker answer format
        steps = [(t, f) for f in FORMATS[start:] for t in (token, other)]
        for i, (token_param, fmt) in enumerate(steps):
            system = req['system'] if fmt == 'json_schema' else _schema_text(req['system'], req['schema'])
            body = {'model': req['model'], 'messages': [dict(role='system', content=system), dict(role='user', content=req['user'])],
                    token_param: req['max_answer']}
            if fmt == 'json_schema': body['response_format'] = dict(type='json_schema', json_schema=dict(name='answer', strict=True, schema=req['schema']))
            elif fmt == 'json_object': body['response_format'] = dict(type='json_object')
            if req.get('thinking', 'auto') != 'auto': body['reasoning_effort'] = req['thinking']
            body.update(req.get('extra') or {})
            try: data = self._post(budget, target, '/chat/completions', body)
            except ai.AiError as e:
                if e.reason == 'bad_request' and i + 1 < len(steps): continue
                raise
            return dict(self._openai_answer(data), dialect=dict(token_param=token_param, format=fmt))

    @staticmethod
    def _openai_answer(data):
        usage = data.get('usage') if isinstance(data, dict) and isinstance(data.get('usage'), dict) else {}
        used = dict(tokens_in=_count(usage.get('prompt_tokens')), tokens_out=_count(usage.get('completion_tokens')))
        try:
            choice = data['choices'][0]
            message, finish = choice['message'], choice.get('finish_reason')
            content = message.get('content')
            if isinstance(content, list): content = ''.join(p.get('text') or '' for p in content if isinstance(p, dict))
        except (KeyError, IndexError, TypeError, AttributeError): raise ai.AiError('bad_answer', **used) from None
        if finish == 'length': raise ai.AiError('cut_off', **used)
        if finish == 'content_filter' or (not content and message.get('refusal')): raise ai.AiError('declined', **used)
        answer = ai.read_json_object(content)
        if answer is None: raise ai.AiError('bad_answer', **used)
        return dict(data=answer, **used)

    def _claude(self, budget, target, req):
        plain = (req.get('dialect') or {}).get('format') == 'none'
        used, again = dict(tokens_in=0, tokens_out=0), True
        while True:
            body = dict(model=req['model'], max_tokens=req['max_answer'], system=_schema_text(req['system'], req['schema']) if plain else req['system'],
                        messages=[dict(role='user', content=req['user'])])
            if not plain:
                body['output_config'] = dict(format=dict(type='json_schema', schema=req['schema']))
                if req.get('thinking', 'auto') != 'auto': body['output_config']['effort'] = req['thinking']
            body.update(req.get('extra') or {})
            try: data = self._post(budget, target, '/messages', body)
            except ai.AiError as e:
                if e.reason == 'bad_request' and not plain and 'custom' in target.get('flags', ()):   # a compatible server without output_config
                    plain = True
                    continue
                raise ai.AiError(e.reason, **used) from None
            if not isinstance(data, dict): raise ai.AiError('bad_answer', **used)
            usage = data.get('usage') if isinstance(data.get('usage'), dict) else {}
            used['tokens_in'] += sum(_count(usage.get(k)) for k in ('input_tokens', 'cache_creation_input_tokens', 'cache_read_input_tokens'))
            used['tokens_out'] += _count(usage.get('output_tokens'))
            stop = data.get('stop_reason')   # read before the content: a cut or declined answer has content too
            if stop == 'max_tokens': raise ai.AiError('cut_off', **used)
            if stop == 'refusal': raise ai.AiError('declined', **used)
            if stop == 'schema_enforcement_failed' and again:
                again = False
                continue
            if stop != 'end_turn': raise ai.AiError('bad_answer', **used)
            blocks = data.get('content') if isinstance(data.get('content'), list) else []
            texts = [b.get('text') for b in blocks if isinstance(b, dict) and b.get('type') == 'text']
            answer = ai.read_json_object(texts[-1]) if texts else None
            if answer is None: raise ai.AiError('bad_answer', **used)
            return dict(data=answer, dialect=dict(format='none' if plain else 'json_schema'), **used)
