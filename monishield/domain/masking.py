"""Masking of private values before anything leaves the server for an AI model (docs/16-ai.md).

`mask(lines, known_hosts, known_users)` replaces private values with example values of the same shape and returns the lines
as segments, a count per kind and the map back (which never leaves the server). It is used ALWAYS, also for a model on the
site's own server.

How it works:
- detectors run on each whole line and on "decoded views" of it (percent-encoding, JSON escapes, also applied twice), so a value
  written as JSON inside a string or URL-encoded is found; every finding is mapped back to the characters of the original line;
- a value found once is searched again in every line of the request (a user name from `user=` is also replaced in free text);
- overlapping findings become one replacement;
- only then each line is cut at LINE_MAX characters, so that a value cut in half cannot slip through.

Every expression starts at the beginning of its run of characters or has bounded repeats, so the time grows linearly with the line.
Names written in free text are not found; the page says so. Pure: standard library only.
"""
import dataclasses, datetime, ipaddress, re

LINE_MAX = 1000        # characters of a line after masking
INPUT_MAX = 20_000     # characters of a line that are looked at (what the log reader keeps)
CUT_GUARD = 300        # of a line that long the end is dropped: the reader may have cut a value in half
DECODE_ROUNDS = 3

KINDS = ('ip', 'email', 'host', 'mac', 'id', 'phone', 'card', 'user', 'secret', 'value')
# when two findings cover the same characters, the first of these kinds names it
PRIORITY = ('email', 'ip', 'mac', 'card', 'phone', 'user', 'host', 'id', 'value', 'secret')


@dataclasses.dataclass
class Masked:
    lines: list      # one list of segments [text, kind or None] per input line
    counts: dict     # kind -> replaced occurrences
    unmask: dict     # replacement -> original value (stays on the server)

    def text(self, i): return ''.join(t for t, _ in self.lines[i])

    def texts(self): return [self.text(i) for i in range(len(self.lines))]


def unmask_text(text, mapping):
    """Put the originals back into a text a model returned (longest replacement first, whole replacements only)."""
    if not text or not mapping: return text
    rx = '|'.join(re.escape(k) for k in sorted(mapping, key=len, reverse=True))
    return re.sub(rf'(?<![A-Za-z0-9])(?:{rx})(?![A-Za-z0-9])', lambda m: mapping[m[0]], text)


# Decoded views: (text, starts, ends); starts[i] / ends[i] = the characters of the original line behind character i
_ESCAPE = re.compile(r'%([0-9A-Fa-f]{2})|\\u([0-9A-Fa-f]{4})|\\(["\\/nrtbf\'])')
_SIMPLE = {'n': '\n', 'r': '\r', 't': '\t', 'b': ' ', 'f': ' '}


def _decode(view):
    """One round of percent and backslash decoding -> the new view, or None when nothing changed."""
    text, starts, ends = view
    out, s, e, last = [], [], [], 0
    for m in _ESCAPE.finditer(text):
        a, b = m.span()
        out.append(text[last:a]); s += starts[last:a]; e += ends[last:a]
        if m[1]: ch = chr(int(m[1], 16))
        elif m[2]: ch = chr(int(m[2], 16))
        else: ch = _SIMPLE.get(m[3], m[3])
        out.append(ch); s.append(starts[a]); e.append(ends[b - 1])
        last = b
    if not last: return None
    out.append(text[last:]); s += starts[last:]; e += ends[last:]
    return ''.join(out), s, e


def _views(line):
    view = (line, list(range(len(line))), list(range(1, len(line) + 1)))
    out = [view]
    for _ in range(DECODE_ROUNDS):
        view = _decode(view)
        if view is None: break
        out.append(view)
    return out


_HEX_PAIR = re.compile(r'[0-9A-Fa-f]{2}')


