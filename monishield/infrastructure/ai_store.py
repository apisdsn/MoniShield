"""AI providers, connections, models, settings and usage in the account database (models in auth.py, so backups hold them), and
the encryption of the secrets. The rules are in domain/ai*.py and application/ai_service.py; here only queries and the cipher.

Keys and custom headers are stored with AES-256-GCM. The key of the cipher comes from S4_JWT_SECRET (HKDF-SHA256 with its own
info string), the row and field are the associated data and the nonce is random, so a stored value cannot be moved to another
row. After S4_JWT_SECRET changed, a stored key cannot be read: it is reported as such (`key_needed`) and must be entered again."""
import base64, datetime, json, os, threading

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from sqlalchemy import delete, func, select, update

from monishield.infrastructure.auth import AiConnection, AiModel, AiProvider, AiUsage, AppSetting, now

INFO = b'monishield ai secrets v1'
SETTINGS, LOCK = 'ai_settings', 'ai_lock'
MODEL_FIELDS = ('provider_id', 'name', 'model_id', 'per_day', 'timeout_s', 'max_answer', 'price_in', 'price_out', 'thinking', 'extra', 'dialect',
                'test', 'tested_at')


class Cipher:
    def __init__(self, secret):
        self.aead = AESGCM(HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=INFO).derive(secret.encode()))

    def seal(self, text, where):
        nonce = os.urandom(12)
        return 'v1:' + base64.b64encode(nonce + self.aead.encrypt(nonce, text.encode(), where.encode())).decode()

    def open(self, sealed, where):
        """-> the text, or None when it cannot be decrypted (another secret, or a damaged value)."""
        try:
            version, data = sealed.split(':', 1)
            raw = base64.b64decode(data, validate=True)
            if version != 'v1': return None
            return self.aead.decrypt(raw[:12], raw[12:], where.encode()).decode()
        except (ValueError, InvalidTag, AttributeError): return None


def _row(obj, fields): return {f: getattr(obj, f) for f in fields}


