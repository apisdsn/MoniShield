"""Accounts, sessions, roles, and audit (TRD §2.6, §8.2–§8.3).

Owner decision 2026-10-06: account database = **PostgreSQL** via an **ORM** (SQLAlchemy), session token = **JWT**.
DuckDB stays for log analytics only and must be rebuildable without losing accounts (TRD K11).

- ORM: models below; database URL from `S4_AUTH_DATABASE_URL`. Empty = a SQLite file via the same ORM
  (only for tests and local runs without a database server).
- JWT (HS256, `S4_JWT_SECRET`) carries `sub` (user id) and `sid` (session id). Signature and expiry are
  checked first, **then the session row is checked in the database**: so logout, password reset, deactivation,
  and role changes take effect immediately, which pure JWT without server-side state cannot do.
- Passwords: per-account salted scrypt (standard library). Passwords and tokens are never stored or logged.

Two roles: 'admin' and 'user'. Per-module restrictions are deferred (TRD §8.3).
"""
import contextlib, datetime, hmac, json, re, secrets, threading, time

import jwt
from sqlalchemy import JSON, BigInteger, Boolean, DateTime, Float, ForeignKey, Integer, LargeBinary, String, Text, create_engine, delete, func, inspect, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from monishield.domain import accounts, collectors, endpoints
from monishield.domain.accounts import PASSWORD_MAX, ROLES, AuthError, check_email, check_password, check_username, hash_password

MAX_FAILED, LOCK_MINUTES = 5, 15
RESET_GAP_S = 60   # forgot password: at most one temporary password per account per minute
JOB_STATUS = {'berjalan': 'running', 'selesai': 'done', 'gagal': 'failed', 'coba': 'dry_run'}   # old -> current
IP_MAX_FAILED, IP_WINDOW_S = 20, 15 * 60   # per-IP limiter, in memory
JWT_ALG, JWT_ISS, JWT_SECRET_MIN = 'HS256', 'monishield', 32


# Model ORM
class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = 'app_user'   # 'user' is a keyword in PostgreSQL
    user_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(80), nullable=False)
    role: Mapped[str] = mapped_column(String(8), nullable=False)
    password_hash: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    password_salt: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    hash_params: Mapped[str] = mapped_column(String(16), nullable=False)
    must_change_password: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    failed_logins: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    locked_until: Mapped[datetime.datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, nullable=False)
    created_by: Mapped[str | None] = mapped_column(String(32))
    last_login_at: Mapped[datetime.datetime | None] = mapped_column(DateTime)
    email: Mapped[str | None] = mapped_column(String(254))   # lower case; unique index ux_app_user_email (created in Auth.__init__)


class PasswordReset(Base):
    """Pending temporary password from "forgot password" (owner request 2026-10-08). The old password keeps working until the
    temporary one is used (so nobody can lock a user out by asking for resets); it expires, and is used at most once."""
    __tablename__ = 'password_reset'
    user_id: Mapped[int] = mapped_column(ForeignKey('app_user.user_id', ondelete='CASCADE'), primary_key=True)
    password_hash: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    password_salt: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    hash_params: Mapped[str] = mapped_column(String(16), nullable=False)
    requested_at: Mapped[datetime.datetime] = mapped_column(DateTime, nullable=False)
    expires_at: Mapped[datetime.datetime] = mapped_column(DateTime, nullable=False)
    ip: Mapped[str | None] = mapped_column(String(64))


class EmailChange(Base):
    """Pending own email change (owner request 2026-10-08): codes sent to the old address (when there is one) and to the
    new one, stored as keyed hashes; expires after CODE_MINUTES, at most CODE_ATTEMPTS wrong tries."""
    __tablename__ = 'email_change'
    user_id: Mapped[int] = mapped_column(ForeignKey('app_user.user_id', ondelete='CASCADE'), primary_key=True)
    new_email: Mapped[str] = mapped_column(String(254), nullable=False)
    old_hash: Mapped[bytes | None] = mapped_column(LargeBinary)
    new_hash: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    salt: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    requested_at: Mapped[datetime.datetime] = mapped_column(DateTime, nullable=False)
    expires_at: Mapped[datetime.datetime] = mapped_column(DateTime, nullable=False)
    requested_by: Mapped[str | None] = mapped_column(String(64))   # admin who entered the address (2026-10-12); None = the user


class Session(Base):
    __tablename__ = 'app_session'
    sid: Mapped[str] = mapped_column(String(32), primary_key=True)   # the `sid` claim in the JWT
    user_id: Mapped[int] = mapped_column(ForeignKey('app_user.user_id', ondelete='CASCADE'), nullable=False, index=True)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, nullable=False)
    last_seen_at: Mapped[datetime.datetime] = mapped_column(DateTime, nullable=False)
    expires_at: Mapped[datetime.datetime] = mapped_column(DateTime, nullable=False)
    ip: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(200))


class AuditLog(Base):
    __tablename__ = 'audit_log'
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    at: Mapped[datetime.datetime] = mapped_column(DateTime, nullable=False, index=True)
    user_id: Mapped[int | None] = mapped_column(Integer)
    username: Mapped[str | None] = mapped_column(String(40))
    action: Mapped[str] = mapped_column(String(40), nullable=False)
    detail: Mapped[str | None] = mapped_column(Text)
    ip: Mapped[str | None] = mapped_column(String(64))


class ImportJob(Base):
    __tablename__ = 'import_job'   # filled by Stage 19 (S3 import)
    job_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    requested_by: Mapped[str | None] = mapped_column(String(40))
    bucket: Mapped[str | None] = mapped_column(String(80))
    prefix: Mapped[str | None] = mapped_column(String(300))
    folder: Mapped[str | None] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    bytes: Mapped[int | None] = mapped_column(BigInteger)
    files: Mapped[int | None] = mapped_column(Integer)
    skipped: Mapped[int | None] = mapped_column(Integer)
    message: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime.datetime] = mapped_column(DateTime, nullable=False)
    finished_at: Mapped[datetime.datetime | None] = mapped_column(DateTime)


class AppSetting(Base):
    """Settings an admin changes from the UI (e.g. automatic S3 sync). JSON values; not secrets."""
    __tablename__ = 'app_setting'
    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    value: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime, nullable=False)
    updated_by: Mapped[str | None] = mapped_column(String(40))


class AlertLog(Base):
    """Notifications sent / failed (monishield/alerts.py). `key` prevents duplicate sends for the same event."""
    __tablename__ = 'alert_log'
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    at: Mapped[datetime.datetime] = mapped_column(DateTime, nullable=False, index=True)
    key: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    event: Mapped[str] = mapped_column(String(40), nullable=False)
    channel: Mapped[str] = mapped_column(String(20), nullable=False)
    ok: Mapped[bool] = mapped_column(Boolean, nullable=False)
    summary: Mapped[str | None] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(Text)