# Detectors: each yields (start, end, kind) over one view
_EMAIL = re.compile(r'(?<![\w.%+\-])[\w.%+\-]+@[\w\-]+(?:\.[\w\-]+)*')
_IPV4 = re.compile(r'(?<!\d)(?<!\d\.)(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)(?!\d)(?!\.\d)')
_IPV6 = re.compile(r'(?<![0-9A-Za-z_.])(?=[0-9A-Fa-f]{0,4}:)[0-9A-Fa-f]{0,4}(?::[0-9A-Fa-f]{0,4}){2,8}(?:(?:\.\d{1,3}){3})?(?![0-9A-Za-z_])')
_MAC = re.compile(r'(?<![0-9A-Za-z:\-])(?:[0-9A-Fa-f]{2}([:\-]))(?:[0-9A-Fa-f]{2}\1){4}[0-9A-Fa-f]{2}(?![0-9A-Za-z:\-])|(?<![\w.])(?:[0-9A-Fa-f]{4}\.){2}[0-9A-Fa-f]{4}(?![\w.])')
_UUID = re.compile(r'(?<![0-9A-Za-z])[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}(?![0-9A-Za-z])')
_HEX = re.compile(r'(?<![0-9A-Za-z])[0-9a-fA-F]{12,}(?![0-9A-Za-z])')
_DIGITS = re.compile(r'(?<!\d)\d{5,}(?!\d)')
_JWT = re.compile(r'(?<![A-Za-z0-9_\-])eyJ[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+(?:\.[A-Za-z0-9_\-]*)*')
_KEYLIKE = re.compile(r'(?<![A-Za-z0-9_\-])(?:sk-|sk_|pk_|rk_|ghp_|gho_|ghs_|github_pat_|xox[abposr]-|AKIA|ASIA|AIza|msk_|hf_|gsk_|xai-|glpat-|npm_)[A-Za-z0-9_\-]{6,}')
_BLOB = re.compile(r'(?<![A-Za-z0-9+_\-])[A-Za-z0-9+_\-]{28,}={0,2}')
_SLASH_BLOB = re.compile(r'(?<![A-Za-z0-9+/])[A-Za-z0-9+/]{24,}={1,2}(?![A-Za-z0-9+/=])')
_PEM = re.compile(r'-----BEGIN [A-Z ]{0,40}(?:KEY|CERTIFICATE)-----.*')
_BEARER = re.compile(r'(?<![A-Za-z])(?:[Bb]earer|BEARER|Basic|Token|ApiKey|Digest)[ \t]+([A-Za-z0-9._~+/=\-]{8,})')
_USERINFO = re.compile(r'(?<![A-Za-z0-9+.\-])[A-Za-z][A-Za-z0-9+.\-]{0,20}://([^\s/?#"\'<>]+)@')
_URL_HOST = re.compile(r'(?<![A-Za-z0-9+.\-])[A-Za-z][A-Za-z0-9+.\-]{0,20}://(?:[^\s/?#"\'<>]{0,300}@)?([A-Za-z0-9_\-]+(?:\.[A-Za-z0-9_\-]+)*)')
_QUERY = re.compile(r'[?&#][A-Za-z0-9_.\-\[\]%]{0,80}=([^&\s"\'<>#\\]+)')
_HOME = re.compile(r'(?:/|\\{1,4})(?:home|Users|users)(?:/|\\{1,4})([^/\\\s"\':,;<>|]+)')
_CLF_USER = re.compile(r'^\S+ \S+ ([^\s\[\]"]+) \[\d{1,2}/[A-Za-z]{3}/\d{4}')
_SYSLOG_HOST = re.compile(r'^(?:<\d{1,3}>)?(?:\d (?=\d{4}-))?(?:[A-Z][a-z]{2} [ \d]\d \d\d:\d\d:\d\d|\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+\-]\d\d:?\d\d)?) ([A-Za-z][\w.\-]{1,62})(?= \S)')
_IPHOST = re.compile(r'(?<![\w.\-])ip-\d{1,3}-\d{1,3}-\d{1,3}-\d{1,3}(?![\w\-])')
_DOTTED = re.compile(r'(?<![\w.\-])[\w\-]+(?:\.[\w\-]+)+')
_PHONE = (re.compile(r'(?<![\w+])\+\d[\d \-().]{6,18}\d(?!\w)'),
          re.compile(r'(?<![\w.\-/:])(?:\(\d{2,4}\) ?\d{3,4}[ \-]?\d{3,5}|0\d{1,3}[ \-]\d{3,4}[ \-]\d{3,5}|\d{3}[ \-]\d{3}[ \-]\d{4})(?![\w\-/:])'))
_CARD = re.compile(r'(?<![\w.])\d(?:[ \-]?\d){12,18}(?![\w])')

