"""FastAPI application: ONE process owns DuckDB (TRD K1), login + roles, security headers, static files.

Run with a single worker only: more than one worker = more than one DuckDB writer process.
"""
import contextlib, dataclasses, os

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.routing import APIRoute
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.routing import Match, Mount

from monishield import __version__
from monishield.application import account_service, ai_service, ai_suggest_service, alert_service, collector_feed, collector_service, endpoint_service, incident_service, metrics_feed, metrics_service, public_map_service, backup_service, import_service, ingest_service, kafka_service, password_service, retention_service, settings_service, sources
from monishield.domain import analysis, config_model, detect, log_formats, services, timezone
from monishield.infrastructure import auth as authmod, ai_client, ai_reads, ai_store, rule_runner, backup, checks_store, collector_inbox, config, db, envfile, geo_lookup, http_check, importer, inbox, incident_store, kafka_client, letter, analysis_file, log_format_file, log_lines, logfolders, mailer, metrics_store, notify_channels, refdata, uploads, warehouse, wirecrypto
from monishield.domain.errors import Fail
from monishield.interfaces.api import admin, ai as ai_api, answers, collector_install, collector_logs, collectors, config_api, endpoints, docs, home_meta, incidents as incidents_api, kafka, log_formats as log_formats_api, analysis as analysis_api, meta, notify, pages, servers, session, upload, users, versioning, wire as payload
from .common import ROLE_DEPS, FailureLimiter, RateWindow, Slots

WORKERS = 1  # a constant, not configuration (TRD §7.2)
CSP = ("default-src 'self'; img-src 'self' data: blob:; worker-src 'self' blob:; style-src 'self' 'unsafe-inline'; "
       "object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'")
HEADERS = {'Content-Security-Policy': CSP, 'X-Content-Type-Options': 'nosniff', 'Referrer-Policy': 'no-referrer', 'X-Frame-Options': 'DENY'}
ROUTERS = (meta.router, meta.operational, session.router, payload.router, users.router, collectors.router, collector_install.router, collector_logs.router, admin.router, upload.router, docs.router, notify.router, config_api.router, log_formats_api.router, analysis_api.router, kafka.router, pages.router, servers.router, endpoints.router, incidents_api.router, ai_api.router)



# files of the web app and the map: the built assets carry a hash of their content in the name, the others may change with a
# release or an ingest and are asked for again after a day
IMMUTABLE = 'public, max-age=31536000, immutable'
A_DAY = 'public, max-age=86400, must-revalidate'


class CachedFiles(StaticFiles):
    """Static files that the browser may keep (stage 66). `cache(path)` -> the Cache-Control of a file."""
    def cache(self, path): return A_DAY

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        if response.status_code in (200, 206, 304): response.headers.setdefault('Cache-Control', self.cache(path))
        return response


class SpaFiles(CachedFiles):
    """The built web app. App addresses are plain paths (/security?folder=…, owner request 2026-10-12): a path whose
    first segment is an app page (web/src/state.js) gets index.html and the app reads the path; anything else that is
    not a file stays 404."""
    PAGES = {'overview', 'command-center', 'trends', 'security', 'root-causes', 'availability', 'pods', 'business', 'tracing', 'raw-logs', 'servers', 'endpoints', 'incidents',
             'services', 'ips', 'configuration', 'collectors', 'admin', 'password', 'email', 'login'}

    def cache(self, path):
        first = path.replace(os.sep, '/').split('/', 1)[0]
        if first == 'assets': return IMMUTABLE
        return 'no-cache' if first in ('index.html', '.') else A_DAY

    async def get_response(self, path, scope):
        if (path == 'api' or path.startswith('api/')) and scope['method'] not in ('GET', 'HEAD'):
            # not a file: 405 where an API route has this address for another method, else 404 (the static file's 405 would be wrong here)
            known = any(r.matches(scope)[0] != Match.NONE for r in scope['app'].router.routes if not isinstance(r, Mount))
            raise StarletteHTTPException(405 if known else 404)
        try: return await super().get_response(path, scope)
        except StarletteHTTPException as e:
            if e.status_code != 404 or path.split('/', 1)[0] not in self.PAGES: raise
            return await super().get_response('index.html', scope)   # the page at an app address: 'no-cache' like index.html

def _deps(dependant):
    for d in dependant.dependencies:
        yield d.call
        yield from _deps(d)