class Collector(Base):
    """A registered collector (docs/12-collector.md). Only SHA-256 hashes of the enrollment token and the keys are stored;
    the texts are shown once, when they are made."""
    __tablename__ = 'collector'
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(63), unique=True, nullable=False)
    platform: Mapped[str] = mapped_column(String(16), nullable=False)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, nullable=False)
    created_by: Mapped[str | None] = mapped_column(String(40))
    enroll_hash: Mapped[str | None] = mapped_column(String(64))
    enroll_expires: Mapped[datetime.datetime | None] = mapped_column(DateTime)
    key_hash: Mapped[str | None] = mapped_column(String(64))
    prev_key_hash: Mapped[str | None] = mapped_column(String(64))   # the replaced key, valid until prev_until
    prev_until: Mapped[datetime.datetime | None] = mapped_column(DateTime)
    enrolled_at: Mapped[datetime.datetime | None] = mapped_column(DateTime)
    last_seen: Mapped[datetime.datetime | None] = mapped_column(DateTime)
    last_ip: Mapped[str | None] = mapped_column(String(64))
    version: Mapped[str | None] = mapped_column(String(80))
    revoked_at: Mapped[datetime.datetime | None] = mapped_column(DateTime)
    revoked_by: Mapped[str | None] = mapped_column(String(40))
    options: Mapped[str | None] = mapped_column(Text)   # JSON: the log inputs the admin chose (domain/collector_config.py); NULL = defaults
    group_name: Mapped[str | None] = mapped_column(String(40))   # the section it is listed under on the Collectors and Servers pages; NULL = no group
    checks_hash: Mapped[str | None] = mapped_column(Text)   # the endpoint checks of the configuration it downloaded last (domain/collector_config.py)


class Endpoint(Base):
    """An address that is checked (docs/14-endpoints.md). The results are in the metrics file (infrastructure/checks_store.py);
    the rules are in domain/endpoints.py."""
    __tablename__ = 'endpoint'
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(60), nullable=False)
    name_key: Mapped[str] = mapped_column(String(180), unique=True, nullable=False)   # case-folded: names differ by more than case
    url: Mapped[str] = mapped_column(String(500), unique=True, nullable=False)
    places: Mapped[str] = mapped_column(Text, nullable=False)   # JSON: "monishield" and collector ids
    interval_min: Mapped[int] = mapped_column(Integer, nullable=False)
    alert_after: Mapped[int] = mapped_column(Integer, nullable=False)
    expect_status: Mapped[int] = mapped_column(Integer, nullable=False)
    must_contain: Mapped[str | None] = mapped_column(String(200))
    cert_days: Mapped[str] = mapped_column(String(20), nullable=False)   # "14,3"
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, nullable=False)
    created_by: Mapped[str | None] = mapped_column(String(40))
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime, nullable=False)


class Incident(Base):
    """One recorded alert (stage 70, docs/15-incidents.md; rows are written by infrastructure/incident_store.py). No sentences:
    `kind` + `params`, which never hold a user IP address. People are stored by username; resolved_by NULL = MoniShield."""
    __tablename__ = 'incident'
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    key: Mapped[str] = mapped_column(String(300), nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(24), nullable=False)
    source: Mapped[str] = mapped_column(String(16), nullable=False, default='')
    severity: Mapped[str] = mapped_column(String(8), nullable=False)
    params: Mapped[dict] = mapped_column(JSON, nullable=False)
    state: Mapped[str] = mapped_column(String(12), nullable=False, index=True)
    present: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)   # is the problem there now
    count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    opened_at: Mapped[datetime.datetime] = mapped_column(DateTime, nullable=False)
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime, nullable=False)
    resolved_at: Mapped[datetime.datetime | None] = mapped_column(DateTime)
    resolved_by: Mapped[str | None] = mapped_column(String(40))
    handler: Mapped[str | None] = mapped_column(String(40))
    reopened: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class IncidentEvent(Base):
    """One line of an incident's timeline; who NULL = MoniShield."""
    __tablename__ = 'incident_event'
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_id: Mapped[int] = mapped_column(ForeignKey('incident.id', ondelete='CASCADE'), nullable=False, index=True)
    at: Mapped[datetime.datetime] = mapped_column(DateTime, nullable=False)
    who: Mapped[str | None] = mapped_column(String(40))
    action: Mapped[str] = mapped_column(String(16), nullable=False)
    detail: Mapped[dict] = mapped_column(JSON, nullable=False)


class AiProvider(Base):
    """A provider an admin connected (docs/16-ai.md; rows are written by infrastructure/ai_store.py, rules in domain/ai*.py)."""
    __tablename__ = 'ai_provider'
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    catalog: Mapped[str] = mapped_column(String(24), nullable=False)
    name: Mapped[str] = mapped_column(String(60), nullable=False)
    base_url: Mapped[str] = mapped_column(String(300), nullable=False)
    location: Mapped[str] = mapped_column(String(8), nullable=False)
    params: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)   # the values put into the catalog's base URL
    headers_enc: Mapped[str | None] = mapped_column(Text)   # custom headers, encrypted like a key
    models: Mapped[list | None] = mapped_column(JSON)       # the model ids the provider listed last
    models_at: Mapped[datetime.datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, nullable=False)
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime, nullable=False)


class AiConnection(Base):
    """One key or account of a provider; the lowest `position` is used first. The secret is only stored encrypted."""
    __tablename__ = 'ai_connection'
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    provider_id: Mapped[int] = mapped_column(ForeignKey('ai_provider.id', ondelete='CASCADE'), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(60), nullable=False)
    method: Mapped[str] = mapped_column(String(8), nullable=False)    # key | account | none
    secret_enc: Mapped[str | None] = mapped_column(Text)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    state: Mapped[str] = mapped_column(String(12), nullable=False)    # connected | no_answer | key_refused | untested
    checked_at: Mapped[datetime.datetime | None] = mapped_column(DateTime)


class AiModel(Base):
    """A model in use."""
    __tablename__ = 'ai_model'
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    provider_id: Mapped[int] = mapped_column(ForeignKey('ai_provider.id', ondelete='CASCADE'), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(60), nullable=False)
    model_id: Mapped[str] = mapped_column(String(200), nullable=False)
    per_day: Mapped[int | None] = mapped_column(Integer)
    timeout_s: Mapped[int] = mapped_column(Integer, nullable=False)
    max_answer: Mapped[int] = mapped_column(Integer, nullable=False)
    price_in: Mapped[float | None] = mapped_column(Float)    # USD per 1M tokens
    price_out: Mapped[float | None] = mapped_column(Float)
    thinking: Mapped[str] = mapped_column(String(8), nullable=False, default='auto')
    extra: Mapped[str] = mapped_column(Text, nullable=False, default='')   # "name = value" lines
    dialect: Mapped[dict | None] = mapped_column(JSON)       # the request form that worked
    test: Mapped[dict | None] = mapped_column(JSON)
    tested_at: Mapped[datetime.datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, nullable=False)