# key = value, "key": "value", key: value, Header: value, <key>value</key>, --key value
_KEY = re.compile(r'(?<![\w.\-])([A-Za-z_@][\w.\-]{0,80})(?:\\{0,3}["\'])?[ \t]{0,4}(=>|:=|=|:)[ \t]{0,4}')
_QUOTED = re.compile(r'"((?:[^"\\\n]|\\.)*)"|\'((?:[^\'\\\n]|\\.)*)\'')
_ESCAPED_QUOTE = re.compile(r'\\{1,7}["\']')
_BARE = re.compile(r'[^\s&"\'<>]+')
_XML = re.compile(r'<([A-Za-z_][\w.\-]{0,60})>([^<>]{1,500})</\1>')
_FLAG = re.compile(r'(?<![\w\-])--?(?:password|passwd|pwd|token|secret|api-?key|access-?key)(?:[ \t]+|=)(["\']?)([^\s"\']+)\1')
_MYSQL = re.compile(r'(?<![\w])(?:mysql|mariadb)[\w\-]{0,20}[ \t](?:[^\n|;]{0,200}?[ \t])?-p([^\s"\']{2,})')
_PATH_TOKEN = re.compile(r'(?<=/)[A-Za-z0-9_\-]{8,}(?![A-Za-z0-9_\-.])')   # /invite/Ab3xY9kQ
_MORE_NAME = re.compile(r'(?: [A-Z][A-Za-z\'\-]{1,40}(?![\w=:]))' + '{1,3}')   # user=Jane van Doe is cut at the lower case word
_SECRET_WORDS = frozenset('password passwd pwd pass secret token apikey key authorization auth credential credentials creds cookie session '
                          'sessionid sid signature sig otp pin cvv passphrase jwt csrf xsrf'.split())
_SECRET_PARTS = re.compile(r'password|passwd|secret|token|apikey|api_key|api-key|cookie|credential|authorization|session_?id')
_USER_KEY = re.compile(r'(?:[\w.\-]*[._\-])?(?:user|username|user[_\-]?name|userid|user[_\-]?id|login|logon|usr|uid|account|account[_\-]?(?:id|name)|'
                       r'principal|actor|email|e-?mail|mail|customer|customer[_\-]?(?:id|name)|owner|subject|full[_\-]?name|first[_\-]?name|'
                       r'last[_\-]?name|nama)', re.I)
_HOST_KEY = re.compile(r'(?:[\w\-]*[._\-])?(?:host|hostname|host[_\-]name|server|server[_\-]?name|namespace|ns|pod|pod[_\-]?name|node|node[_\-]?name|'
                       r'instance|vhost|domain|upstream|upstream[_\-]?host)', re.I)
_CAMEL = re.compile(r'[A-Z]?[a-z]+|[A-Z]+(?![a-z])|\d+')
_EMPTY = frozenset(['', '-', '--', 'null', 'none', 'nil', 'true', 'false', 'undefined', 'n/a', '***', '****', '*****', '<redacted>', '[redacted]',
                    '(null)', '[]', '{}', '""', "''"])
# users named in free text ("Failed password for root from …", "session opened for user deploy", "User 'jane' locked")
_FREE_USER = (re.compile(r'(?<![\w])(?:[Pp]assword|[Pp]ublickey) for (?:invalid user )?([\w.\-$]{1,64}) from '),
              re.compile(r'(?<![\w])[Ii]nvalid user ([\w.\-$]{1,64})'),
              re.compile(r'(?<![\w])(?:for|by) user[ :]+["\']?([\w.\-$@]{2,64})'),
              re.compile(r'(?<![\w])[Uu]ser[ ]?["\']([^"\'\n]{1,64})["\']'),
              re.compile(r'(?<![\w])(?:login|sign[- ]?in|logged in|authentication) (?:\w+ )?(?:for|as) ["\']?([\w.\-$@]{2,64})', re.I),
              re.compile(r'(?<![\w])[Uu]ser ([\w.\-]{2,64}) (?:successfully )?(?:logged|signed|failed|authenticated)'))
_NOT_A_USER = frozenset('the a an not is was with from for of in on to and or by user users invalid unknown this that request account found id name'.split())