def check_roles(routers):
    """Secure by default: every route must declare a role; otherwise the app refuses to start (TRD §8.3).

    Checked on the routers (not app.routes): FastAPI stores included routers lazily.
    """
    routes = [r for router in routers for r in router.routes]
    bare = [f'{sorted(r.methods)} {r.path}' for r in routes if not isinstance(r, APIRoute) or not set(_deps(r.dependant)) & set(ROLE_DEPS)]
    if bare: raise RuntimeError(f'routes without a role declaration: {bare}')
    return routes


def wire(state, cfg, env_path):
    """Composition root: infrastructure adapters + application services on `state` (= the services' ctx; see
    monishield/application/ports.py). The DuckDB connection (state.con) and accounts (state.auth) are opened at server start."""
    state.cfg, state.settings_pending, state.snapshot_error = cfg, [], None
    services.use(services.from_config(cfg))   # the site's service names (S4_SERVICE_NAMES, …) for parsers and queries
    timezone.use(timezone.from_config(cfg))   # the site's local time (S4_TIMEZONE_OFFSET)
    log_formats.use(config.log_format_rules(cfg))   # how each service logs (log-formats.toml); read by the parsers from step 1b
    analysis.use(config.analysis_settings(cfg))   # what the analysis pages read (analysis.toml)
    state.env = envfile.EnvStore(env_path)
    state.warehouse = warehouse.DuckWarehouse(state)
    state.answers = answers.Answers(state)   # page answers kept until the data or the settings change
    state.logfolders = logfolders.LogFolders(cfg)
    state.logformats = log_format_file.LogFormatFile(cfg.log_formats_file or os.path.join(cfg.state_dir, 'log-formats.toml'))   # the Log Formats page writes it
    state.analysisfile = analysis_file.AnalysisFile(cfg.analysis_file or os.path.join(cfg.state_dir, 'analysis.toml'))   # the Analysis Settings page writes it
    state.loglines = log_lines.LogLines()
    state.s3 = importer.S3Gateway(cfg)
    state.channels = notify_channels.Channels()
    state.mailer = mailer.Mailer(cfg)
    state.kafka_client = kafka_client.KafkaClient()
    state.inbox = inbox.Spool
    state.uploads = uploads.Uploads(cfg)
    state.maxmind = refdata.probe_maxmind
    state.geo = geo_lookup.GeoLookup(cfg)   # offline location of a new visitor for the live map
    state.wire = wirecrypto.WireCrypto(ttl_hours=cfg.session_max_hours)
    state.source = sources.S3   # this ctx is the S3 source; Kafka and collector are state.sources['kafka'] / ['collector'] (own database, own folders)
    state.ingest = ingest_service.IngestService(state)
    state.imports = import_service.ImportService(state)
    state.alerts = alert_service.Notifier(state)
    state.incident_store = incident_store.IncidentStore(state)
    state.incidents = incident_service.IncidentService(state)
    state.public_map = public_map_service.PublicMap(state)
    state.retention = retention_service.RetentionService(state)
    kcfg = config_model.kafka_config(cfg)
    k = sources.SourceCtx(state, sources.KAFKA, cfg=kcfg)
    k.warehouse, k.logfolders = warehouse.DuckWarehouse(k), logfolders.LogFolders(kcfg, kind='kafka')
    k.ingest, k.retention = ingest_service.IngestService(k), retention_service.RetentionService(k)
    ccfg = config_model.collector_config(cfg)
    c = sources.SourceCtx(state, sources.COLLECTOR, cfg=ccfg)
    c.warehouse, c.logfolders = warehouse.DuckWarehouse(c), logfolders.LogFolders(ccfg, kind='collector')
    c.ingest, c.retention = ingest_service.IngestService(c), retention_service.RetentionService(c)
    state.sources = {sources.S3: state, sources.KAFKA: k, sources.COLLECTOR: c}
    state.kafka = kafka_service.KafkaFeed(k)   # the consumer belongs to the Kafka source
    state.backups = backup.Backups(cfg)
    state.backup = backup_service.BackupService(state)
    state.resets = password_service.PasswordResets(state)
    state.emails = account_service.EmailChanges(state)
    state.collectors = collector_service.CollectorService(state)
    state.collector_inbox = collector_inbox.CollectorInbox(cfg.collector_inbox)
    state.collector_feed = collector_feed.CollectorFeed(state)
    state.metrics = metrics_store.MetricsStore(cfg.metrics_db_path)   # opened on first use; closed in lifespan
    state.metrics_feed = metrics_feed.MetricsFeed(state)
    state.metrics_service = metrics_service.MetricsService(state)   # roll-up and retention thread
    state.checks = checks_store.ChecksStore(state.metrics)   # results of the endpoint checks, in the metrics file
    state.checker = http_check.HttpChecker()
    state.endpoints = endpoint_service.EndpointService(state)   # definitions, scheduler, what the page reads
    state.endpoint_rates = RateWindow()           # Test Now and Check Now per user
    state.ai_store = ai_store.AiStore(state)      # providers, keys (encrypted), models, usage: tables in the account database
    state.ai_client = ai_client.AiClient()
    state.ai_reads = ai_reads.AiReads(state)
    state.rule_runner = rule_runner.RuleRunner()  # a suggested pattern runs in a process of its own
    state.ai = ai_service.AiService(state)
    state.ai_suggest = ai_suggest_service.AiSuggest(state)
    state.ai_rates = RateWindow()                 # requests that call a provider, per admin
    state.collector_failures = FailureLimiter()   # wrong collector keys per IP (receiver only)
    state.collector_slots = Slots()               # requests being read and stored (memory)
    state.collector_rates = RateWindow()          # requests per collector per minute
    return state