class AiUsage(Base):
    """One attempt to ask a model: who, which, tokens, result. Never content."""
    __tablename__ = 'ai_usage'
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    at: Mapped[datetime.datetime] = mapped_column(DateTime, nullable=False, index=True)
    day: Mapped[str] = mapped_column(String(10), nullable=False, index=True)   # in the site's time zone
    user_id: Mapped[int | None] = mapped_column(Integer)
    username: Mapped[str | None] = mapped_column(String(40))
    task: Mapped[str] = mapped_column(String(8), nullable=False)   # suggest | test
    model: Mapped[str] = mapped_column(String(60), nullable=False)
    provider: Mapped[str] = mapped_column(String(60), nullable=False)
    ai_model_id: Mapped[int | None] = mapped_column(Integer)
    tokens_in: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cost: Mapped[float | None] = mapped_column(Float)
    state: Mapped[str] = mapped_column(String(8), nullable=False)    # started | ok | failed
    reason: Mapped[str | None] = mapped_column(String(20))


def now(): return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None, microsecond=0)   # all times UTC
def iso(dt): return dt.isoformat(sep=' ') if dt else None


def redact_url(url):
    """Database URL without the password, for printing."""
    return re.sub(r'(://[^:/@]+):[^@]*@', r'\1:***@', url or '')


