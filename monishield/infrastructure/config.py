"""Configuration (TRD §6.3). Priority order: environment variables > v2/.env > v2/config.toml > defaults.

Defaults name no real site (the site's own values live in .env). Every key can be set via the environment/.env as S4_<NAME>
(lists and dicts are written as JSON). Naming exception: third-party credentials use their standard names
(MAXMIND_*, AWS_*). Secrets come only from the environment/.env and are never printed.
"""
import dataclasses, os, re, tomllib

from monishield.domain.config_model import SECRETS, Config, env_name   # noqa: F401  (re-exported through this module)
from monishield.domain.config_model import cast as _cast
from monishield.domain import alerts, analysis, client_address, collector_config, log_formats, retention, services, timezone
from monishield.domain.errors import Fail

V2_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # project root (formerly the v2/ folder in the dashboard-logging repo)
DOTENV = os.path.join(V2_DIR, '.env')   # read by load(); the Configuration page writes here (monishield/envfile.py)


def read_dotenv(path):
    """KEY=VALUE per line; '# comment' lines/tails are dropped; quotes around the value are dropped. No variable expansion."""
    out = {}
    if not os.path.exists(path): return out
    with open(path, encoding='utf-8') as fh:
        for n, line in enumerate(fh, 1):
            line = line.strip()
            if not line or line.startswith('#'): continue
            k, sep, v = line.removeprefix('export ').partition('=')
            if not sep or not k.strip().replace('_', '').isalnum(): raise SystemExit(f'{path}:{n}: not KEY=VALUE')
            v = v.strip()
            if v[:1] in ('"', "'") and v.find(v[0], 1) > 0: v = v[1:v.find(v[0], 1)]  # quoted: up to the closing quote
            else: v = re.split(r'(^|\s+)#', v, maxsplit=1)[0].strip()                  # unquoted: drop the trailing comment
            out[k.strip()] = v
    return out