# last label of a dotted name that makes it a host name
_TLD = frozenset('''com net org edu gov mil int info biz name pro mobi asia tel xxx
    io ai app dev cloud tech site online store shop xyz top club blog web page digital systems services solutions company agency media network
    local lan internal corp home intranet localdomain localhost svc cluster private test example invalid arpa
    ac ad ae af ag al am ao aq ar as at au aw ax az ba bb bd be bf bg bh bi bj bm bn bo br bs bt bw by bz ca cc cd cf cg ch ci ck cl cm cn co cr
    cu cv cw cx cy cz de dj dk dm do dz ec ee eg er es et eu fi fj fk fm fo fr ga gb gd ge gf gg gh gi gl gm gn gp gq gr gt gu gw gy hk hm hn hr
    ht hu id ie il im in iq ir is it je jm jo jp ke kg ki km kn kp kr kw ky kz la lb lc li lk lr ls lt lu lv ly ma mc me mg mh mk ml mm mn mo mq
    mr ms mt mu mv mw mx my mz na nc ne nf ng ni nl no np nr nu nz om pa pe pf pg ph pk pm pn pr ps pt pw qa re ro rs ru rw sa sb sc sd se sg
    si sk sl sm sn sr ss st su sv sx sy sz tc td tf tg th tj tk tl tm tn to tr tt tv tw tz ua ug uk us uy uz va vc ve vg vi vn vu wf ws ye yt za zm zw'''.split())
_STRONG = frozenset('com net org local internal lan corp localdomain intranet'.split())
# last label that makes it a file name (checked before the TLDs: some are both)
_FILE = frozenset('''py pyc js mjs cjs jsx ts tsx java class jar war kt scala go rs rb php pl pm c h cc cpp hpp cs swift m sh bash ps1 bat cmd
    exe dll so dylib o a bin log txt out err json jsonl yaml yml toml xml ini cfg conf env properties lock pid sock db sqlite sql csv tsv md rst
    html htm css scss less vue svelte map png jpg jpeg gif svg ico webp bmp pdf doc docx xls xlsx ppt pptx zip gz tar tgz bz2 xz 7z rar iso img
    woff woff2 ttf eot mp3 mp4 avi mov wav pem crt cer key csr der pfx bak tmp old new orig swp service timer socket mount proto wasm dat
    parquet duckdb so1'''.split())
_PACKAGE_ROOTS = frozenset('com org net io id co java javax jakarta kotlin scala android de uk'.split())


def _luhn(digits):
    total = 0
    for i, c in enumerate(reversed(digits)):
        n = int(c) * (2 if i % 2 else 1)
        total += n - 9 if n > 9 else n
    return total % 10 == 0


# what stands before a time: a key such as ts, startTimeUnixNano, created_at, exp, or "audit("
_TIME_BEFORE = re.compile(r'(?:ts|time|timestamp|date|epoch|unix|nanos?|millis|micros|seconds|exp|iat|nbf|since|until|[ds_\-]at|audit)["\'\\]{0,3}[ \t]{0,2}[:=(\[][ \t]{0,2}["\'\\]{0,3}$', re.I)


def _epoch(text, a, b):
    """Epoch seconds, milliseconds, microseconds or nanoseconds of the years 2001-2065, where a time is expected: at the start of the
    line or after a key that names a time. Elsewhere such a number can be an account, a card or a national identity number."""
    digits = text[a:b]
    if len(digits) not in (10, 13, 16, 19) or not digits.isdigit() or not 1_000_000_000 <= int(digits[:10]) < 3_000_000_000: return False
    return (a <= 3 and not any(c.isalnum() for c in text[:a])) or bool(_TIME_BEFORE.search(text[max(0, a - 40):a]))


def _date_number(digits):
    """20260131 or 20260131235959: a date written without separators."""
    if len(digits) not in (8, 14) or not digits.startswith('20'): return False
    try: datetime.datetime.strptime(digits, '%Y%m%d' if len(digits) == 8 else '%Y%m%d%H%M%S')
    except ValueError: return False
    return True


_ID_KEY = re.compile(r'(?:id|ids|no|nr|num|number|account|acct|user|order|customer|phone|msisdn|card|nik|npwp|invoice|ref|trx)["\'\\]{0,3}[ \t]{0,2}[:=#][ \t]{0,2}["\'\\]{0,3}$', re.I)
_PORT_BEFORE = re.compile(r'(?:[A-Za-z0-9\-]\.[A-Za-z0-9\-]+|\]|localhost|(?<![A-Za-z])port[ =:]{1,3}"?)[:]?$', re.I)
_UNIT_AFTER = re.compile(r'(?:(?:ms|s|us|µs|ns|m|h)|[ ]?(?:[KMGT]i?B|B|[kK]b|bytes))(?![A-Za-z0-9])')


