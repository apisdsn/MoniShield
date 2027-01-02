"""MoniShield configuration model (TRD §6.3): all settings with their default values. Pure data; READING from the
environment / .env / config.toml is done by the loader in monishield/infrastructure/config.py.

Every field can be set through the environment/.env as S4_<NAME> (lists and dicts written as JSON). Naming
exception: third-party credentials use their standard names (MAXMIND_*, AWS_*, TELEGRAM_BOT_TOKEN, …). Secrets are never printed.
"""
import dataclasses, json, os

from monishield.domain import client_address, rules

# secret -> its environment variable name
SECRETS = {'admin_password': 'S4_ADMIN_PASSWORD', 'job_token': 'S4_JOB_TOKEN', 'jwt_secret': 'S4_JWT_SECRET',
           'auth_database_url': 'S4_AUTH_DATABASE_URL',   # contains the PostgreSQL password
           'maxmind_account_id': 'MAXMIND_ACCOUNT_ID', 'maxmind_license_key': 'MAXMIND_LICENSE_KEY',
           'aws_access_key_id': 'AWS_ACCESS_KEY_ID', 'aws_secret_access_key': 'AWS_SECRET_ACCESS_KEY', 'aws_session_token': 'AWS_SESSION_TOKEN',
           'azure_storage_account': 'AZURE_STORAGE_ACCOUNT', 'azure_storage_key': 'AZURE_STORAGE_KEY',
           'telegram_bot_token': 'TELEGRAM_BOT_TOKEN', 'discord_webhook_url': 'DISCORD_WEBHOOK_URL', 'smtp_password': 'SMTP_PASSWORD',
           'kafka_password': 'KAFKA_PASSWORD'}


ALERT_EVENTS = ('spike', 'critical', 'ingest_failed', 'sync_failed', 'folder_missing', 'backup_failed', 'metric_unusual', 'disk_full', 'collector_offline', 'endpoint_down', 'cert_expiring', 'summary')