class AiStore:
    def __init__(self, ctx):
        self.ctx, self._cipher, self._lock = ctx, None, threading.Lock()

    def _tx(self): return self.ctx.auth._tx()   # the account database is opened at server start

    @property
    def cipher(self):
        if not self._cipher: self._cipher = Cipher(self.ctx.cfg.jwt_secret)
        return self._cipher

    # Providers
    def _provider(self, p):
        d = _row(p, ('id', 'catalog', 'name', 'base_url', 'location', 'params', 'models', 'models_at'))
        text = self.cipher.open(p.headers_enc, f'ai_provider:{p.id}:headers') if p.headers_enc else None
        d['headers'] = json.loads(text) if text else {}
        d['headers_lost'] = bool(p.headers_enc) and text is None
        return d

    def providers(self):
        with self._tx() as s: return [self._provider(p) for p in s.scalars(select(AiProvider).order_by(AiProvider.id))]

    def provider(self, pid):
        with self._tx() as s:
            p = s.get(AiProvider, pid)
            return self._provider(p) if p else None

    def add_provider(self, catalog, name, base_url, location, params, headers):
        with self._tx() as s:
            p = AiProvider(catalog=catalog, name=name, base_url=base_url, location=location, params=params, created_at=now(), updated_at=now())
            s.add(p); s.flush()
            if headers: p.headers_enc = self.cipher.seal(json.dumps(headers), f'ai_provider:{p.id}:headers')
            return p.id

    def update_provider(self, pid, **fields):
        """`headers` (a dict, {} = none) is encrypted; `models` stamps models_at."""
        with self._tx() as s:
            p = s.get(AiProvider, pid)
            if not p: return
            if 'headers' in fields:
                headers = fields.pop('headers')
                p.headers_enc = self.cipher.seal(json.dumps(headers), f'ai_provider:{p.id}:headers') if headers else None
            if 'models' in fields: p.models_at = now()
            for k, v in fields.items(): setattr(p, k, v)
            p.updated_at = now()

    def delete_provider(self, pid):
        with self._tx() as s:
            s.execute(delete(AiConnection).where(AiConnection.provider_id == pid))
            s.execute(delete(AiModel).where(AiModel.provider_id == pid))
            s.execute(delete(AiProvider).where(AiProvider.id == pid))

    # Connections
    def _connection(self, c):
        d = _row(c, ('id', 'provider_id', 'name', 'method', 'position', 'state', 'checked_at'))
        d['has_key'] = bool(c.secret_enc)
        d['key_lost'] = bool(c.secret_enc) and self.cipher.open(c.secret_enc, f'ai_connection:{c.id}:secret') is None
        return d

    def connections(self, provider_id=None):
        """In the order they are used. Never the secret."""
        q = select(AiConnection).order_by(AiConnection.provider_id, AiConnection.position, AiConnection.id)
        if provider_id is not None: q = q.where(AiConnection.provider_id == provider_id)
        with self._tx() as s: return [self._connection(c) for c in s.scalars(q)]

    def connection(self, cid):
        with self._tx() as s:
            c = s.get(AiConnection, cid)
            return self._connection(c) if c else None

    def secret(self, cid):
        """The key of one connection, to send a request with; None when there is none or it cannot be read."""
        with self._tx() as s:
            c = s.get(AiConnection, cid)
            return self.cipher.open(c.secret_enc, f'ai_connection:{c.id}:secret') if c and c.secret_enc else None

    def add_connection(self, provider_id, name, method, secret, state):
        with self._tx() as s:
            last = s.scalar(select(func.max(AiConnection.position)).where(AiConnection.provider_id == provider_id))
            c = AiConnection(provider_id=provider_id, name=name, method=method, position=0 if last is None else last + 1, state=state,
                             checked_at=None if state == 'untested' else now())
            s.add(c); s.flush()
            if secret: c.secret_enc = self.cipher.seal(secret, f'ai_connection:{c.id}:secret')
            return c.id

    def set_secret(self, cid, secret):
        with self._tx() as s:
            c = s.get(AiConnection, cid)
            if c: c.secret_enc = self.cipher.seal(secret, f'ai_connection:{c.id}:secret') if secret else None

    def set_state(self, cid, state):
        with self._tx() as s: s.execute(update(AiConnection).where(AiConnection.id == cid).values(state=state, checked_at=now()))

    def use_first(self, cid):
        with self._tx() as s:
            c = s.get(AiConnection, cid)
            if not c: return
            low = s.scalar(select(func.min(AiConnection.position)).where(AiConnection.provider_id == c.provider_id))
            c.position = low - 1

    def delete_connection(self, cid):
        with self._tx() as s: s.execute(delete(AiConnection).where(AiConnection.id == cid))

    # Models
    def _model(self, m): return _row(m, ('id', *MODEL_FIELDS))

    def models(self):
        with self._tx() as s: return [self._model(m) for m in s.scalars(select(AiModel).order_by(AiModel.id))]

    def model(self, mid):
        with self._tx() as s:
            m = s.get(AiModel, mid)
            return self._model(m) if m else None

    def add_model(self, **fields):
        with self._tx() as s:
            m = AiModel(created_at=now(), **fields)
            s.add(m); s.flush()
            return m.id

    def update_model(self, mid, **fields):
        with self._tx() as s:
            m = s.get(AiModel, mid)
            if m:
                for k, v in fields.items(): setattr(m, k, v)

    def delete_model(self, mid):
        with self._tx() as s: s.execute(delete(AiModel).where(AiModel.id == mid))

    # Settings
    def settings(self):
        saved = self.ctx.auth.setting_get(SETTINGS)
        return saved['value'] if saved else None

    def save_settings(self, value, by): self.ctx.auth.setting_set(SETTINGS, value, by)

    # Usage
    @staticmethod
    def _totals(s, day, user_id, month):
        counted = select(func.count()).select_from(AiUsage).where(AiUsage.day == day, AiUsage.task != 'test')
        by_model = select(AiUsage.ai_model_id, func.count()).where(AiUsage.day == day, AiUsage.task != 'test').group_by(AiUsage.ai_model_id)
        return dict(today=s.scalar(counted), user_today=s.scalar(counted.where(AiUsage.user_id == user_id)),
                    by_model={k: n for k, n in s.execute(by_model).all()},
                    month_cost=float(s.scalar(select(func.sum(AiUsage.cost)).where(AiUsage.day.startswith(month))) or 0))

    def totals(self, day, user_id):
        with self._tx() as s: return self._totals(s, day, user_id, day[:7])

    def reserve(self, day, user_id, check, **row):
        """Check the limits and take a place, in ONE transaction that no other request can pass through: `check(totals)` raises to
        refuse, else a 'started' row is inserted -> its id. The lock is a write to one settings row (a row lock in PostgreSQL,
        the database's write lock in SQLite); the thread lock keeps this one process from waiting inside the database."""
        with self._lock:
            if self.ctx.auth.setting_get(LOCK) is None: self.ctx.auth.setting_set(LOCK, 0)
            with self._tx() as s:
                s.execute(update(AppSetting).where(AppSetting.key == LOCK).values(updated_at=now()))
                stale = now() - datetime.timedelta(minutes=10)
                s.execute(update(AiUsage).where(AiUsage.state == 'started', AiUsage.at < stale).values(state='failed', reason='error'))
                check(self._totals(s, day, user_id, day[:7]))
                u = AiUsage(at=now(), day=day, user_id=user_id, state='started', **row)
                s.add(u); s.flush()
                return u.id

    def finish(self, uid, state, reason, tokens_in, tokens_out, cost):
        with self._tx() as s:
            s.execute(update(AiUsage).where(AiUsage.id == uid).values(state=state, reason=reason, tokens_in=tokens_in, tokens_out=tokens_out, cost=cost))

    def month(self, month):
        """Usage of a month by model -> [dict(model, provider, tokens_in, tokens_out, requests, cost or None)]."""
        q = (select(AiUsage.model, AiUsage.provider, func.sum(AiUsage.tokens_in), func.sum(AiUsage.tokens_out), func.count(), func.sum(AiUsage.cost))
             .where(AiUsage.day.startswith(month)).group_by(AiUsage.model, AiUsage.provider).order_by(AiUsage.model, AiUsage.provider))
        with self._tx() as s:
            return [dict(model=m, provider=p, tokens_in=int(i or 0), tokens_out=int(o or 0), requests=n, cost=None if c is None else float(c))
                    for m, p, i, o, n, c in s.execute(q).all()]
