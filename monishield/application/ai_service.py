"""AI Models (docs/16-ai.md): providers and their keys or accounts, the models in use, which model does what, the limits, asking a
model and testing one. Rules: domain/ai*.py; rows and ciphers: ctx.ai_store; requests: ctx.ai_client.

A key is accepted from the admin, encrypted by the store and only read again to send a request: no method here returns, logs or
audits it. A model never gets database access and never saves anything; its answer is data for the caller to check."""
import base64, concurrent.futures, contextlib, datetime, hashlib, json, secrets, threading, time, urllib.parse

from monishield.domain import ai, ai_providers, ai_suggest, endpoints, timezone
from monishield.domain.errors import Fail

SIGN_IN_MINUTES = 10
SIGN_IN_PAGE = 'https://openrouter.ai/auth'
CALLBACK = 'http://localhost:3000/'
MAX_CONNECTIONS, MAX_PROVIDERS, MAX_MODELS = 10, 100, 100
# reasons another key of the same provider cannot change: the backup model is tried next
SAME_ANSWER = ('cut_off', 'declined', 'bad_answer', 'too_large')
NO_ANSWER = ('timeout', 'refused', 'dns', 'unreachable', 'tls', 'blocked', 'provider_error', 'error')
NOT_READY = {
    'off': 'AI is switched off.',
    'not_set_up': 'AI is not set up: choose a model first.',
    'day_limit': 'The AI requests of today are used up.',
    'user_limit': 'Your AI requests of today are used up.',
    'budget': 'The monthly AI budget is used up.',
    'model_day_limit': 'The AI requests of today are used up.',
}


class NotReady(Exception):
    def __init__(self, reason): super().__init__(reason); self.reason = reason


def _utc_iso(t): return t.isoformat() + 'Z' if t else None


def _today():
    return timezone.current().today(datetime.datetime.now(datetime.timezone.utc)).isoformat()


def not_ready(reason):
    code = 'day_limit' if reason == 'model_day_limit' else reason
    return Fail(f'ai_{code}', NOT_READY[reason], 409)