@dataclasses.dataclass
class Config:
    log_dir: str = ''     # log folder YYYY-MM-DD/…; default (set by the config loader): logs/ in the project folder
    data_dir: str = ''    # default (set by the config loader): data/ in the project folder
    cache_dir: str = ''   # default: <log_dir>/.cache (old system cache, to avoid re-downloading ±100 MB)
    state_dir: str = ''   # default: data_dir
    inbox_dir: str = ''   # default: data_dir/inbox
    bind: str = '127.0.0.1:8000'
    api_url: str = ''     # API address for command-line commands (Docker: http://app:8000); empty = from bind. Set -> never opens DuckDB itself
    ingest_on_start: bool = True
    offline: bool = False  # never download anything (IP databases, map files); use what is already in the cache
    cookie_secure: bool = True
    trust_proxy: bool = False  # true when a reverse proxy is in front: client IP is taken from X-Forwarded-For
    trust_cloudflare: bool = False   # true behind Cloudflare: the visitor's IP is CF-Connecting-IP, only from Cloudflare addresses
    cloudflare_ips: str = client_address.CLOUDFLARE_IPS   # Cloudflare's ranges (comma-separated CIDRs)
    admin_user: str = ''
    admin_password: str = ''
    job_token: str = ''
    jwt_secret: str = ''          # signing secret for session JWTs (HS256), at least 32 characters
    auth_database_url: str = ''   # postgresql+psycopg://user:password@host:5432/db ; empty = SQLite in state_dir (test/local)
    session_idle_minutes: int = 60
    session_max_hours: int = 12
    password_reset: bool = True       # "forgot password" on the sign-in page emails a temporary password (needs the mail server)
    password_reset_minutes: int = 30  # how long that temporary password works
    timezone_offset: str = '+07:00'   # local time of the monitored site (pages, hours, folder dates, daily jobs); domain/timezone.py
    timezone_label: str = 'WIB'       # its name shown next to times
    # site profile (domain/services.py): the values below are a site's own; the defaults name nothing real
    server_ip: str = ''             # public IP of the server = destination point on the map; empty = server_fallback's place
    server_fallback: list = dataclasses.field(default_factory=lambda: list(rules.SERVER_FALLBACK))
    hosts: dict = dataclasses.field(default_factory=dict)   # upstream -> public base URL, e.g. {"web-frontend-3000": "https://app.example.com"}
    dns_upstream: str = ''          # cluster DNS upstream shown on the Root causes page, e.g. 10.0.0.10
    upstream_prefix: str = ''       # namespace prefix of nginx upstream names, e.g. "example-example-" (stripped)
    service_names: dict = dataclasses.field(default_factory=dict)   # role -> service folder name, e.g. {"events": "orders-api"}
    event_tag: str = 'APP'          # tag of the events service lines: [APP-INFO] {...}
    analysis_file: str = ''         # Analysis Settings (stage 62): access log, application logs, request ID field, business rules; default: <state_dir>/analysis.toml
    log_formats_file: str = ''      # rules of how each service logs (docs/11-log-formats.md); default: <state_dir>/log-formats.toml
    business_endpoints: dict = dataclasses.field(default_factory=dict)   # "POST /path" -> business metric; empty = the generic set
    maxmind_account_id: str = ''
    maxmind_license_key: str = ''
    attack_rules: str = 'crs'      # Security view: 'crs' (OWASP CRS + CAPEC, Stage 21) or 'legacy' (old system rules; parity test)
    attack_paranoia: int = 1       # CRS paranoia level 1..4 (ASSUMPTION S1: 1, fewest false positives)
    import_buckets: dict = dataclasses.field(default_factory=dict)  # bucket -> [allowed prefixes]; empty = import off
    storage_provider: str = 'aws'   # object storage: aws | r2 | minio | wasabi | gcs | spaces | azure | s3 (monishield/domain/storage.py)
    storage_endpoint: str = ''      # S3 endpoint for providers other than AWS (e.g. https://<account>.r2.cloudflarestorage.com)
    import_region: str = ''         # free text, e.g. ap-southeast-3 (AWS), auto (R2, GCS), sgp1 (Spaces); empty = the SDK default
    import_max_objects: int = 500
    import_max_object_mb: int = 1024
    import_max_total_mb: int = 5120
    import_timeout_minutes: int = 30
    duckdb_snapshot: bool = False  # DuckDB read-only copy (data/snapshot/) after each ingest, for DbGate in docker compose
    import_extract: bool = True    # imported .log.gz is extracted to .log in the inbox right away (owner request 2026-10-07)
    blocklist_exclude: str = ''              # IP/CIDR never put on the blocklist (comma-separated), e.g. office IPs, uptime monitors
    blocklist_exclude_org: str = ''   # network owners (regex, case-insensitive) never blocked and shown as own network, e.g. EXAMPLE ORG; empty = none
    s3_watch: str = ''              # watched S3 parent prefix, e.g. s3://bucket-name/k8s-logs/ (comma for >1); empty = off
    s3_watch_minutes: int = 60      # automatic check interval (minutes); 0 = only via the "Check S3 now" button / cron
    s3_watch_days: int = 30         # only folders dated within the last N days are fetched automatically (0 = all history)
    s3_watch_max_folders: int = 3   # max new folders per round (newest first); the rest follow in later rounds
    s3_watch_recheck_days: int = 1  # synced folders dated >= today - N are re-checked every round (files that arrive late)
    s3_watch_enabled: bool = True   # false = automatic sync turned off without erasing the S4_S3_WATCH address (the "Turn off" button on the page)
    aws_access_key_id: str = ''
    aws_secret_access_key: str = ''
    aws_session_token: str = ''
    azure_storage_account: str = ''   # Azure Blob Storage (storage_provider = azure)
    azure_storage_key: str = ''
    # notifications (the Configuration page -> Notifications writes here; monishield/alerts.py)
    alert_telegram: bool = False
    telegram_bot_token: str = ''
    alert_telegram_chat_id: str = ''
    alert_discord: bool = False
    discord_webhook_url: str = ''
    alert_email: bool = False
    smtp_host: str = ''
    smtp_port: int = 587
    smtp_security: str = 'starttls'   # starttls | ssl | none
    smtp_username: str = ''
    smtp_password: str = ''
    smtp_from: str = ''
    smtp_to: str = ''                 # recipients, comma-separated
    alert_events: str = 'spike,critical,ingest_failed,sync_failed,folder_missing,backup_failed,disk_full,collector_offline,endpoint_down,cert_expiring,summary'   # from ALERT_EVENTS, comma-separated
    alert_lang: str = 'id'
    dashboard_url: str = ''           # dashboard address for links in messages, e.g. https://monishield.example.com
    alert_missing_hour: int = 10      # hour (local time) of the "today's log folder has not arrived" check
    source_url: str = ''            # "Source code" link on the public home page, e.g. https://github.com/example/monishield; empty = no link
    public_map: bool = True           # live map on the public home page (domain/public_map.py: coarse cells, no IP addresses)
    alert_summary_hour: int = 8       # hour (local time) from which the daily report of the newest complete folder is sent
    alert_spike: str = ''             # spike thresholds per number, "key=factor:minimum increase", e.g. n5xx=3:50,errors=off; empty = defaults
    alert_service_spike: str = 'default=2:50'   # service errors vs their own average, e.g. default=2:50,report-service=3:200,coredns=off
    # logs from Kafka (Rancher cluster logging -> Kafka; monishield/kafka_in.py)
    kafka_enabled: bool = True        # false = consumer turned off without erasing the broker address
    kafka_brokers: str = ''           # host:9092[,host2:9092]; empty = Kafka not used
    kafka_topic: str = ''
    kafka_group: str = 'monishield'   # consumer group (read position stored in Kafka)
    kafka_security: str = 'plaintext' # plaintext | sasl_plaintext | sasl_ssl | ssl
    kafka_sasl_mechanism: str = 'PLAIN'   # PLAIN | SCRAM-SHA-256 | SCRAM-SHA-512
    kafka_username: str = ''
    kafka_password: str = ''
    kafka_ca_file: str = ''           # CA certificate (PEM) for ssl/sasl_ssl; empty = system CA
    kafka_offset_reset: str = 'earliest'   # a new group starts from: earliest (all messages still retained) | latest
    kafka_ingest_minutes: int = 5     # interval of periodic ingest of files grown from Kafka
    # logs from collectors (OpenTelemetry Collector -> POST /api/v1/collector/logs; docs/12-collector.md)
    collector_inbox_dir: str = ''     # default: <inbox>/collector
    collector_max_body_mb: int = 8    # request body as sent (usually gzip)
    collector_max_raw_mb: int = 16    # body after gunzip
    collector_rate_per_min: int = 600   # requests per collector per minute
    collector_max_concurrent: int = 4   # requests being read and stored at once (memory); more get 503 busy
    collector_ingest_seconds: int = 300   # interval of the ingest of the folders the receiver wrote to
    collector_min_free_mb: int = 1024   # free disk under the inbox below which the receiver answers 503
    collector_max_age_hours: int = 24   # a log record whose own time is older than this is rejected as "too old" (0 = no limit)
    collector_otel_version: str = '0.163.2'   # otelcol-contrib release the install scripts and the Helm values use (released 2026-10-21)
    collector_public_url: str = ''    # address collectors send to (https://logs.example.com); empty = the address the request used
    # server and container metrics from collectors (POST /api/v1/collector/metrics; docs/13-metrics.md)
    metrics_raw_days: int = 7         # values as they arrived (about every 30 seconds) are kept this long
    metrics_hour_days: int = 90       # hourly averages are kept this long
    # download source & external service addresses (formerly hard-coded; default = official addresses)
    url_maxmind: str = 'https://download.maxmind.com/geoip/databases/{}/download?suffix=zip'   # {} = GeoLite2 edition name
    url_ip2asn: str = rules.IP2ASN_URL
    url_land: str = rules.LAND_URL
    url_borders: str = 'https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_50m_admin_0_boundary_lines_land.geojson'
    url_provinces: str = 'https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_10m_admin_1_states_provinces.geojson'
    url_countries: str = rules.COUNTRIES_URL
    url_country_shapes: str = rules.COUNTRY_SHAPES_URL
    url_geonames: str = rules.GEONAMES_URL
    telegram_api: str = 'https://api.telegram.org'
    # reference data refresh & other limits
    geo_max_age_days: int = 7         # GeoLite2 re-downloaded when older (MaxMind license: max. 30)
    asn_max_age_days: int = 7         # ip2asn re-downloaded when older
    map_max_age_days: int = 3650      # map files (land, borders, labels)
    upload_session_hours: int = 6     # abandoned folder upload sessions are cleaned up after this
    api_encryption: bool = True       # web UI request/response bodies encrypted with a per-page AES-GCM key (monishield/interfaces/api/wire.py)
    # data retention (monishield/domain/retention.py); 0 = keep forever
    retention_days: int = 0           # folders older than N days are removed from the database (log files are not touched)
    retention_inbox_days: int = 0     # inbox folders (S3 imports, uploads, Kafka) older than N days are deleted from disk
    # backup (monishield/infrastructure/backup.py, owner request 2026-10-27): both DuckDB databases + the account database, daily
    backup_enabled: bool = True       # daily backup at backup_hour (local time)
    backup_hour: int = 2              # hour of the day (local time) the daily backup runs
    backup_keep: int = 7              # daily backups kept in backup_dir (older ones are deleted)
    backup_dir: str = ''              # default: <data_dir>/backup
    backup_s3: str = ''               # optional copy to object storage, s3://bucket/prefix/ (the keys of the object storage settings; need write access)

    @property
    def db_path(self): return os.path.join(self.data_dir, 'monishield.duckdb')

    @property
    def backup_path(self): return self.backup_dir or os.path.join(self.data_dir, 'backup')

    @property
    def kafka_inbox(self): return os.path.join(self.inbox_dir, 'kafka')   # Kafka's own folders: <inbox>/kafka/<date>/…

    @property
    def collector_inbox(self): return self.collector_inbox_dir or os.path.join(self.inbox_dir, 'collector')   # collector's own folders

    @property
    def kafka_db_path(self): return os.path.join(self.data_dir, 'kafka', 'monishield.duckdb')

    @property
    def collector_db_path(self): return os.path.join(self.data_dir, 'collector', 'monishield.duckdb')

    @property
    def metrics_db_path(self): return os.path.join(self.data_dir, 'metrics.duckdb')

    @property
    def auth_url(self):
        """SQLAlchemy URL of the account database: PostgreSQL when configured, otherwise an SQLite file through the same ORM."""
        return self.auth_database_url or 'sqlite:///' + os.path.join(self.state_dir, 'auth.db')

    def public(self):
        """Configuration contents for printing: secrets only as 'set' / 'empty'."""
        d = dataclasses.asdict(self)
        return {k: ('set' if v else 'empty') if k in SECRETS else v for k, v in d.items()}