class Auth:
    def __init__(self, url, jwt_secret=None, idle_minutes=60, max_hours=12):
        """url = SQLAlchemy URL (postgresql+psycopg://… or sqlite:///…). jwt_secret is required for login/session verification."""
        if jwt_secret is not None and len(jwt_secret) < JWT_SECRET_MIN:
            raise ValueError(f'S4_JWT_SECRET must be at least {JWT_SECRET_MIN} characters')
        self.url, self.secret, self.idle, self.max_hours = url, jwt_secret, idle_minutes, max_hours
        sqlite = url.startswith('sqlite')
        self.engine = create_engine(url, pool_pre_ping=True, **(dict(connect_args={'check_same_thread': False}) if sqlite else dict(pool_size=5, max_overflow=5)))
        self._Session = sessionmaker(self.engine, expire_on_commit=False)
        self._ip_fail, self._lock = {}, threading.Lock()
        self._seen_at = {}   # collector id -> time of its last last_seen write (see collector_seen)
        # dummy salt: verification is still computed for nonexistent users, so response time does not leak whether a user exists
        self._dummy_salt = secrets.token_bytes(16)
        Base.metadata.create_all(self.engine)   # ponytail: no migration tool; add Alembic when the account schema first changes
        self._migrate()
        with self.engine.begin() as c:   # import job status was Indonesian before 2026-10-08
            for a, b in JOB_STATUS.items(): c.execute(update(ImportJob).where(ImportJob.status == a).values(status=b))

    def _migrate(self):
        """Columns added after the first release (create_all does not alter existing tables)."""
        cols = {c['name'] for c in inspect(self.engine).get_columns('app_user')}
        with self.engine.begin() as c:
            if 'email' not in cols: c.execute(text('ALTER TABLE app_user ADD COLUMN email VARCHAR(254)'))
            c.execute(text('CREATE UNIQUE INDEX IF NOT EXISTS ux_app_user_email ON app_user (email)'))
            if 'requested_by' not in {x['name'] for x in inspect(c).get_columns('email_change')}:
                c.execute(text('ALTER TABLE email_change ADD COLUMN requested_by VARCHAR(64)'))
            if 'options' not in {x['name'] for x in inspect(c).get_columns('collector')}:
                c.execute(text('ALTER TABLE collector ADD COLUMN options TEXT'))
            if 'group_name' not in {x['name'] for x in inspect(c).get_columns('collector')}:
                c.execute(text('ALTER TABLE collector ADD COLUMN group_name VARCHAR(40)'))
            if 'checks_hash' not in {x['name'] for x in inspect(c).get_columns('collector')}:
                c.execute(text('ALTER TABLE collector ADD COLUMN checks_hash TEXT'))

    @contextlib.contextmanager
    def _tx(self):
        """One ORM transaction. AuthError = deliberate rejection: failure counters and audit are STILL saved."""
        s = self._Session()
        try:
            yield s
            s.commit()
        except AuthError:
            s.commit(); raise
        except BaseException:
            s.rollback(); raise
        finally:
            s.close()

    def close(self): self.engine.dispose()

    # Audit
    def _audit(self, s, action, user=None, detail=None, ip=None):
        """Trail of actions that change access or data. Never contains passwords or tokens."""
        uid = user.get('user_id') if isinstance(user, dict) else getattr(user, 'user_id', None)
        name = user.get('username') if isinstance(user, dict) else getattr(user, 'username', None)
        s.add(AuditLog(at=now(), user_id=uid, username=name, action=action, detail=detail, ip=ip))

    def audit(self, action, user=None, detail=None, ip=None):
        with self._tx() as s: self._audit(s, action, user, detail, ip)

    def audit_list(self, limit=50, offset=0):
        with self._tx() as s:
            total = s.scalar(select(func.count()).select_from(AuditLog))
            rows = [dict(id=r.id, at=iso(r.at), username=r.username, action=r.action, detail=r.detail, ip=r.ip)
                    for r in s.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(limit).offset(offset))]
        return total, rows

    # import_job (Stage 19)
    @staticmethod
    def _job(j):
        return dict(job_id=j.job_id, requested_by=j.requested_by, bucket=j.bucket, prefix=j.prefix, folder=j.folder, status=j.status,
                    bytes=j.bytes, files=j.files, skipped=j.skipped, message=j.message, started_at=iso(j.started_at), finished_at=iso(j.finished_at))

    def job_create(self, by, bucket, prefix, folder, status='running'):
        with self._tx() as s:
            j = ImportJob(requested_by=(by or '')[:40] or None, bucket=bucket, prefix=prefix, folder=folder, status=status, started_at=now())
            s.add(j); s.flush()
            return j.job_id

    def job_finish(self, job_id, status, bytes=None, files=None, skipped=None, message=None):
        with self._tx() as s:
            j = s.get(ImportJob, job_id)
            if j: j.status, j.bytes, j.files, j.skipped, j.message, j.finished_at = status, bytes, files, skipped, (message or '')[:2000] or None, now()

    def job_get(self, job_id):
        with self._tx() as s:
            j = s.get(ImportJob, job_id)
            return self._job(j) if j else None

    def job_list(self, limit=20):
        with self._tx() as s: return [self._job(j) for j in s.scalars(select(ImportJob).order_by(ImportJob.job_id.desc()).limit(limit))]

    # Settings from the UI
    def setting_get(self, key):
        """-> value (json.loads result) or None if never saved."""
        import json
        with self._tx() as s:
            r = s.get(AppSetting, key)
            return dict(value=json.loads(r.value), updated_at=iso(r.updated_at), updated_by=r.updated_by) if r else None

    def setting_set(self, key, value, by=None):
        import json
        with self._tx() as s:
            r = s.get(AppSetting, key)
            if r is None: r = AppSetting(key=key); s.add(r)
            r.value, r.updated_at, r.updated_by = json.dumps(value, ensure_ascii=False), now(), (by or '')[:40] or None

    def setting_delete(self, key):
        """Delete an old setting (moved to .env; settings.migrate)."""
        with self._tx() as s:
            r = s.get(AppSetting, key)
            if r is not None: s.delete(r)

    # Notification history
    def alert_seen(self, key):
        """Is there already a SUCCESSFUL send for this key (to any channel)?"""
        with self._tx() as s:
            return s.scalar(select(func.count()).select_from(AlertLog).where(AlertLog.key == key, AlertLog.ok.is_(True))) > 0

    def alert_add(self, key, event, channel, ok, summary=None, error=None):
        with self._tx() as s:
            s.add(AlertLog(at=now(), key=key[:120], event=event[:40], channel=channel[:20], ok=bool(ok), summary=(summary or '')[:500] or None,
                           error=(error or '')[:500] or None))

    def alert_list(self, limit=30):
        with self._tx() as s:
            return [dict(at=iso(a.at), event=a.event, channel=a.channel, ok=a.ok, summary=a.summary, error=a.error)
                    for a in s.scalars(select(AlertLog).order_by(AlertLog.id.desc()).limit(limit))]

    # User
    @staticmethod
    def _public(u):
        return dict(user_id=u.user_id, username=u.username, display_name=u.display_name, email=u.email, role=u.role, active=bool(u.active),
                    must_change_password=bool(u.must_change_password), created_at=iso(u.created_at), last_login_at=iso(u.last_login_at),
                    locked=bool(u.locked_until and u.locked_until > now()))

    def _get(self, s, user_id, lock=False):
        q = select(User).where(User.user_id == user_id)
        u = s.scalar(q.with_for_update() if lock else q)
        if not u: raise AuthError('not_found', 'User not found.', 404)
        return u

    def count_users(self):
        with self._tx() as s: return s.scalar(select(func.count()).select_from(User))

    def list_users(self):
        """Users + the address an email change is waiting on (email_pending, email_pending_by = admin or None)."""
        with self._tx() as s:
            wait = {r.user_id: r for r in s.scalars(select(EmailChange).where(EmailChange.expires_at > now()))}
            out = []
            for u in s.scalars(select(User).order_by(User.username)):
                d, r = self._public(u), wait.get(u.user_id)
                d.update(email_pending=r.new_email if r else None, email_pending_by=r.requested_by if r else None)
                out.append(d)
            return out

    def get_user(self, user_id):
        with self._tx() as s: return self._public(self._get(s, user_id))

    def create_user(self, username, display_name, role, password, by=None, ip=None, must_change=True, email=None):
        username = check_username(username.strip().lower() if isinstance(username, str) else username)
        email = check_email(email)
        if role not in ROLES: raise AuthError('invalid_role', "Role must be 'admin' or 'user'.")
        display_name = (display_name or username).strip()[:80] or username
        h, salt = hash_password(check_password(password, username))
        with self._tx() as s:
            if email and s.scalar(select(User.user_id).where(User.email == email)): raise AuthError('email_taken', 'This email address is already used by another account.', 409)
            u = User(username=username, display_name=display_name, role=role, password_hash=h, password_salt=salt, hash_params=':'.join(map(str, accounts.SCRYPT)),
                     must_change_password=must_change, active=True, failed_logins=0, created_at=now(), created_by=by['username'] if by else None, email=email)
            s.add(u)
            try: s.flush()
            except IntegrityError:
                s.rollback(); raise AuthError('username_taken', 'Username already taken.', 409) from None
            self._audit(s, 'user.create', by, f'{username} ({role})', ip)
            return self._public(u)

    @staticmethod
    def _admins_left(s, excluding):
        return s.scalar(select(func.count()).select_from(User).where(User.role == 'admin', User.active.is_(True), User.user_id != excluding))

    def update_user(self, user_id, by, ip=None, display_name=None, role=None, active=None, email=None):
        """email: None = unchanged, '' = removed. A NEW address is never set here (owner decision 2026-10-12): it goes
        through email_change_by_admin, so it only counts once its owner has confirmed it with a code."""
        new_email = check_email(email) if email is not None else None
        if new_email: raise AuthError('email_needs_code', 'A new email is set through the email change, which sends a code to it.', 400)
        with self._tx() as s:
            u = self._get(s, user_id, lock=True)
            if role is not None and role not in ROLES: raise AuthError('invalid_role', "Role must be 'admin' or 'user'.")
            loses_admin = u.role == 'admin' and u.active and ((role is not None and role != 'admin') or active is False)
            if loses_admin and not self._admins_left(s, user_id):
                raise AuthError('last_admin', 'The last admin cannot be demoted or deactivated.', 409)
            changes = []
            if display_name is not None:
                u.display_name = display_name.strip()[:80] or u.username; changes.append('name')
            if role is not None and role != u.role:
                changes.append(f'role {u.role} -> {role}'); u.role = role
            if email is not None and new_email != u.email:
                u.email = None; changes.append('email removed')
                s.execute(delete(EmailChange).where(EmailChange.user_id == user_id))
                s.execute(delete(PasswordReset).where(PasswordReset.user_id == user_id))   # a pending reset went to the old address
            if active is not None and bool(active) != bool(u.active):
                u.active, u.failed_logins, u.locked_until = bool(active), 0, None
                changes.append('activated' if active else 'deactivated')
                if not active: s.execute(delete(Session).where(Session.user_id == user_id))
            if changes: self._audit(s, 'user.update', by, f"{u.username}: {', '.join(changes)}", ip)
            s.flush()
            return self._public(u)

    def delete_user(self, user_id, by, ip=None):
        with self._tx() as s:
            u = self._get(s, user_id, lock=True)
            if by and by['user_id'] == user_id: raise AuthError('self_delete', 'You cannot delete your own account.', 409)
            if u.role == 'admin' and u.active and not self._admins_left(s, user_id):
                raise AuthError('last_admin', 'The last admin cannot be deleted.', 409)
            s.execute(delete(Session).where(Session.user_id == user_id))   # explicit: SQLite does not always run ON DELETE CASCADE
            self._audit(s, 'user.delete', by, u.username, ip)
            s.delete(u)

    @staticmethod
    def _set_password(u, password, must_change):
        u.password_hash, u.password_salt = hash_password(password)
        u.hash_params, u.must_change_password, u.failed_logins, u.locked_until = ':'.join(map(str, accounts.SCRYPT)), must_change, 0, None

    def reset_password(self, user_id, by, ip=None):
        """New temporary password (returned ONCE); all the user's sessions are revoked; must be changed at login."""
        temp = accounts.temp_password()
        with self._tx() as s:
            u = self._get(s, user_id, lock=True)
            self._set_password(u, temp, True)
            s.execute(delete(Session).where(Session.user_id == user_id))
            s.execute(delete(PasswordReset).where(PasswordReset.user_id == user_id))
            self._audit(s, 'user.reset_password', by, u.username, ip)
        return temp

    def change_password(self, user, old, new, keep_token=None, ip=None):
        keep = (self._claims(keep_token, verify_exp=False) or {}).get('sid') if keep_token else None
        with self._tx() as s:
            u = s.scalar(select(User).where(User.user_id == user['user_id']).with_for_update())
            if not u or not isinstance(old, str) or not self._verify(u, old): raise AuthError('wrong_password', 'Current password is wrong.', 403)
            check_password(new, u.username)
            if hmac.compare_digest(old, new): raise AuthError('invalid_password', 'The new password must differ from the current password.')
            self._set_password(u, new, False)
            s.execute(delete(Session).where(Session.user_id == u.user_id, Session.sid != (keep or '')))   # other sessions revoked
            s.execute(delete(PasswordReset).where(PasswordReset.user_id == u.user_id))
            self._audit(s, 'user.change_password', user, None, ip)

    # Forgot password (owner request 2026-10-08)
    def request_reset(self, login, minutes, ip=None):
        """Issue a temporary password for the account with this username or email. -> (user, temporary password) to be
        emailed, or None when there is nothing to send (unknown account, no email, deactivated, asked less than a minute
        ago). Never says which: the caller answers the same in every case."""
        login = login.strip().lower()[:254] if isinstance(login, str) else ''
        with self._tx() as s:
            u = s.scalar(select(User).where(User.email == login if '@' in login else User.username == login).with_for_update()) if login else None
            if not u or not u.active or not u.email:
                self._audit(s, 'password.forgot', u, 'nothing sent: ' + ('no email on the account' if u and not u.email else 'account inactive' if u else f'unknown login {login[:40]}'), ip)
                return None
            r = s.get(PasswordReset, u.user_id)
            t = now()
            if r and r.requested_at > t - datetime.timedelta(seconds=RESET_GAP_S):
                self._audit(s, 'password.forgot', u, 'nothing sent: asked again within a minute', ip); return None
            temp = accounts.temp_password()
            h, salt = hash_password(temp)
            if not r: r = PasswordReset(user_id=u.user_id); s.add(r)
            r.password_hash, r.password_salt, r.hash_params = h, salt, ':'.join(map(str, accounts.SCRYPT))
            r.requested_at, r.expires_at, r.ip = t, t + datetime.timedelta(minutes=minutes), ip
            self._audit(s, 'password.forgot', u, f'temporary password issued, valid {minutes} minutes', ip)
            return self._public(u), temp

    def cancel_reset(self, user_id, reason, ip=None):
        """The email could not be sent: drop the temporary password and record why (never the password itself)."""
        with self._tx() as s:
            s.execute(delete(PasswordReset).where(PasswordReset.user_id == user_id))
            u = s.get(User, user_id)
            self._audit(s, 'password.forgot', u, f'email not sent: {reason}'[:300], ip)

    # Own email change (owner request 2026-10-08)
    def email_change_start(self, user, password, new_email, ip=None):
        """Check the current password, then create the codes. -> dict(user, old_email, new_email, old_code | None, new_code).
        The codes leave this method only to be emailed."""
        new_email = check_email(new_email)
        if not new_email: raise AuthError('invalid_email', 'Invalid email address.')
        with self._tx() as s:
            u = s.scalar(select(User).where(User.user_id == user['user_id']).with_for_update())
            if not u or not isinstance(password, str) or not self._verify(u, password[:PASSWORD_MAX]):
                self._audit(s, 'email.change_start', u, 'refused: wrong password', ip)
                raise AuthError('wrong_password', 'Current password is wrong.', 403)
            if new_email == u.email: raise AuthError('email_same', 'This is already the email of your account.')
            if s.scalar(select(User.user_id).where(User.email == new_email, User.user_id != u.user_id)):
                raise AuthError('email_taken', 'This email address is already used by another account.', 409)
            r, t = s.get(EmailChange, u.user_id), now()
            if r and r.requested_at > t - datetime.timedelta(seconds=RESET_GAP_S):
                raise AuthError('too_soon', 'New codes can be requested once a minute.', 429)
            salt = secrets.token_bytes(16)
            old_code, new_code = (accounts.code() if u.email else None), accounts.code()
            if not r: r = EmailChange(user_id=u.user_id); s.add(r)
            r.new_email, r.salt, r.attempts, r.requested_at = new_email, salt, 0, t
            r.expires_at = t + datetime.timedelta(minutes=accounts.CODE_MINUTES)
            r.old_hash = accounts.code_hash(salt, old_code) if old_code else None
            r.new_hash = accounts.code_hash(salt, new_code)
            self._audit(s, 'email.change_start', u, 'codes sent to the ' + ('old and new addresses' if old_code else 'new address'), ip)
            return dict(user=self._public(u), old_email=u.email, new_email=new_email, old_code=old_code, new_code=new_code)

    def email_change_pending(self, user):
        with self._tx() as s:
            r = s.get(EmailChange, user['user_id'])
            if not r or r.expires_at <= now(): return None
            return dict(new_email=r.new_email, needs_old=r.old_hash is not None, expires_at=iso(r.expires_at), by_admin=r.requested_by)

    def email_change_by_admin(self, user_id, admin, admin_password, new_email, ip=None):
        """An admin enters a new address for ANOTHER user (owner decision 2026-10-12, option B): checked with the admin's
        own password; the address only becomes the account's email when its owner enters the code sent to it (signed in,
        Account email). The current email keeps working until then. -> dict(user, old_email, new_email, new_code)."""
        new_email = check_email(new_email)
        if not new_email: raise AuthError('invalid_email', 'Invalid email address.')
        with self._tx() as s:
            a = s.scalar(select(User).where(User.user_id == admin['user_id']))
            if not a or not isinstance(admin_password, str) or not self._verify(a, admin_password[:PASSWORD_MAX]):
                self._audit(s, 'email.change_start', admin, f'refused for user #{user_id}: wrong admin password', ip)
                raise AuthError('wrong_password', 'Your password is wrong.', 403)
            u = self._get(s, user_id, lock=True)
            if u.user_id == a.user_id:
                raise AuthError('own_email', 'Change your own email under Account email: it needs codes sent to the old and the new address.', 409)
            if new_email == u.email: raise AuthError('email_same', 'This is already the email of this account.')
            if s.scalar(select(User.user_id).where(User.email == new_email, User.user_id != u.user_id)):
                raise AuthError('email_taken', 'This email address is already used by another account.', 409)
            r, t = s.get(EmailChange, u.user_id), now()
            if r and r.requested_at > t - datetime.timedelta(seconds=RESET_GAP_S):
                raise AuthError('too_soon', 'New codes can be requested once a minute.', 429)
            salt, code = secrets.token_bytes(16), accounts.code()
            if not r: r = EmailChange(user_id=u.user_id); s.add(r)
            r.new_email, r.salt, r.attempts, r.requested_at, r.requested_by = new_email, salt, 0, t, a.username
            r.expires_at = t + datetime.timedelta(minutes=accounts.ADMIN_CODE_MINUTES)
            r.old_hash, r.new_hash = None, accounts.code_hash(salt, code)
            self._audit(s, 'email.change_start', admin, f'{u.username}: new address entered by an admin, code sent to it', ip)
            return dict(user=self._public(u), old_email=u.email, new_email=new_email, new_code=code)

    def email_change_cancel(self, user, ip=None, reason=None):
        with self._tx() as s:
            n = s.execute(delete(EmailChange).where(EmailChange.user_id == user['user_id'])).rowcount
            if n: self._audit(s, 'email.change_cancel', user, reason, ip)

    def email_change_confirm(self, user, old_code, new_code, ip=None):
        """Both codes right -> the email is changed. -> (user, previous email)."""
        with self._tx() as s:
            u = s.scalar(select(User).where(User.user_id == user['user_id']).with_for_update())
            r = s.get(EmailChange, user['user_id'])
            if not u or not r or r.expires_at <= now():
                if r: s.delete(r)
                raise AuthError('email_change_missing', 'No email change is waiting, or its codes expired. Start again.', 400)
            if r.attempts >= accounts.CODE_ATTEMPTS:
                s.delete(r); raise AuthError('too_many_attempts', 'Too many wrong codes. Start again.', 429)
            ok_new = hmac.compare_digest(accounts.code_hash(r.salt, new_code or ''), r.new_hash)
            ok_old = r.old_hash is None or hmac.compare_digest(accounts.code_hash(r.salt, old_code or ''), r.old_hash)
            if not (ok_new and ok_old):
                r.attempts += 1
                self._audit(s, 'email.change_fail', u, f'wrong code ({r.attempts}/{accounts.CODE_ATTEMPTS})', ip)
                raise AuthError('wrong_code', 'A code is wrong.' if r.old_hash else 'The code is wrong.', 400)
            if s.scalar(select(User.user_id).where(User.email == r.new_email, User.user_id != u.user_id)):
                s.delete(r); raise AuthError('email_taken', 'This email address is already used by another account.', 409)
            old, by = u.email, r.requested_by
            u.email = r.new_email
            s.delete(r)
            s.execute(delete(PasswordReset).where(PasswordReset.user_id == u.user_id))   # a pending reset went to the old address
            self._audit(s, 'email.change', u, f'email changed (confirmed by the user; entered by admin {by})' if by
                        else 'own email changed (verified)', ip)
            s.flush()
            return self._public(u), old

    # JWT
    def _encode(self, user_id, sid, issued, expires):
        if not self.secret: raise RuntimeError('S4_JWT_SECRET not set')
        aware = lambda d: d.replace(tzinfo=datetime.timezone.utc)
        return jwt.encode(dict(iss=JWT_ISS, sub=str(user_id), sid=sid, iat=aware(issued), exp=aware(expires)), self.secret, algorithm=JWT_ALG)

    def _claims(self, token, verify_exp=True):
        """Valid JWT claims, or None. Only HS256 with the server secret is accepted (alg 'none' and others are rejected)."""
        if not token or not self.secret or not isinstance(token, str): return None
        try:
            return jwt.decode(token, self.secret, algorithms=[JWT_ALG], issuer=JWT_ISS,
                              options=dict(require=['exp', 'iat', 'sub', 'sid', 'iss'], verify_exp=verify_exp))
        except jwt.InvalidTokenError:
            return None

    # Login & session
    @staticmethod
    def _verify(u, password):
        n, r, p = map(int, u.hash_params.split(':'))
        return hmac.compare_digest(hash_password(password, u.password_salt, (n, r, p))[0], u.password_hash)

    def _ip_blocked(self, ip):
        with self._lock:
            t = [x for x in self._ip_fail.get(ip, []) if x > time.time() - IP_WINDOW_S]
            self._ip_fail[ip] = t
            return len(t) >= IP_MAX_FAILED

    def _ip_failed(self, ip):
        with self._lock: self._ip_fail.setdefault(ip, []).append(time.time())

    def login(self, username, password, ip=None, user_agent=None):
        """Returns (JWT, user). Same error message for 'no such user' and 'wrong password'."""
        wrong_credentials = AuthError('invalid_credentials', 'Wrong username or password.', 401)
        if self._ip_blocked(ip): raise AuthError('too_many_attempts', 'Too many attempts. Try again in a few minutes.', 429)
        username = username.strip().lower() if isinstance(username, str) else ''
        if not isinstance(password, str) or len(password) > PASSWORD_MAX: password = ''
        with self._tx() as s:
            u = s.scalar(select(User).where(User.username == username).with_for_update())
            if not u:
                hash_password(password, self._dummy_salt)          # same cost as for a real user
                self._ip_failed(ip); self._audit(s, 'login.fail', None, username[:40], ip)
                raise wrong_credentials
            if u.locked_until and u.locked_until > now():
                self._audit(s, 'login.locked', u, None, ip)
                raise AuthError('too_many_attempts', f'Too many attempts. Try again in {LOCK_MINUTES} minutes.', 429)
            ok, reset = self._verify(u, password), s.get(PasswordReset, u.user_id)
            # temporary password from "forgot password": becomes the password and must be changed right away
            via_reset = bool(u.active and not ok and reset and reset.expires_at > now() and self._verify(reset, password))
            if not via_reset and (not ok or not u.active):
                failed = u.failed_logins + 1
                lock_now = failed >= MAX_FAILED
                u.failed_logins, u.locked_until = (0, now() + datetime.timedelta(minutes=LOCK_MINUTES)) if lock_now else (failed, None)
                self._ip_failed(ip); self._audit(s, 'login.fail', u, 'account locked' if lock_now else None, ip)
                raise wrong_credentials
            if via_reset:
                self._set_password(u, password, True)
                s.execute(delete(Session).where(Session.user_id == u.user_id))
                self._audit(s, 'password.reset_used', u, None, ip)
            if reset: s.delete(reset)   # used, or no longer needed: the user knows a valid password
            t = now(); session_expires = t + datetime.timedelta(hours=self.max_hours)
            sid = secrets.token_urlsafe(16)
            s.add(Session(sid=sid, user_id=u.user_id, created_at=t, last_seen_at=t, expires_at=session_expires, ip=ip, user_agent=(user_agent or '')[:200]))
            u.failed_logins, u.locked_until, u.last_login_at = 0, None, t
            s.execute(delete(Session).where(Session.expires_at < t))   # drop expired sessions
            self._audit(s, 'login.ok', u, None, ip)
            s.flush()
            return self._encode(u.user_id, sid, t, session_expires), self._public(u)

    def session_user(self, token, touch=True):
        """The session's user, or None. JWT signature + expiry, THEN the session row in the database (no cache).
        `touch` False: a request the page makes on its own (the incident badge) does not count as activity."""
        c = self._claims(token)
        if not c: return None
        t = now()
        with self._tx() as s:
            row = s.execute(select(Session, User).join(User, User.user_id == Session.user_id).where(Session.sid == c['sid'])).first()
            if not row or str(row[1].user_id) != c['sub']: return None
            ses, u = row
            if ses.expires_at <= t or ses.last_seen_at + datetime.timedelta(minutes=self.idle) <= t or not u.active:
                s.delete(ses); return None
            if touch and (t - ses.last_seen_at).total_seconds() >= 60: ses.last_seen_at = t   # record activity at most once a minute
            return self._public(u)

    def logout(self, token, user=None, ip=None):
        c = self._claims(token, verify_exp=False)
        with self._tx() as s:
            if c: s.execute(delete(Session).where(Session.sid == c['sid']))
            if user: self._audit(s, 'logout', user, None, ip)

    def bootstrap_admin(self, username, password):
        """Create the first admin ONLY when there are no users yet. The password must be changed at first login."""
        if not username or not password or self.count_users(): return None
        return self.create_user(username, 'Administrator', 'admin', password)

    # Collectors (docs/12-collector.md, step 2)
    # Secrets (enrollment token, key) are returned only by create / new_token / enroll / rotate. They are never logged or audited.
    @staticmethod
    def _collector(c):
        t = now()
        return dict(id=c.id, name=c.name, platform=c.platform, status=collectors.status(t, c.enrolled_at, c.last_seen, c.revoked_at),
                    created_at=iso(c.created_at), created_by=c.created_by, enrolled_at=iso(c.enrolled_at), last_seen=iso(c.last_seen),
                    last_ip=c.last_ip, version=c.version, options=json.loads(c.options) if c.options else None, group=c.group_name or '', revoked_at=iso(c.revoked_at), revoked_by=c.revoked_by,
                    enroll_expires=iso(c.enroll_expires) if c.enroll_hash and c.enroll_expires and c.enroll_expires > t else None,
                    previous_valid_until=iso(c.prev_until) if c.prev_key_hash and c.prev_until and c.prev_until > t else None,
                    checks_seen=c.checks_hash or '')

    def _collector_row(self, s, cid):
        c = s.scalar(select(Collector).where(Collector.id == cid).with_for_update())
        if not c: raise AuthError('not_found', 'Collector not found.', 404)
        return c

    @staticmethod
    def _new_enroll_token(c):
        text, secret = collectors.new_secret('enroll', c.id)
        c.enroll_hash, c.enroll_expires = collectors.secret_hash(secret), now() + datetime.timedelta(hours=collectors.ENROLL_HOURS)
        return text

    def collector_create(self, name, platform, by=None, ip=None, options=None, group=''):
        with self._tx() as s:
            c = Collector(name=name, platform=platform, created_at=now(), created_by=(by or {}).get('username'),
                          options=json.dumps(options) if options is not None else None, group_name=group or None)
            s.add(c)
            try: s.flush()
            except IntegrityError:
                s.rollback(); raise AuthError('name_taken', 'A collector with this name already exists.', 409) from None
            token = self._new_enroll_token(c)
            self._audit(s, 'collector.add', by, f'{name} ({platform})', ip)
            return self._collector(c), token

    def collector_set_group(self, cid, group, by=None, ip=None):
        with self._tx() as s:
            c = self._collector_row(s, cid)
            if (c.group_name or '') != group:
                self._audit(s, 'collector.group', by, f"{c.name}: {c.group_name or '-'} -> {group or '-'}", ip)
                c.group_name = group or None
            return self._collector(c)

    def collector_groups(self):
        """The distinct group names in use."""
        with self._tx() as s: return sorted({g for (g,) in s.execute(select(Collector.group_name).where(Collector.group_name.is_not(None)).distinct()) if g}, key=str.lower)

    def collector_list(self):
        with self._tx() as s: return [self._collector(c) for c in s.scalars(select(Collector).order_by(Collector.name))]

    def collector_get(self, cid):
        with self._tx() as s: return self._collector(self._collector_row(s, cid))

    def collector_set_options(self, cid, options, by=None, ip=None):
        with self._tx() as s:
            c = self._collector_row(s, cid)
            if c.revoked_at: raise AuthError('collector_revoked', 'This collector is revoked.', 409)
            c.options = json.dumps(options)
            self._audit(s, 'collector.options', by, c.name, ip)
            return self._collector(c)

    def collector_new_token(self, cid, by=None, ip=None):
        with self._tx() as s:
            c = self._collector_row(s, cid)
            if c.revoked_at: raise AuthError('collector_revoked', 'This collector is revoked.', 409)
            if c.enrolled_at: raise AuthError('collector_enrolled', 'This collector is already enrolled; replace its key instead.', 409)
            token = self._new_enroll_token(c)
            self._audit(s, 'collector.token', by, c.name, ip)
            return token

    def collector_enroll(self, token_text, ip=None, version=None):
        """Exchange the one-time token for the collector's key. One generic error for every cause, and each failure counts
        toward the same per-IP limit as wrong passwords, so tokens cannot be guessed."""
        if self._ip_blocked(ip): raise AuthError('too_many_attempts', 'Too many attempts. Try again in a few minutes.', 429)
        parsed = collectors.parse_secret(token_text, 'enroll')
        with self._tx() as s:
            c = s.scalar(select(Collector).where(Collector.id == parsed[0]).with_for_update()) if parsed else None
            t = now()
            if not (c and c.enroll_hash and c.enroll_expires and c.enroll_expires > t and not c.revoked_at
                    and hmac.compare_digest(c.enroll_hash, collectors.secret_hash(parsed[1]))):
                self._ip_failed(ip); self._audit(s, 'collector.enroll_fail', None, None, ip)
                raise AuthError('invalid_enrollment_token', 'Enrollment token is not valid.', 401)
            key, secret = collectors.new_secret('key', c.id)
            c.enroll_hash = c.enroll_expires = None   # works once
            c.key_hash, c.enrolled_at, c.last_seen, c.last_ip, c.version = collectors.secret_hash(secret), t, t, ip, (version or '')[:80] or None
            self._audit(s, 'collector.enroll', None, f'{c.name} {c.version or ""}'.strip(), ip)
            return self._collector(c), key

    def collector_check(self, key_text):
        """The collector this key belongs to, or None. Called on every request of the receiver: no audit, no write."""
        parsed = collectors.parse_secret(key_text, 'key')
        if not parsed: return None
        with self._tx() as s:
            c = s.get(Collector, parsed[0])
            if not c or c.revoked_at or not c.enrolled_at: return None
            h = collectors.secret_hash(parsed[1])
            cur = bool(c.key_hash) and hmac.compare_digest(c.key_hash, h)
            old = bool(c.prev_key_hash and c.prev_until and now() < c.prev_until) and hmac.compare_digest(c.prev_key_hash, h)
            return self._collector(c) if cur or old else None

    def collector_seen(self, cid, ip=None, version=None):
        """Last contact. Written at most once a minute per collector, so a busy collector does not hammer the database."""
        t = now()
        with self._lock:
            last = self._seen_at.get(cid)
            if last and (t - last).total_seconds() < 60: return
            self._seen_at[cid] = t
        with self._tx() as s:
            s.execute(update(Collector).where(Collector.id == cid).values(last_seen=t, last_ip=ip, version=(version or '')[:80] or None))

    def collector_rotate(self, cid, by=None, ip=None):
        with self._tx() as s:
            c = self._collector_row(s, cid)
            if c.revoked_at: raise AuthError('collector_revoked', 'This collector is revoked.', 409)
            if not c.enrolled_at: raise AuthError('collector_not_enrolled', 'This collector has not enrolled yet.', 409)
            key, secret = collectors.new_secret('key', c.id)
            c.prev_key_hash, c.prev_until = c.key_hash, now() + datetime.timedelta(hours=collectors.ROTATE_GRACE_HOURS)
            c.key_hash = collectors.secret_hash(secret)
            self._audit(s, 'collector.rotate', by, c.name, ip)
            return key

    def collector_revoke(self, cid, by=None, ip=None):
        with self._tx() as s:
            c = self._collector_row(s, cid)
            if c.revoked_at: raise AuthError('collector_revoked', 'This collector is already revoked.', 409)
            c.revoked_at, c.revoked_by = now(), (by or {}).get('username')
            c.key_hash = c.prev_key_hash = c.enroll_hash = c.prev_until = c.enroll_expires = None   # refused from this moment
            self._audit(s, 'collector.revoke', by, c.name, ip)
            return self._collector(c)

    def collector_delete(self, cid, by=None, ip=None):
        with self._tx() as s:
            c = self._collector_row(s, cid)
            if c.enrolled_at and not c.revoked_at: raise AuthError('collector_active', 'Revoke the collector before deleting it.', 409)
            self._audit(s, 'collector.delete', by, c.name, ip)
            s.delete(c)
        with self._lock: self._seen_at.pop(cid, None)

    def collector_set_checks(self, cid, value):
        """What checks the configuration it just downloaded holds."""
        with self._tx() as s: s.execute(update(Collector).where(Collector.id == cid).values(checks_hash=value))

    # Endpoints (docs/14-endpoints.md). The audit entries hold the name and the host, never a query string.
    @staticmethod
    def _endpoint(e):
        return dict(id=e.id, name=e.name, url=e.url, places=json.loads(e.places), interval_min=e.interval_min, alert_after=e.alert_after,
                    expect_status=e.expect_status, must_contain=e.must_contain, cert_days=[int(x) for x in e.cert_days.split(',') if x],
                    created_at=iso(e.created_at), created_by=e.created_by, updated_at=e.updated_at.isoformat(sep=' '))

    def _endpoint_row(self, s, eid):
        e = s.scalar(select(Endpoint).where(Endpoint.id == eid).with_for_update())
        if not e: raise AuthError('not_found', 'Endpoint not found.', 404)
        return e

    @staticmethod
    def _endpoint_fill(e, d):
        e.name, e.name_key, e.url, e.places = d['name'], d['name'].casefold(), d['url'], json.dumps(d['places'])
        e.interval_min, e.alert_after, e.expect_status, e.must_contain = d['interval_min'], d['alert_after'], d['expect_status'], d['must_contain']
        e.cert_days = ','.join(str(x) for x in d['cert_days'])
        e.updated_at = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)

    def _endpoint_unique(self, s, d, eid):
        for column, value, code, message in ((Endpoint.name_key, d['name'].casefold(), 'name_taken', 'An endpoint with this name already exists.'),
                                             (Endpoint.url, d['url'], 'url_taken', 'This address is already checked.')):
            if s.scalar(select(Endpoint.id).where(column == value, Endpoint.id != (eid or 0))): raise AuthError(code, message, 409)

    def _endpoint_flush(self, s):
        try: s.flush()
        except IntegrityError:   # two admins at once
            s.rollback(); raise AuthError('name_taken', 'An endpoint with this name already exists.', 409) from None

    def endpoint_list(self):
        with self._tx() as s: return [self._endpoint(e) for e in s.scalars(select(Endpoint).order_by(Endpoint.id))]

    def endpoint_get(self, eid):
        with self._tx() as s: return self._endpoint(self._endpoint_row(s, eid))

    def endpoint_create(self, d, by=None, ip=None, limit=100):
        with self._tx() as s:
            if s.scalar(select(func.count()).select_from(Endpoint)) >= limit: raise AuthError('too_many_endpoints', f'At most {limit} endpoints.', 409)
            self._endpoint_unique(s, d, None)
            e = Endpoint(created_at=now(), created_by=(by or {}).get('username'))
            self._endpoint_fill(e, d)
            s.add(e)
            self._endpoint_flush(s)
            self._audit(s, 'endpoint.add', by, f"{d['name']} ({endpoints.host_of(d['url'])})", ip)
            return self._endpoint(e)

    def endpoint_update(self, eid, d, by=None, ip=None):
        with self._tx() as s:
            e = self._endpoint_row(s, eid)
            self._endpoint_unique(s, d, eid)
            self._endpoint_fill(e, d)
            self._endpoint_flush(s)
            self._audit(s, 'endpoint.edit', by, f"{d['name']} ({endpoints.host_of(d['url'])})", ip)
            return self._endpoint(e)

    def endpoint_delete(self, eid, by=None, ip=None):
        with self._tx() as s:
            e = self._endpoint_row(s, eid)
            self._audit(s, 'endpoint.delete', by, f'{e.name} ({endpoints.host_of(e.url)})', ip)
            s.delete(e)

    def endpoint_drop_place(self, cid):
        """A deleted collector is no longer a place of any endpoint (its id may be given to a new one)."""
        with self._tx() as s:
            for e in s.scalars(select(Endpoint)):
                places = json.loads(e.places)
                if cid in places: e.places = json.dumps([p for p in places if p != cid]); e.updated_at = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