def _digit_ids(text):
    for m in _DIGITS.finditer(text):
        a, b = m.span()
        d = m[0]
        before = text[max(0, a - 40):a]
        if before[-1:] in ('.', ',') and before[-2:-1].isdigit(): continue   # a fraction: 0.123456, 12:00:00,123456
        if text[b:b + 1] == '.' and text[b + 1:b + 2].isdigit() and not _epoch(text, a, b): pass   # the whole part of a decimal is looked at like any number
        if _UNIT_AFTER.match(text, b): continue                           # 12345ms, 51200KB
        if len(d) == 5 and int(d) <= 65535:
            if before[-1:] == ':' and _PORT_BEFORE.search(before[:-1]): continue     # 10.0.0.1:54321
            if re.search(r'(?<![A-Za-z])port[ =:"\']{1,4}$', before, re.I): continue
        if _epoch(text, a, b) or (_date_number(d) and not _ID_KEY.search(before)): continue
        if len(d) == 6 and re.search(r'\d{8}T$', before): continue        # 20260101T120000
        yield a, b, 'id'


def _hex_ids(text):
    for m in _HEX.finditer(text):
        v = m[0]
        if any(c.isdigit() for c in v) and any(c.isalpha() for c in v): yield m.start(), m.end(), 'id'


def _blobs(text):
    for m in _BLOB.finditer(text):
        v = m[0]
        if any(c.isdigit() for c in v) and any(c.islower() for c in v) and any(c.isupper() for c in v): yield m.start(), m.end(), 'secret'
    for m in _SLASH_BLOB.finditer(text):
        v = m[0]
        if any(c.isdigit() for c in v) or '+' in v: yield m.start(), m.end(), 'secret'


def _ips(text):
    for m in _IPV4.finditer(text): yield m.start(), m.end(), 'ip'
    for m in _IPV6.finditer(text):
        v = m[0]
        for cut in (v, v[:-1] if v.endswith(':') and not v.endswith('::') else '', v[1:] if v.startswith(':') and not v.startswith('::') else ''):
            if not cut or not any(c not in ':.' for c in cut): continue
            try: ipaddress.IPv6Address(cut)
            except ValueError: continue
            a = m.start() + v.find(cut)
            b = a + len(cut)
            if zone := re.compile(r'%[A-Za-z0-9]{1,15}').match(text, b): b = zone.end()
            yield a, b, 'ip'
            break


def _phones_cards(text):
    for rx in _PHONE:
        for m in rx.finditer(text):
            digits = re.sub(r'\D', '', m[0])
            if 7 <= len(digits) <= 15 and not re.match(r'\d{4}-\d\d-\d\d', m[0]): yield m.start(), m.end(), 'phone'
    for m in _CARD.finditer(text):
        digits = re.sub(r'\D', '', m[0])
        if not _epoch(text, m.start(), m.end()) and not _date_number(digits) and digits[0] in '23456' and _luhn(digits): yield m.start(), m.end(), 'card'


def _secret_key(key):
    words = {w.lower() for w in _CAMEL.findall(key)}
    return bool(words & _SECRET_WORDS) or bool(_SECRET_PARTS.search(key.lower()))


def _value_span(text, at, rest_of_line=False):
    """The value that starts at `at` -> (start, end) of it without quotes, or None."""
    if e := _ESCAPED_QUOTE.match(text, at):   # \"value\" inside a string: it ends at the same escaped quote
        b = text.find(e[0], e.end())
        if b < 0: b = len(text)
        return (e.end(), b) if b > e.end() else None
    if q := _QUOTED.match(text, at):
        a, b = q.span(1 if q[1] is not None else 2)
        return (a, b) if b > a else None
    if text[at:at + 1] in ('"', "'", '\\'):   # a quote that never closes: the rest of the line
        a = at
        while text[a:a + 1] in ('\\', '"', "'"): a += 1
        return (a, len(text)) if len(text) > a else None
    if rest_of_line:
        end = len(text)
        for stop in ('"', '\n'):
            i = text.find(stop, at)
            if 0 <= i < end: end = i
        return (at, end) if end > at else None
    m = _BARE.match(text, at)
    if not m: return None
    a, b = m.span()
    while b > a and text[b - 1] in ',;)}]|': b -= 1
    if text[a:a + 1] in '{[(' or b <= a: return None   # an object or list: its own keys are looked at
    return a, b