def load(env=None, dotenv=None):
    """default env = os.environ; default dotenv = v2/.env (skip with dotenv=False)."""
    env = os.environ if env is None else env
    file_env = {} if dotenv is False else read_dotenv(dotenv or DOTENV)
    get = lambda name: env.get(name, file_env.get(name))  # the environment beats .env
    cfg = Config()
    names = {f.name: getattr(cfg, f.name) for f in dataclasses.fields(cfg)}
    path = get('S4_CONFIG') or os.path.join(V2_DIR, 'config.toml')
    if os.path.exists(path):
        with open(path, 'rb') as fh:
            for k, v in tomllib.load(fh).items():
                if k not in names: raise SystemExit(f'{path}: unknown key: {k}')
                if k in SECRETS: raise SystemExit(f'{path}: {k} may only be set via environment variables or .env')
                setattr(cfg, k, v)
    for k, default in names.items():
        raw = get(env_name(k))
        if raw is None or (raw == '' and not isinstance(default, (str, bool))): continue
        try: setattr(cfg, k, _cast(raw, default))
        except ValueError as e: raise SystemExit(f'{env_name(k)}: {e}')  # the value is not printed: it may be secret
    unknown = sorted(k for k in file_env if k.startswith('S4_') and k != 'S4_CONFIG' and k not in {env_name(n) for n in names})
    if unknown: raise SystemExit(f'.env: unknown keys: {", ".join(unknown)}')
    cfg.log_dir = os.path.abspath(cfg.log_dir or os.path.join(V2_DIR, 'logs'))
    cfg.data_dir = os.path.abspath(cfg.data_dir or os.path.join(V2_DIR, 'data'))
    cfg.cache_dir = os.path.abspath(cfg.cache_dir or os.path.join(cfg.log_dir, '.cache'))
    cfg.state_dir = os.path.abspath(cfg.state_dir or cfg.data_dir)
    cfg.inbox_dir = os.path.abspath(cfg.inbox_dir or os.path.join(cfg.data_dir, 'inbox'))
    cfg.analysis_file = os.path.abspath(cfg.analysis_file or os.path.join(cfg.state_dir, 'analysis.toml'))
    cfg.log_formats_file = os.path.abspath(cfg.log_formats_file or os.path.join(cfg.state_dir, 'log-formats.toml'))
    if cfg.attack_rules == 'lama': cfg.attack_rules = 'legacy'   # the value's earlier (Indonesian) name
    if cfg.attack_rules not in ('crs', 'legacy'): raise SystemExit("S4_ATTACK_RULES must be 'crs' or 'legacy'")
    if not 1 <= cfg.attack_paranoia <= 4: raise SystemExit('S4_ATTACK_PARANOIA must be 1..4')
    if cfg.kafka_security not in ('plaintext', 'sasl_plaintext', 'sasl_ssl', 'ssl'): raise SystemExit('S4_KAFKA_SECURITY must be plaintext, sasl_plaintext, sasl_ssl, or ssl')
    if cfg.kafka_sasl_mechanism.upper() not in ('PLAIN', 'SCRAM-SHA-256', 'SCRAM-SHA-512'): raise SystemExit('S4_KAFKA_SASL_MECHANISM must be PLAIN, SCRAM-SHA-256, or SCRAM-SHA-512')
    if cfg.kafka_offset_reset not in ('earliest', 'latest'): raise SystemExit("S4_KAFKA_OFFSET_RESET must be 'earliest' or 'latest'")
    if not 1 <= cfg.kafka_ingest_minutes <= 1440: raise SystemExit('S4_KAFKA_INGEST_MINUTES must be 1..1440')
    for k in ('collector_max_body_mb', 'collector_max_raw_mb', 'collector_rate_per_min'):
        if not 1 <= getattr(cfg, k) <= 100000: raise SystemExit(f'{env_name(k)} must be 1..100000')
    if not 1 <= cfg.collector_max_concurrent <= 64: raise SystemExit('S4_COLLECTOR_MAX_CONCURRENT must be 1..64')
    if not 1 <= cfg.collector_ingest_seconds <= 86400: raise SystemExit('S4_COLLECTOR_INGEST_SECONDS must be 1..86400')
    if not 0 <= cfg.collector_max_age_hours <= 87600: raise SystemExit('S4_COLLECTOR_MAX_AGE_HOURS must be 0..87600')
    if cfg.collector_min_free_mb < 0: raise SystemExit('S4_COLLECTOR_MIN_FREE_MB must be 0 or more')
    if not re.fullmatch(r'\d{1,3}\.\d{1,3}\.\d{1,3}', cfg.collector_otel_version): raise SystemExit('S4_COLLECTOR_OTEL_VERSION must look like 0.163.2')
    if cfg.collector_public_url:
        try: cfg.collector_public_url = collector_config.base_url(cfg.collector_public_url)
        except Fail as e: raise SystemExit(f'S4_COLLECTOR_PUBLIC_URL: {e.message}') from None
    elif dom := (get('DOCKER_INGEST_DOMAIN') or '').strip():   # the receiver subdomain served by Caddy (docs/07-deploy-vps.md)
        if not re.fullmatch(r'[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?(\.[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?)+', dom): raise SystemExit('DOCKER_INGEST_DOMAIN must be a host name such as ingest.example.com')
        cfg.collector_public_url = f'https://{dom}'
    if not 1 <= cfg.metrics_raw_days <= 3650: raise SystemExit('S4_METRICS_RAW_DAYS must be 1..3650')
    if not cfg.metrics_raw_days <= cfg.metrics_hour_days <= 36500: raise SystemExit('S4_METRICS_HOUR_DAYS must be S4_METRICS_RAW_DAYS..36500')
    if cfg.collector_inbox_dir: cfg.collector_inbox_dir = os.path.abspath(cfg.collector_inbox_dir)
    if msg := timezone.validate(cfg.timezone_offset, cfg.timezone_label): raise SystemExit(f'S4_TIMEZONE_OFFSET / S4_TIMEZONE_LABEL: {msg}')
    if not 0 <= cfg.backup_hour <= 23: raise SystemExit('S4_BACKUP_HOUR must be 0..23 (local time)')
    if not 1 <= cfg.backup_keep <= 365: raise SystemExit('S4_BACKUP_KEEP must be 1..365')
    if cfg.backup_s3 and not cfg.backup_s3.startswith('s3://'): raise SystemExit('S4_BACKUP_S3 must look like s3://bucket/prefix/')
    if msg := retention.validate(cfg.retention_days, cfg.retention_inbox_days): raise SystemExit(f'S4_RETENTION_DAYS / S4_RETENTION_INBOX_DAYS: {msg}')
    try: alerts.parse_spike(cfg.alert_spike); alerts.parse_service_spike(cfg.alert_service_spike)
    except alerts.AlertFail as e: raise SystemExit(f'S4_ALERT_SPIKE / S4_ALERT_SERVICE_SPIKE: {e}') from None
    if msg := services.validate(cfg.service_names, cfg.event_tag, cfg.business_endpoints):
        raise SystemExit(f'S4_SERVICE_NAMES / S4_EVENT_TAG / S4_BUSINESS_ENDPOINTS: {msg}')
    analysis_settings(cfg)
    log_format_rules(cfg)   # a rules file that cannot be used stops the start, like a bad setting
    if not 5 <= cfg.password_reset_minutes <= 1440: raise SystemExit('S4_PASSWORD_RESET_MINUTES must be 5..1440')
    if not 1 <= cfg.geo_max_age_days <= 30: raise SystemExit('S4_GEO_MAX_AGE_DAYS must be 1..30 (GeoLite2 license)')
    if cfg.url_maxmind.count('{}') != 1: raise SystemExit('S4_URL_MAXMIND must contain exactly one {} (edition name)')
    cfg.cloudflare_ips = cfg.cloudflare_ips.strip() or client_address.CLOUDFLARE_IPS   # empty = the built-in list
    try: client_address.networks(cfg.cloudflare_ips)
    except ValueError: raise SystemExit('S4_CLOUDFLARE_IPS must be comma-separated IP ranges (CIDR)') from None
    if cfg.source_url and not re.match(r'https?://', cfg.source_url): raise SystemExit('S4_SOURCE_URL must start with http:// or https://')
    for k in ('url_maxmind', 'url_ip2asn', 'url_land', 'url_borders', 'url_provinces', 'url_countries', 'url_country_shapes', 'url_geonames', 'telegram_api'):
        if not re.match(r'https?://', getattr(cfg, k)): raise SystemExit(f'{env_name(k)} must start with http:// or https://')
    return cfg


def log_format_rules(cfg):
    """The log format rules of the site: from cfg.log_formats_file when it exists, else today's rules built from the site
    profile (domain/log_formats.py). SystemExit with the rule's position when the file cannot be used."""
    path = cfg.log_formats_file
    if not path or not os.path.exists(path): return log_formats.default_rules(services.from_config(cfg))
    try:
        with open(path, 'rb') as fh: return log_formats.rules_from(tomllib.load(fh))
    except tomllib.TOMLDecodeError as e: raise SystemExit(f'{path}: not valid TOML ({e})') from None
    except log_formats.FormatError as e: raise SystemExit(f'{path}: {e}') from None



def analysis_settings(cfg):
    """{source: Settings} from cfg.analysis_file (Analysis Settings); Auto everywhere without the file. SystemExit when it cannot be used."""
    path = cfg.analysis_file
    if not path or not os.path.exists(path): return analysis.defaults()
    try:
        with open(path, 'rb') as fh: return analysis.parse(tomllib.load(fh))
    except tomllib.TOMLDecodeError as e: raise SystemExit(f'{path}: not valid TOML ({e})') from None
    except analysis.AnalysisError as e: raise SystemExit(f'{path}: {e}') from None