def migrate_kafka_layout(state):
    """Before the one-source-per-folder layout, Kafka's files lived in the S3 inbox (mark file, later also an "aside" folder).
    Move them into the Kafka inbox, and make the S3 database forget the folders that were Kafka's alone. Safe to repeat."""
    kafka_only, _ = inbox.migrate(state.cfg.inbox_dir, state.cfg.kafka_inbox)
    for folder in kafka_only:
        try: state.warehouse.forget(folder)
        except Exception: pass   # noqa: BLE001  nothing to forget; the folder is Kafka's from now on


def _error(status, code, message, headers=None): return JSONResponse(dict(error=dict(code=code, message=message)), status_code=status, headers=headers)


def create_app(cfg=None, env_path=None):
    """env_path = the .env file written by the Configuration page. Default: v2/.env when the configuration is read here; when
    the caller passes `cfg` (tests, embedding) without env_path, it is written next to its state_dir so v2/.env is untouched."""
    loaded = cfg is None
    cfg = dataclasses.replace(cfg or config.load())   # own copy: values from the page are applied to this object
    env_path = env_path or (config.DOTENV if loaded else os.path.join(cfg.state_dir, '.env'))

    @contextlib.asynccontextmanager
    async def lifespan(app):
        os.makedirs(cfg.state_dir, exist_ok=True)
        app.state.con = db.open(cfg.db_path)
        kafka = app.state.sources[sources.KAFKA]
        kafka.con = db.open(cfg.kafka_db_path)
        collector = app.state.sources[sources.COLLECTOR]
        collector.con = db.open(cfg.collector_db_path)
        if len(cfg.jwt_secret) < authmod.JWT_SECRET_MIN:
            raise RuntimeError(f'S4_JWT_SECRET is required (at least {authmod.JWT_SECRET_MIN} random characters); see .env.example')
        app.state.auth = authmod.Auth(cfg.auth_url, cfg.jwt_secret, cfg.session_idle_minutes, cfg.session_max_hours)
        app.state.auth.bootstrap_admin(cfg.admin_user, cfg.admin_password)
        settings_service.migrate(app.state)   # old settings in the account database -> .env (once)
        migrate_kafka_layout(app.state)   # Kafka's files out of the S3 inbox (old layout), before any ingest
        app.state.ingest.snapshot(missing_only=True)   # DbGate gets a copy right away, without waiting for ingest
        if cfg.ingest_on_start:
            app.state.ingest.start(by='(server start)')
            kafka.ingest.start(by='(server start)')   # waits for the S3 ingest: one ingest at a time
        app.state.imports.start_watch()
        app.state.alerts.start()
        try: app.state.metrics.open()
        except Exception: pass   # noqa: BLE001  the metrics file is not readable now: the receiver and the page report it, the log pages keep working
        app.state.metrics_service.start()   # hourly roll-up and retention of the metrics
        app.state.endpoints.start()   # the checks of the endpoints from this server
        app.state.collector_feed.start()   # ingest of what the receiver wrote (and a catch-up of folders not in the database yet)
        app.state.kafka.start()   # logs from Kafka (when S4_KAFKA_BROKERS + S4_KAFKA_TOPIC are set)
        app.state.retention.start()   # daily cleanup when S4_RETENTION_DAYS / S4_RETENTION_INBOX_DAYS are set
        kafka.retention.start()       # the same rules for the Kafka source
        collector.retention.start()   # and for the collector source
        app.state.backup.start()      # daily backup at S4_BACKUP_HOUR (WIB)
        yield
        app.state.retention.stop()
        app.state.backup.stop()
        kafka.retention.stop()
        collector.retention.stop()
        app.state.collector_feed.stop()
        app.state.metrics_service.stop()
        app.state.endpoints.stop()
        app.state.imports.stop_watch()
        app.state.alerts.stop()
        app.state.kafka.stop()
        app.state.imports.wait(timeout=600)
        app.state.ingest.wait(timeout=600)
        kafka.ingest.wait(timeout=600)
        collector.ingest.wait(timeout=600)
        app.state.metrics.close()
        app.state.auth.close()
        app.state.con.close()
        kafka.con.close()
        collector.con.close()

    app = FastAPI(title='MoniShield', version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    wire(app.state, cfg, env_path)
    detect.use(cfg)   # CRS paranoia level for derive via the API (Stage 21)
    check_roles(ROUTERS)
    for r in ROUTERS: app.include_router(r)

    @app.middleware('http')
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        for k, v in HEADERS.items(): response.headers.setdefault(k, v)
        if request.url.path.startswith('/api'): response.headers.setdefault('Cache-Control', 'no-store')
        return response

    app.add_middleware(payload.PayloadCrypto, state=app.state)   # encrypted bodies for the web UI (X-MS-Enc)
    app.add_middleware(versioning.OldPathAlias)   # outermost: the old unversioned browser paths for one release (versioning.py)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request, exc):
        d = exc.detail if isinstance(exc.detail, dict) else dict(code={404: 'not_found', 405: 'method_not_allowed'}.get(exc.status_code, 'error'), message=str(exc.detail))
        return _error(exc.status_code, d['code'], d['message'], exc.headers)

    @app.exception_handler(Fail)
    async def domain_error(request, exc):   # domain/application errors (accounts, queries, import, …) -> the same JSON as ApiError
        # an outside service failed (S3, Kafka, MaxMind, mail server): 424, not 502/504, because Cloudflare and other
        # proxies replace a 502/504 answer with their own error page and the real message never reaches the screen
        return _error(424 if exc.status in (502, 504) else exc.status, exc.code, exc.message)

    @app.exception_handler(RequestValidationError)
    async def bad_request(request, exc):  # input values are not echoed back
        fields = ', '.join(sorted({str(e['loc'][-1]) for e in exc.errors()}))
        return _error(400, 'invalid_parameter', f'Invalid parameter: {fields}.')

    @app.get('/mail-logo.png', include_in_schema=False)
    def mail_logo():   # public: the logo in emails (monishield/infrastructure/letter.py), no data
        return FileResponse(letter.LOGO, media_type='image/png', headers={'Cache-Control': 'public, max-age=86400'})

    # Static files: map (built by ingest) and the built web app. No log data; data only goes through /api.
    os.makedirs(os.path.join(cfg.data_dir, 'map'), exist_ok=True)
    app.mount('/map', CachedFiles(directory=os.path.join(cfg.data_dir, 'map')), name='map')
    dist = os.path.join(config.V2_DIR, 'web', 'dist')
    if os.path.isdir(dist):
        @app.get('/', include_in_schema=False)
        def home(request: Request, lang: str | None = None):   # public: the home page with its link preview tags (home_meta.py)
            with open(os.path.join(dist, 'index.html'), encoding='utf-8') as fh: page = fh.read()
            u = (cfg.dashboard_url or '').strip().rstrip('/')
            base = u if u.startswith('https://') else str(request.base_url).rstrip('/')
            pick = home_meta.pick_lang(lang, request.headers.get('accept-language'))
            return HTMLResponse(home_meta.render(page, pick, base, cfg.source_url), headers={'Cache-Control': 'no-cache', 'Vary': 'Accept-Language'})
        app.mount('/', SpaFiles(directory=dist, html=True), name='web')
    return app