def _keyed(text):
    """Values named by their key: passwords, tokens, cookies, user names, host names."""
    covered = 0   # up to where a value was already taken: a key inside it adds nothing (and would cost quadratic time)
    for m in _KEY.finditer(text):
        if m.start() < covered: continue
        key, sep, at = m[1], m[2], m.end()
        name = key.lstrip('@')
        secret = _secret_key(name)
        user = bool(_USER_KEY.fullmatch(name))
        host = not user and not secret and bool(_HOST_KEY.fullmatch(name))
        if not (secret or user or host): continue
        header = sep == ':' and name.lower() in ('cookie', 'set-cookie') and text[at:at + 1] not in ('"', "'", '\\')
        span = _value_span(text, at, rest_of_line=header)
        if not span: continue
        a, b = span
        value = text[a:b]
        if value.lower() in _EMPTY: continue
        if secret and not header and value.lower() in ('bearer', 'basic', 'token', 'digest', 'apikey'):
            span = _value_span(text, len(text) - len(text[b:].lstrip(' \t')))
            if span:
                covered = span[1]
                yield span[0], span[1], 'secret'
            continue
        if user and value[:1].isupper() and text[a - 1:a] not in ('"', "'") and (more := _MORE_NAME.match(text, b)): b = more.end()
        covered = b
        if user: yield a, b, 'user'
        elif secret: yield a, b, 'secret'
        elif not value.replace('.', '').isdigit() and len(value) >= 2 and re.fullmatch(r'[A-Za-z0-9_][\w.\-]*', value) and value.lower() != 'localhost':
            yield a, b, 'host'
    for m in _XML.finditer(text):
        if m[2].strip().lower() in _EMPTY: continue
        if _secret_key(m[1]): yield m.start(2), m.end(2), 'secret'
        elif _USER_KEY.fullmatch(m[1]): yield m.start(2), m.end(2), 'user'
    for m in _FLAG.finditer(text): yield m.start(2), m.end(2), 'secret'


def _host_name(name):
    """Does a dotted name look like a host name? When unsure: yes."""
    labels = name.split('.')
    last = labels[-1]
    low = last.lower()
    if not last[:1].isalpha() or len(last) < 2: return False            # versions, numbers
    if low in _FILE: return False                                       # app.py, error.log
    if last[:1].isupper() and not last.isupper(): return False          # com.example.OrderService
    if len(labels) > 2 and len(labels[0]) == 1 and len(labels[1]) == 1: return False   # o.s.web.servlet
    if labels[0].lower() in _PACKAGE_ROOTS and low not in _STRONG and len(labels) > 2: return False   # org.springframework.web
    if low in _TLD: return True
    return len(labels) > 2 and any(c.isdigit() or c == '-' for label in labels[:-1] for c in label)


def _hosts(text):
    for m in _DOTTED.finditer(text):
        if not _host_name(m[0]): continue
        after = text[m.end():m.end() + 6]
        before = text[m.start() - 1:m.start()]
        if before in ('"', "'") and re.match(r'\\{0,3}["\'][ \t]{0,2}:', after): continue   # a JSON key: "user.id":
        if after.startswith('='): continue                                                   # log.level=info
        yield m.start(), m.end(), 'host'
    for m in _URL_HOST.finditer(text):
        h = m[1]
        if h.lower() != 'localhost' and not h.replace('.', '').isdigit(): yield m.start(1), m.end(1), 'host'
    for m in _IPHOST.finditer(text): yield m.start(), m.end(), 'host'
    if m := _SYSLOG_HOST.match(text):
        if m[1].lower() != 'localhost' and m[1].upper() not in ('ERROR', 'WARN', 'WARNING', 'INFO', 'DEBUG', 'TRACE', 'FATAL'): yield m.start(1), m.end(1), 'host'