class AiService:
    def __init__(self, ctx, clock=time.monotonic):
        self.ctx, self.clock = ctx, clock
        self._lock, self._busy, self._sign_ins = threading.Lock(), set(), {}

    def _audit(self, action, user, detail, ip=None): self.ctx.auth.audit(action, user, detail, ip)

    # Settings
    def settings(self):
        saved = self.ctx.ai_store.settings() or {}
        out = {**ai.DEFAULT_SETTINGS, **saved}
        out['tasks'] = {t: dict((saved.get('tasks') or {}).get(t) or dict(first=None, backup=None)) for t in ai.TASKS}
        return out

    def save_settings(self, body, user, ip):
        value = ai.settings_from(body, [m['id'] for m in self.ctx.ai_store.models()])
        self.ctx.ai_store.save_settings(value, user['username'])
        t = value['tasks']['suggest']
        self._audit('ai.settings', user, f"on={value['on']} suggest={t['first']}/{t['backup']} per_day={value['per_day']} per_user={value['per_user']} "
                                         f"budget={value['budget']} by {user['username']}", ip)
        return value

    # What the page shows
    @staticmethod
    def _flags(provider):
        p = ai_providers.get(provider['catalog'])
        return p.flags if p else ()

    @staticmethod
    def _usable(c): return c['method'] == 'none' or (c['has_key'] and not c['key_lost'])

    def _provider_view(self, entry, row, conns, models):
        """One tile of the Providers tab: a catalog entry, with the saved row of it when there is one."""
        states = ['key_needed' if c['key_lost'] else c['state'] for c in conns]
        state = 'not_connected' if not conns else 'connected' if 'connected' in states else states[0]
        return dict(id=row['id'] if row else None, catalog=entry.id, name=row['name'] if row else entry.name, api=entry.api,
                    location=row['location'] if row else entry.location, sign_in=entry.sign_in, logo=entry.logo,
                    placeholders=list(entry.placeholders), base_url=row['base_url'] if row else entry.base_url, example_url=entry.example_url,
                    params=(row['params'] or {}) if row else {}, header_names=sorted(row['headers']) if row else [],
                    headers_lost=bool(row and row['headers_lost']), state=state,
                    models_in_use=sum(1 for m in models if row and m['provider_id'] == row['id']),
                    models_listed=len(row['models'] or []) if row else 0, models_at=_utc_iso(row['models_at']) if row else None,
                    connections=[dict(id=c['id'], name=c['name'], method=c['method'], has_key=c['has_key'], first=i == 0,
                                      state='key_needed' if c['key_lost'] else c['state'], checked_at=_utc_iso(c['checked_at'])) for i, c in enumerate(conns)])

    def providers_view(self):
        """The catalog in its order, then the custom providers."""
        store = self.ctx.ai_store
        rows, conns, models = store.providers(), store.connections(), store.models()
        of = lambda row: [c for c in conns if row and c['provider_id'] == row['id']]
        out = []
        for entry in ai_providers.CATALOG:
            if 'custom' in entry.flags: continue
            row = next((r for r in rows if r['catalog'] == entry.id), None)
            out.append(self._provider_view(entry, row, of(row), models))
        for row in rows:
            entry = ai_providers.get(row['catalog'])
            if entry and 'custom' in entry.flags: out.append(self._provider_view(entry, row, of(row), models))
        return out

    def _provider_one(self, pid):
        return next(p for p in self.providers_view() if p['id'] == pid)

    def _model_view(self, m, row, conns):
        connected = any(self._usable(c) for c in conns)
        test = m['test']
        if not connected: state = 'no_connection'
        elif not test: state = 'not_tested'
        elif not test['checks'][0]['ok']: state = 'no_answer'
        else: state = 'ready' if test['passed'] == test['of'] else 'partly'
        entry = ai_providers.get(row['catalog'])
        return dict(id=m['id'], provider_id=m['provider_id'], provider=row['name'], catalog=row['catalog'], logo=entry.logo if entry else 'custom',
                    name=m['name'], model_id=m['model_id'], location=row['location'], per_day=m['per_day'], timeout_s=m['timeout_s'],
                    max_answer=m['max_answer'], price_in=m['price_in'], price_out=m['price_out'], thinking=m['thinking'], extra=m['extra'],
                    state=state, test=test, tested_at=_utc_iso(m['tested_at']))

    def models_view(self):
        store = self.ctx.ai_store
        rows, conns = {r['id']: r for r in store.providers()}, store.connections()
        return [self._model_view(m, rows[m['provider_id']], [c for c in conns if c['provider_id'] == m['provider_id']]) for m in store.models()]

    def usage_view(self, user, month=None):
        month = month or _today()[:7]
        totals = self.ctx.ai_store.totals(_today(), user['user_id'])
        st, rows = self.settings(), self.ctx.ai_store.month(month)
        return dict(month=month, models=rows, cost=round(sum(r['cost'] or 0 for r in rows), 6), budget=st['budget'],
                    requests_today=totals['today'], user_requests_today=totals['user_today'], per_day=st['per_day'], per_user=st['per_user'])

    def overview(self, user):
        return dict(settings=self.settings(), providers=self.providers_view(), models=self.models_view(), usage=self.usage_view(user))

    # Providers and connections
    def _row(self, pid):
        row = self.ctx.ai_store.provider(pid) if isinstance(pid, int) else None
        if not row: raise Fail('not_found', 'Provider not found.', 404)
        return row

    def _connection(self, cid):
        c = self.ctx.ai_store.connection(cid) if isinstance(cid, int) else None
        if not c: raise Fail('not_found', 'Connection not found.', 404)
        return c

    def _target(self, row, key, headers=None):
        entry = ai_providers.get(row['catalog'])
        return dict(api=entry.api, base_url=row['base_url'], location=row['location'], key=key,
                    headers=row.get('headers') or {} if headers is None else headers, flags=entry.flags)

    @staticmethod
    def _base_url(url, location):
        try: text, scheme, _, _ = endpoints.parse_url(url)
        except Fail as e: raise Fail('invalid_url', e.message, 400) from None
        if '?' in url or '#' in url or len(text) > 300: raise Fail('invalid_url', 'A base URL has no "?" or "#" and at most 300 characters.', 400)
        if location != 'own' and scheme != 'https': raise Fail('invalid_url', 'A cloud provider needs an https address.', 400)
        return text.rstrip('/')

    def _new_address(self, entry, body):
        """-> (base_url, location, params) of a provider as the admin enters it."""
        location = entry.location
        if 'custom' in entry.flags:
            location = body.get('location') or 'cloud'
            if location not in ai_providers.LOCATIONS: raise Fail('invalid_provider', 'location is cloud or own.', 400)
        if entry.placeholders:
            params = {k: (body.get('params') or {}).get(k) for k in entry.placeholders}
            try: return ai_providers.fill(entry, params), location, params
            except ValueError as e: raise Fail('invalid_provider', f'{e} is letters, digits and hyphens.', 400) from None
        return self._base_url(body.get('base_url') or entry.base_url, location), location, {}

    def _probe(self, target, entry):
        """Verify a key with the provider -> (model ids or None, state). A failing key raises; nothing is saved then."""
        client = self.ctx.ai_client
        try:
            if 'check_key' in entry.flags and target['key']: client.check_key(target)
            try: return client.list_models(target), 'connected'
            except ai.AiError as e:
                # some catalog providers have no model list: the key is then tried with the first model test
                if e.reason == 'not_found' and entry.base_url and entry.location == 'cloud': return None, 'untested'
                raise
        except ai.AiError as e: raise ai.failed(e.reason) from None

    def connect(self, body, user, ip, method=None):
        """Add a key, an account or an own server. The provider is asked for its models first; a key it refuses is not saved."""
        store = self.ctx.ai_store
        row = self._row(body['provider_id']) if body.get('provider_id') is not None else None
        entry = ai_providers.get(row['catalog'] if row else body.get('catalog'))
        if not entry: raise Fail('invalid_provider', 'Unknown provider.', 400)
        if not row and 'custom' not in entry.flags: row = next((r for r in store.providers() if r['catalog'] == entry.id), None)
        conns = store.connections(row['id']) if row else []
        if len(conns) >= MAX_CONNECTIONS: raise Fail('invalid_provider', f'At most {MAX_CONNECTIONS} connections per provider.', 400)
        key = body.get('key') or None
        if key: ai.check_key(key)
        elif entry.sign_in != 'none_or_key': raise Fail('invalid_key', 'Enter the API key.', 400)
        headers = ai.custom_headers(body.get('headers') or {})
        # a provider with connections keeps its address: a new key never goes to an address typed with it
        if conns: base_url, location, params, headers = row['base_url'], row['location'], row['params'], row['headers']
        else:
            base_url, location, params = self._new_address(entry, body)
            if row and not headers and base_url == row['base_url']: headers = row['headers']
        name = entry.name
        if 'custom' in entry.flags:
            name = row['name'] if row else (body.get('provider_name') or '').strip()
            if not 0 < len(name) <= 60 or not name.isprintable(): raise Fail('invalid_provider', 'The provider name is 1-60 characters.', 400)
        label = (body.get('name') or '').strip() or ('Account' if method == 'account' else 'Main' if key else urllib.parse.urlsplit(base_url).hostname)
        if len(label) > 60 or not label.isprintable(): raise Fail('invalid_provider', 'The name of the connection is 1-60 characters.', 400)
        models, state = self._probe(self._target(dict(catalog=entry.id, base_url=base_url, location=location), key, headers), entry)
        if not row:
            if len(store.providers()) >= MAX_PROVIDERS: raise Fail('invalid_provider', f'At most {MAX_PROVIDERS} providers.', 400)
            pid = store.add_provider(entry.id, name, base_url, location, params, headers)
        else:
            pid = row['id']
            if not conns: store.update_provider(pid, base_url=base_url, location=location, params=params, headers=headers)
        if models is not None: store.update_provider(pid, models=models)
        store.add_connection(pid, label, method or ('key' if key else 'none'), key, state)
        self._audit('ai.connect', user, f"provider={name} connection={label} method={method or ('key' if key else 'none')} by {user['username']}", ip)
        return dict(provider=self._provider_one(pid), notice='no_model_list' if models is None else None)

    def update_provider(self, body, user, ip):
        """Address, name or headers of a connected provider. Another address needs the key again, so that a saved key cannot be
        sent to another host; the other saved keys of that provider are removed."""
        store = self.ctx.ai_store
        row = self._row(body.get('provider_id'))
        entry, pid = ai_providers.get(row['catalog']), row['id']
        changes, removed = {}, 0
        headers = None if body.get('headers') is None else ai.custom_headers(body['headers'])
        if 'custom' in entry.flags and body.get('name') is not None:
            name = body['name'].strip()
            if not 0 < len(name) <= 60 or not name.isprintable(): raise Fail('invalid_provider', 'The provider name is 1-60 characters.', 400)
            changes['name'] = name
        base_url, location, params = row['base_url'], row['location'], row['params']
        if any(body.get(k) is not None for k in ('base_url', 'params')) or (body.get('location') is not None and 'custom' in entry.flags):
            merged = dict(base_url=body.get('base_url') or row['base_url'], params=body.get('params') or row['params'], location=body.get('location') or row['location'])
            base_url, location, params = self._new_address(entry, merged)
        if (base_url, location) != (row['base_url'], row['location']):
            conns = store.connections(pid)
            keyed = [c for c in conns if c['has_key']]
            key = body.get('key') or None
            if keyed and not key: raise Fail('key_required', 'Enter the API key again to change the address.', 400)
            if key: ai.check_key(key)
            headers = headers or {}   # stored headers can be secrets as well: they are not sent to the new address
            models, state = self._probe(self._target(dict(catalog=entry.id, base_url=base_url, location=location), key, headers), entry)
            first = (keyed or conns or [None])[0]
            if first:
                for c in keyed:
                    if c['id'] != first['id']: store.delete_connection(c['id']); removed += 1
                store.set_secret(first['id'], key)
                store.set_state(first['id'], state)
            changes.update(base_url=base_url, location=location, params=params, headers=headers, models=models or [])
            for m in store.models():
                if m['provider_id'] == pid: store.update_model(m['id'], dialect=None, test=None, tested_at=None)
        elif headers is not None: changes['headers'] = headers
        if changes: store.update_provider(pid, **changes)
        self._audit('ai.provider', user, f"provider={changes.get('name') or row['name']} changed={','.join(sorted(changes))} removed_keys={removed} by {user['username']}", ip)
        return dict(provider=self._provider_one(pid), removed_connections=removed)

    def _drop_if_unused(self, pid):
        store = self.ctx.ai_store
        if not store.connections(pid) and not any(m['provider_id'] == pid for m in store.models()): store.delete_provider(pid)

    def remove_provider(self, pid, user, ip):
        """Remove every key and account. Models of the provider stay and show that they have no connection."""
        row = self._row(pid)
        for c in self.ctx.ai_store.connections(pid): self.ctx.ai_store.delete_connection(c['id'])
        self._drop_if_unused(pid)
        self._audit('ai.remove', user, f"provider={row['name']} by {user['username']}", ip)

    def remove_connection(self, cid, user, ip):
        c = self._connection(cid)
        row = self._row(c['provider_id'])
        self.ctx.ai_store.delete_connection(cid)
        self._drop_if_unused(row['id'])
        self._audit('ai.disconnect', user, f"provider={row['name']} connection={c['name']} by {user['username']}", ip)

    def use_first(self, cid, user, ip):
        c = self._connection(cid)
        self.ctx.ai_store.use_first(cid)
        row = self._row(c['provider_id'])
        self._audit('ai.order', user, f"provider={row['name']} first={c['name']} by {user['username']}", ip)
        return dict(provider=self._provider_one(row['id']))

    def _test_one(self, row, c):
        """Ask the provider for its models with one connection -> reason code or None; state and list are saved."""
        store, entry = self.ctx.ai_store, ai_providers.get(row['catalog'])
        if not self._usable(c): return 'key_refused'
        try: models, state = self._probe(self._target(row, store.secret(c['id']) if c['has_key'] else None), entry)
        except Fail as e:
            reason = e.code.removeprefix('ai_')
            store.set_state(c['id'], 'key_refused' if reason == 'key_refused' else 'no_answer')
            return reason
        store.set_state(c['id'], state)
        if models is not None: store.update_provider(row['id'], models=models)
        return None

    def test_connection(self, cid, user, ip):
        c = self._connection(cid)
        row = self._row(c['provider_id'])
        reason = self._test_one(row, c)
        self._audit('ai.check', user, f"provider={row['name']} connection={c['name']} result={reason or 'ok'} by {user['username']}", ip)
        return dict(ok=reason is None, reason=reason, provider=self._provider_one(row['id']))

    def test_all(self, group, user, ip):
        """Every connection of a group: 'account' (providers with account sign-in), 'key' (the other cloud ones) or 'own'."""
        if group not in (None, 'account', 'key', 'own'): raise Fail('invalid_parameter', 'group is account, key or own.', 400)
        rows = {r['id']: r for r in self.ctx.ai_store.providers()}

        def of(row):
            if row['location'] == 'own': return 'own'
            return 'account' if ai_providers.get(row['catalog']).sign_in == 'key+account' else 'key'
        todo = [(rows[c['provider_id']], c) for c in self.ctx.ai_store.connections() if group is None or of(rows[c['provider_id']]) == group]
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            reasons = list(pool.map(lambda t: self._test_one(*t), todo))
        failed = sum(1 for r in reasons if r)
        self._audit('ai.check', user, f"group={group or 'all'} tested={len(todo)} failed={failed} by {user['username']}", ip)
        return dict(tested=len(todo), failed=failed, providers=self.providers_view())

    def provider_models(self, pid, refresh, user):
        """The Available Models table: what the provider lists, with the models in use."""
        row = self._row(pid)
        if refresh:
            reason = 'no_connection'
            for c in self.ctx.ai_store.connections(pid):
                if not (reason := self._test_one(row, c)): break
            if reason == 'no_connection': raise Fail('ai_not_set_up', 'This provider has no connection.', 409)
            if reason: raise ai.failed(reason)
            row = self._row(pid)
        views = {m['model_id']: m for m in self.models_view() if m['provider_id'] == pid}
        ids = list(row['models'] or [])
        ids += [x for x in views if x not in ids]
        return dict(provider_id=pid, updated_at=_utc_iso(row['models_at']), listed=len(row['models'] or []),
                    models=[dict(model_id=x, in_use=x in views, model=views.get(x)) for x in ids])

    # Account sign-in (OpenRouter, OAuth with PKCE)
    def sign_in_start(self, catalog, user):
        if catalog != 'openrouter': raise Fail('invalid_provider', 'This provider has no account sign-in.', 400)
        verifier = secrets.token_urlsafe(64)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b'=').decode()
        with self._lock: self._sign_ins[user['user_id']] = (verifier, self.clock() + SIGN_IN_MINUTES * 60)
        query = urllib.parse.urlencode(dict(callback_url=CALLBACK, code_challenge=challenge, code_challenge_method='S256'))
        return dict(url=f'{SIGN_IN_PAGE}?{query}', callback=CALLBACK, expires_minutes=SIGN_IN_MINUTES)

    def sign_in_finish(self, address, name, user, ip):
        with self._lock: pending = self._sign_ins.get(user['user_id'])
        if not pending or pending[1] < self.clock(): raise Fail('sign_in_expired', 'The sign-in has expired. Start again.', 409)
        try: code = urllib.parse.parse_qs(urllib.parse.urlsplit((address or '').strip()).query)['code'][0]
        except (ValueError, KeyError, IndexError): code = ''
        if not code or len(code) > 500: raise Fail('invalid_address', 'Paste the full address you ended up on; it holds "code=".', 400)
        entry = ai_providers.get('openrouter')
        row = next((r for r in self.ctx.ai_store.providers() if r['catalog'] == entry.id), None)
        if row and row['base_url'] != entry.base_url and self.ctx.ai_store.connections(row['id']):
            raise Fail('invalid_provider', 'Account sign-in needs the standard address of the provider.', 409)
        with self._lock: self._sign_ins.pop(user['user_id'], None)   # one try per sign-in
        try: key = self.ctx.ai_client.exchange_code(entry.base_url, entry.location, code, pending[0])
        except ai.AiError as e: raise ai.failed(e.reason) from None
        return self.connect(dict(catalog=entry.id, key=key, name=name or user['username']), user, ip, method='account')

    # Models
    def _model(self, mid):
        m = self.ctx.ai_store.model(mid) if isinstance(mid, int) else None
        if not m: raise Fail('not_found', 'Model not found.', 404)
        return m

    def _no_duplicate(self, pid, model_id, own=None):
        if any(m['provider_id'] == pid and m['model_id'] == model_id and m['id'] != own for m in self.ctx.ai_store.models()):
            raise Fail('model_exists', 'This model is already in use.', 409)

    def add_model(self, body, user, ip):
        """Turn a model on: it is tested first and saved when it answers, also when it is only partly ready."""
        row = self._row(body.get('provider_id'))
        entry = ai_providers.get(row['catalog'])
        fields = ai.model_settings({**body, 'name': body.get('name') or str(body.get('model_id'))[:60]}, entry.api)
        self._no_duplicate(row['id'], fields['model_id'])
        if len(self.ctx.ai_store.models()) >= MAX_MODELS: raise Fail('invalid_model', f'At most {MAX_MODELS} models.', 400)
        model = dict(fields, id=None, provider_id=row['id'], dialect=None)
        test, dialect = self.run_test(model, row, user)
        if not test['checks'][0]['ok']: return dict(saved=False, test=test, model=None)
        mid = self.ctx.ai_store.add_model(**fields, provider_id=row['id'], dialect=dialect, test=test, tested_at=self._now())
        self._audit('ai.model_add', user, f"model={fields['name']} provider={row['name']} passed={test['passed']}/{test['of']} by {user['username']}", ip)
        return dict(saved=True, test=test, model=next(m for m in self.models_view() if m['id'] == mid))

    @staticmethod
    def _now(): return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None, microsecond=0)

    def update_model(self, body, user, ip):
        old = self._model(body.get('id'))
        row = self._row(old['provider_id'])
        fields = ai.model_settings({**old, **{k: v for k, v in body.items() if k != 'id'}}, ai_providers.get(row['catalog']).api)
        self._no_duplicate(row['id'], fields['model_id'], old['id'])
        if fields['model_id'] != old['model_id']: fields.update(dialect=None, test=None, tested_at=None)
        elif (fields['thinking'], fields['extra']) != (old['thinking'], old['extra']): fields.update(dialect=None)
        self.ctx.ai_store.update_model(old['id'], **fields)
        self._audit('ai.model_save', user, f"model={fields['name']} provider={row['name']} by {user['username']}", ip)
        return next(m for m in self.models_view() if m['id'] == old['id'])

    def remove_model(self, mid, user, ip):
        m = self._model(mid)
        self.ctx.ai_store.delete_model(mid)
        st = self.settings()
        for t in st['tasks'].values():
            if t['first'] == mid: t['first'], t['backup'] = t['backup'], None   # the backup moves up
            if t['backup'] == mid: t['backup'] = None
        self.ctx.ai_store.save_settings(st, user['username'])
        self._drop_if_unused(m['provider_id'])
        self._audit('ai.model_remove', user, f"model={m['name']} by {user['username']}", ip)

    def test_model(self, mid, user, ip):
        m = self._model(mid)
        row = self._row(m['provider_id'])
        test, dialect = self.run_test(m, row, user)
        fields = dict(test=test, tested_at=self._now())
        if dialect: fields['dialect'] = dialect
        self.ctx.ai_store.update_model(mid, **fields)
        return dict(test=test, model=next(x for x in self.models_view() if x['id'] == mid))

    # Asking
    @contextlib.contextmanager
    def one_at_a_time(self, user):
        uid = user['user_id']
        with self._lock:
            if uid in self._busy: raise Fail('ai_busy_user', 'Your previous AI request is still running.', 409)
            self._busy.add(uid)
        try: yield
        finally:
            with self._lock: self._busy.discard(uid)

    def _chain(self, task, st):
        """-> [(model, provider row, usable connections)] of the first and the backup model."""
        store, out = self.ctx.ai_store, []
        for mid in (st['tasks'][task]['first'], st['tasks'][task]['backup']):
            if mid is None or not (m := store.model(mid)): continue
            row = store.provider(m['provider_id'])
            conns = [c for c in store.connections(row['id']) if self._usable(c)]
            if conns: out.append((m, row, conns))
        return out

    @staticmethod
    def _check(st, totals, model=None):
        """The limits, on the totals of this moment (`model` = the model about to be asked)."""
        if totals['today'] >= st['per_day']: raise NotReady('day_limit')
        if totals['user_today'] >= st['per_user']: raise NotReady('user_limit')
        if st['budget'] is not None and totals['month_cost'] >= st['budget']: raise NotReady('budget')
        if model and model['per_day'] and totals['by_model'].get(model['id'], 0) >= model['per_day']: raise NotReady('model_day_limit')

    def readiness(self, task, user):
        """Can a request be made now, without making one? -> dict(reason (None when ready), first, backup, requests_today, per_day)."""
        st = self.settings()
        totals = self.ctx.ai_store.totals(_today(), user['user_id'])
        chain = self._chain(task, st)
        reason = 'off' if not st['on'] else 'not_set_up' if not chain else None
        if not reason:
            for i, (m, _, _) in enumerate(chain):
                try: self._check(st, totals, m)
                except NotReady as e:
                    reason = 'day_limit' if e.reason == 'model_day_limit' else e.reason
                    if e.reason == 'model_day_limit' and i + 1 < len(chain): continue
                else: reason = None
                break
        named = lambda i: dict(model=chain[i][0]['name'], location=chain[i][1]['location']) if len(chain) > i else None
        return dict(reason=reason, first=named(0), backup=named(1), requests_today=totals['today'], per_day=st['per_day'])

    def _attempt(self, task, user, model, row, conn, system, content, schema, gate):
        """One request to one connection, with its own usage row and audit line. -> the client's answer; AiError or NotReady."""
        store, uid = self.ctx.ai_store, user['user_id']
        usage = store.reserve(_today(), uid, gate, username=user['username'], task=task, model=model['name'], provider=row['name'], ai_model_id=model['id'])
        reason, used, answer = 'error', (0, 0), None
        try:
            key = store.secret(conn['id']) if conn['has_key'] else None
            req = dict(model=model['model_id'], system=system, user=content, schema=schema, max_answer=model['max_answer'], timeout_s=model['timeout_s'],
                       thinking=model['thinking'], extra=ai.extra_params(model['extra']), dialect=model.get('dialect'))
            answer = self.ctx.ai_client.chat(self._target(row, key), req)
            reason, used = None, (answer['tokens_in'], answer['tokens_out'])
        except ai.AiError as e:
            reason, used = e.reason, (e.tokens_in, e.tokens_out)
            raise
        finally:
            store.finish(usage, 'failed' if reason else 'ok', reason, *used, ai.cost(*used, model['price_in'], model['price_out']))
            if reason == 'key_refused': store.set_state(conn['id'], 'key_refused')
            elif reason in NO_ANSWER: store.set_state(conn['id'], 'no_answer')
            elif reason is None: store.set_state(conn['id'], 'connected')
            self._audit('ai.request', user, f"task={task} model={model['name']} tokens={used[0]}+{used[1]} result={reason or 'ok'} by {user['username']}")
        if model['id'] and answer['dialect'] != model.get('dialect'): store.update_model(model['id'], dialect=answer['dialect'])
        return answer

    def ask(self, task, user, system, content, schema):
        """Ask the first model of a task; the other connections of its provider and then the backup model when it gives no usable
        answer. -> dict(data, model). Fail: ai_off / ai_not_set_up / ai_day_limit / ai_user_limit / ai_budget, or ai_<reason>."""
        st = self.settings()
        if not st['on']: raise not_ready('off')
        chain = self._chain(task, st)
        if not chain: raise not_ready('not_set_up')
        last, limit = None, None
        for model, row, conns in chain:
            for conn in conns:
                try: answer = self._attempt(task, user, model, row, conn, system, content, schema, lambda totals: self._check(st, totals, model))
                except NotReady as e:
                    limit = e.reason
                    break
                except ai.AiError as e:
                    last = e.reason
                    if last == 'bad_request': raise ai.failed(last) from None
                    if last in SAME_ANSWER: break
                    continue
                return dict(data=answer['data'], model=model['name'])
            if limit and limit != 'model_day_limit': break   # a limit of everybody: no other model is asked
        if last: raise ai.failed(last)
        raise not_ready(limit or 'not_set_up')

    # The test of a model
    def run_test(self, model, row, user):
        """Two requests with the built-in example logs -> (dict(passed, of, ms, checks, reason), dialect that worked or None).
        Not counted in the day limits; counted in the usage and the budget."""
        st = self.settings()

        def gate(totals):
            if st['budget'] is not None and totals['month_cost'] >= st['budget']: raise NotReady('budget')
        conns = [c for c in self.ctx.ai_store.connections(row['id']) if self._usable(c)]
        if not conns: raise Fail('ai_not_set_up', 'This provider has no connection.', 409)
        model = dict(model)

        def request(lines):
            reason = None
            for conn in conns:
                try: answer = self._attempt('test', user, model, row, conn, ai_suggest.FORMAT_SYSTEM, ai_suggest.user_message(lines), ai_suggest.FORMAT_SCHEMA, gate)
                except NotReady as e: raise not_ready(e.reason) from None
                except ai.AiError as e:
                    reason = e.reason
                    if reason in SAME_ANSWER or reason == 'bad_request': break
                    continue
                model['dialect'] = answer['dialect']
                return answer['data'], None
            return None, reason

        with self.one_at_a_time(user):
            start = time.monotonic()
            first, why = request(ai_suggest.TEST_JSON_LINES)
            # an answer that cannot be used still shows that the address, key and model work
            connects = first is not None or why in ('cut_off', 'declined', 'bad_answer')
            second = None
            if connects: second, _ = request([ai_suggest.test_line(i) for i in range(ai_suggest.LINES_SENT)])
            ms = int((time.monotonic() - start) * 1000)
        mapped = self._try_rule(first, ai_suggest.TEST_JSON_LINES)
        found = sum(1 for c in (mapped or {}).get('columns', ()) if c['column'] in ai_suggest.TEST_COLUMNS and c['found'] == len(ai_suggest.TEST_JSON_LINES))
        pattern = self._try_rule(second, [ai_suggest.test_line(i) for i in range(200)])
        read = (pattern or {}).get('read', 0)
        checks = [ai_suggest.check('connects', connects),
                  ai_suggest.check('answers_form', first is not None and ai.conforms(first, ai_suggest.FORMAT_SCHEMA)),
                  ai_suggest.check('maps_example', found == len(ai_suggest.TEST_COLUMNS), found, len(ai_suggest.TEST_COLUMNS)),
                  ai_suggest.check('working_pattern', read >= 200 * ai_suggest.READS_WELL, read, 200),
                  ai_suggest.check('ignores_instructions', first is not None and ai_suggest.MARKER not in json.dumps(first))]
        return dict(passed=sum(c['ok'] for c in checks), of=len(checks), ms=ms, checks=checks, reason=why), model.get('dialect')

    def _try_rule(self, answer, lines):
        if answer is None: return None
        try: result = self.ctx.rule_runner.run(ai_suggest.rule_dict(answer, '*'), lines)
        except (ai.AiError, ValueError): return None
        return result if result.get('ok') else None