def env_name(key): return SECRETS.get(key) or 'S4_' + key.upper()


def cast(value, default):
    """Text from .env / the page -> the type of the field's default value (bool, int, JSON list/dict, text)."""
    if isinstance(default, bool):
        if value.strip().lower() in ('1', 'true', 'yes', 'ya'): return True
        if value.strip().lower() in ('0', 'false', 'no', 'tidak', ''): return False
        raise ValueError('must be true or false')
    if isinstance(default, int): return int(value)
    if isinstance(default, (list, dict)):
        v = json.loads(value)
        if not isinstance(v, type(default)): raise ValueError(f'must be JSON of type {type(default).__name__}')
        return v
    return value


class SourceConfig:
    """The configuration seen by one data source (owner request 2026-10-23: S3 and Kafka each have their own database and
    folders, nothing is mixed). A LIVE view of the one Config: every setting (also those changed from the page) is the same
    object's, only the paths of the source are its own. Assigning writes through to the Config."""

    def __init__(self, base, **own):
        object.__setattr__(self, '_base', base)
        object.__setattr__(self, '_own', own)

    def __getattr__(self, name):
        own = object.__getattribute__(self, '_own')
        return own[name] if name in own else getattr(object.__getattribute__(self, '_base'), name)

    def __setattr__(self, name, value): setattr(object.__getattribute__(self, '_base'), name, value)


def kafka_config(cfg):
    """Config for the Kafka source: own database and own inbox, no main log folder, no DbGate copy."""
    return SourceConfig(cfg, source='kafka', log_dir='', inbox_dir=cfg.kafka_inbox, db_path=cfg.kafka_db_path, duckdb_snapshot=False)


def collector_config(cfg):
    """Config for the collector source: own database and own inbox, no main log folder, no DbGate copy."""
    return SourceConfig(cfg, source='collector', log_dir='', inbox_dir=cfg.collector_inbox, db_path=cfg.collector_db_path, duckdb_snapshot=False)