def _find(text):
    for m in _EMAIL.finditer(text): yield m.start(), m.end(), 'email'
    yield from _ips(text)
    for m in _MAC.finditer(text): yield m.start(), m.end(), 'mac'
    for m in _UUID.finditer(text): yield m.start(), m.end(), 'id'
    yield from _hex_ids(text)
    yield from _digit_ids(text)
    yield from _phones_cards(text)
    for rx in (_JWT, _KEYLIKE, _PEM):
        for m in rx.finditer(text): yield m.start(), m.end(), 'secret'
    yield from _blobs(text)
    for m in _PATH_TOKEN.finditer(text):
        v = m[0]
        if any(c.isdigit() for c in v) and any(c.islower() for c in v) and any(c.isupper() for c in v): yield m.start(), m.end(), 'id'
    for m in _MYSQL.finditer(text): yield m.start(1), m.end(1), 'secret'
    for m in _BEARER.finditer(text): yield m.start(1), m.end(1), 'secret'
    for m in _USERINFO.finditer(text): yield m.start(1), m.end(1), 'secret'
    for m in _QUERY.finditer(text):
        if m[1].lower() not in _EMPTY: yield m.start(1), m.end(1), 'value'
    for m in _HOME.finditer(text): yield m.start(1), m.end(1), 'user'
    if (m := _CLF_USER.match(text)) and m[1] != '-': yield m.start(1), m.end(1), 'user'
    for rx in _FREE_USER:
        for m in rx.finditer(text):
            v = m[1].rstrip('.')
            if v and v.lower() not in _NOT_A_USER and v.lower() not in _EMPTY: yield m.start(1), m.start(1) + len(v), 'user'
    yield from _keyed(text)
    yield from _hosts(text)


# Replacements: the same shape, never the original
def _digits(n, length):
    """The n-th number with `length` digits: 10001, 10002, …"""
    if length == 1: return str(n % 10)
    s = str(n)   # no int() of a long run of digits: Python limits it
    return '1' + s.zfill(length - 1) if len(s) < length else s[-length:]


def _doc_ip(n):
    for block in ('192.0.2', '198.51.100', '203.0.113'):
        if n <= 254: return f'{block}.{n}'
        n -= 254
    return f'233.252.0.{(n - 1) % 254 + 1}'


class _Names:
    """Gives every distinct value its replacement."""
    def __init__(self, originals):
        self.by_value, self.unmask, self.counters, self.originals = {}, {}, {}, originals

    def _next(self, what):
        self.counters[what] = self.counters.get(what, 0) + 1
        return self.counters[what]

    def _make(self, kind, value):
        if kind == 'email': return f'user{self._next("email")}@example.com'
        if kind == 'ip':
            if ':' in value: return f'2001:db8::{self._next("ip6"):x}'
            return _doc_ip(self._next('ip4'))
        if kind == 'mac':
            sep = next((c for c in value if c in ':-.'), ':')
            n = self._next('mac')
            hexa = f'00005e0053{n % 256:02x}'
            if sep == '.': return '.'.join(hexa[i:i + 4] for i in (0, 4, 8))
            return sep.join(hexa[i:i + 2] for i in range(0, 12, 2))
        if kind == 'host': return f'host{self._next("host")}' + ('.example.com' if '.' in value else '')
        if kind == 'user': return f'user{self._next("user")}'
        if kind == 'id':
            if value.isdigit(): return _digits(self._next('digits'), len(value))
            n = self._next('hex')
            if _UUID.fullmatch(value): new = f'00000000-0000-4000-8000-{n:012x}'
            else: new = ('a' * len(value) + f'{n:x}')[-len(value):]
            return new.upper() if value.isupper() else new
        if kind in ('phone', 'card'):
            digits = iter(_digits(self._next(kind), max(2, sum(c.isdigit() for c in value))))
            return ''.join(next(digits) if c.isdigit() else c for c in value)
        if kind == 'value':
            if value.isdigit(): return _digits(self._next('digits'), len(value))
            return f'value{self._next("value")}'
        if value.startswith('eyJ') and value.count('.') >= 1:
            n = self._next('jwt')
            return f'eyJtoken{n}.payload{n}.signature{n}'
        return f'secret{self._next("secret")}'

    def get(self, kind, value):
        key = value.lower() if kind in ('email', 'host', 'mac', 'ip') else value
        if key in self.by_value: return self.by_value[key]
        new = self._make(kind, value)
        while new.lower() in self.originals or new in self.unmask: new = self._make(kind, value)
        self.by_value[key] = new
        self.unmask[new] = value
        return new


def _sweepable(kind, value):
    """May a value found in one place be searched in every line? Not the short or ordinary ones."""
    low = value.lower()
    if low in _EMPTY or low in _NOT_A_USER or len(value) > 300: return False
    if kind == 'value': return len(value) >= 5 and not (value.isalpha() and value.islower())
    if kind in ('user', 'host'): return len(value) >= 3 and not value.isdigit()
    if value.isdigit() and kind == 'id': return False   # the digit detector sees them wherever they are not part of a time
    if kind == 'secret': return len(value) >= 4
    return len(value) >= 4


def _merge(spans):
    """Overlapping findings -> one each: [(start, end, kind)], sorted."""
    out = []
    for a, b, kind in sorted(spans, key=lambda s: (s[0], -s[1], PRIORITY.index(s[2]))):
        if out and a < out[-1][1]:
            x, y, k = out[-1]
            if b <= y:   # inside the one before: equal spans keep the more specific kind
                if (a, b) == (x, y) and PRIORITY.index(kind) < PRIORITY.index(k): out[-1] = (x, y, kind)
                continue
            out[-1] = (x, b, 'secret')
            continue
        out.append((a, b, kind))
    return out


def mask(lines, known_hosts=(), known_users=()):
    """Lines of text -> Masked. `known_hosts` and `known_users` are names the site knows (namespaces, collector hosts, users
    of the logs): they are replaced wherever they stand."""
    inputs = []
    for line in lines:
        line = str(line)
        if len(line) >= INPUT_MAX: line = line[:INPUT_MAX - CUT_GUARD]
        inputs.append(line)
    views = [_views(line) for line in inputs]
    found, values = [], {}   # per line: spans of the original; decoded value -> kind
    for line, vs in zip(inputs, views):
        spans = []
        for text, starts, ends in vs:
            for a, b, kind in _find(text):
                if b <= a: continue
                x, y, value = starts[a], ends[b - 1], text[a:b]
                if x and line[x - 1] == '%' and _HEX_PAIR.match(line, x):   # the code of a percent escape is not part of the value
                    x, value = x + 2, value[2:]
                    if y <= x: continue
                spans.append((x, y, kind))
                if text[max(0, a - 1):a].isalnum() or text[b:b + 1].isalnum(): continue   # a part of a word is not searched elsewhere
                if _sweepable(kind, value) and (value not in values or PRIORITY.index(kind) < PRIORITY.index(values[value])): values[value] = kind
        found.append(spans)
    for name, kind in [(h, 'host') for h in known_hosts] + [(u, 'user') for u in known_users]:
        name = str(name or '')
        if len(name) >= 3 and name.lower() not in _EMPTY | {'default', 'localhost', 'kube-system'} and not name.isdigit(): values[name] = kind
    if values:   # every other place of a value that was found
        lower = {v.lower(): k for v, k in values.items()}
        rx = re.compile(r'(?<![A-Za-z0-9])(?:' + '|'.join(re.escape(v) for v in sorted(values, key=len, reverse=True)) + r')(?![A-Za-z0-9])', re.I)
        for spans, vs in zip(found, views):
            for text, starts, ends in vs:
                for m in rx.finditer(text):
                    kind = values.get(m[0]) or lower.get(m[0].lower())
                    if kind: spans.append((starts[m.start()], ends[m.end() - 1], kind))

    def decoded(raw):
        for _ in range(DECODE_ROUNDS):
            view = _decode((raw, [0] * len(raw), [0] * len(raw)))
            if view is None: break
            raw = view[0]
        return raw

    merged = [_merge(s) for s in found]
    originals = {decoded(line[a:b]).lower() for line, spans in zip(inputs, merged) for a, b, _ in spans}
    names, out, counts = _Names(originals), [], {}
    for line, spans in zip(inputs, merged):
        segments, at, room = [], 0, LINE_MAX

        def put(text, kind):
            nonlocal room
            if room <= 0 or not text: return False
            if kind and len(text) > room: room = 0; return False
            segments.append([text[:room], kind])
            room -= len(text[:room])
            return True

        for a, b, kind in spans:
            put(line[at:a], None)
            if put(names.get(kind, decoded(line[a:b])), kind): counts[kind] = counts.get(kind, 0) + 1
            at = b
        put(line[at:], None)
        out.append(segments)
    return Masked(out, counts, names.unmask)
