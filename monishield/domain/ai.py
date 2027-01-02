"""Rules of the AI features (docs/16-ai.md): reasons a request fails, what an admin may set for a model, limits and cost, and the
shape of an answer. MoniShield calculates, a model only proposes: its answer is data that is checked here and in the callers.
Pure: standard library only."""
import json, re

from monishield.domain.errors import Fail

TASKS = ('suggest',)                  # the tasks a first and a backup model are chosen for ('test' is only counted)
THINKING = ('auto', 'low', 'medium', 'high')
STALE_MINUTES = 10                    # a request still 'started' after this counts as failed
DEFAULT_SETTINGS = dict(on=True, tasks=dict(suggest=dict(first=None, backup=None)), per_day=50, per_user=20, budget=20.0)
TIMEOUT = (5, 300, 60)                # lowest, highest, default (seconds)
MAX_ANSWER = (256, 64000)
DEFAULT_ANSWER = dict(openai=4000, claude=16000)   # Claude: thinking counts towards the answer
MAX_EXTRA_LINES = 20

# why a request to a provider failed -> the sentence shown (the provider's own text is never kept: it can hold keys or log lines)
REASONS = {
    'timeout': 'The provider did not answer in time.',
    'refused': 'The provider refused the connection.',
    'dns': 'The address of the provider was not found.',
    'unreachable': 'The provider cannot be reached.',
    'tls': 'The certificate of the provider is not valid.',
    'blocked': 'The address is not allowed: a cloud provider needs https and a public address, and redirects are not followed.',
    'key_refused': 'The provider refused the API key.',
    'not_found': 'The model or the address was not found.',
    'busy': 'The provider is busy or a rate limit was reached. Try again later.',
    'no_credit': 'The account of the provider has no credit.',
    'provider_error': 'The provider reported an error of its own.',
    'bad_request': 'The provider did not accept the request. Check the model settings.',
    'bad_answer': 'The model gave an answer that cannot be read.',
    'cut_off': 'The answer was cut off. Raise the longest answer of the model.',
    'declined': 'The model declined to answer.',
    'too_large': 'The answer of the provider is too large.',
    'slow_pattern': 'The suggested pattern takes too long on your lines, so it was not used.',
    'error': 'The request failed.',
}


class AiError(Exception):
    """A request to a provider that ends with a reason code; tokens the provider counted are kept for the usage."""
    def __init__(self, reason, tokens_in=0, tokens_out=0):
        super().__init__(reason)
        self.reason, self.tokens_in, self.tokens_out = reason, tokens_in, tokens_out


def failed(reason, status=424): return Fail(f'ai_{reason}', REASONS.get(reason, REASONS['error']), status)


def _bad(message, code='invalid_model'): raise Fail(code, message, 400)


def _whole(value, low, high, message, optional=False, code='invalid_model'):
    if value is None and optional: return None
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high: _bad(message, code)
    return value


def _price(value, message):
    if value is None: return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 10000: _bad(message)
    return float(value)


# Extra parameters and custom headers
_NAME = re.compile(r'[A-Za-z][A-Za-z0-9_\-]{0,59}')
_FORBIDDEN_PARAMS = frozenset('model messages system stream authorization x-api-key api-key host content-length'.split())
_FORBIDDEN_HEADERS = _FORBIDDEN_PARAMS | frozenset('content-type transfer-encoding connection user-agent cookie accept accept-encoding expect upgrade '
                                                   'te trailer proxy-authorization anthropic-version'.split())


def extra_params(text):
    """Lines of `name = value` -> {name: string, number or boolean}."""
    if not isinstance(text, str) or len(text) > 2000: _bad('The extra parameters are at most 2000 characters.')
    out = {}
    for line in (x.strip() for x in text.splitlines()):
        if not line: continue
        name, sep, value = (x.strip() for x in line.partition('='))
        if not sep or not _NAME.fullmatch(name) or not value: _bad('Write one extra parameter per line: name = value.')
        if name.lower() in _FORBIDDEN_PARAMS: _bad(f'The parameter {name} cannot be set here.')
        if value.lower() in ('true', 'false'): out[name] = value.lower() == 'true'
        elif re.fullmatch(r'-?\d{1,15}', value): out[name] = int(value)
        elif re.fullmatch(r'-?\d{1,15}\.\d{1,15}', value): out[name] = float(value)
        else: out[name] = value[1:-1] if len(value) > 1 and value[0] == value[-1] and value[0] in '"\'' else value
        if len(out) > MAX_EXTRA_LINES: _bad(f'At most {MAX_EXTRA_LINES} extra parameters.')
    return out


def custom_headers(headers):
    """{name: value} of headers an admin adds to every request to one provider."""
    if not isinstance(headers, dict) or len(headers) > 10: _bad('At most 10 headers.', 'invalid_provider')
    out = {}
    for name, value in headers.items():
        if not isinstance(name, str) or not _NAME.fullmatch(name) or name.lower() in _FORBIDDEN_HEADERS: _bad('This header cannot be set.', 'invalid_provider')
        if not isinstance(value, str) or not 0 < len(value) <= 1000 or not all(32 <= ord(c) < 127 for c in value):
            _bad('A header value is 1-1000 printable characters.', 'invalid_provider')
        out[name] = value
    return out


def check_key(key):
    if not isinstance(key, str) or not 4 <= len(key) <= 500 or not all(33 <= ord(c) < 127 for c in key):
        _bad('The API key is 4-500 characters without spaces.', 'invalid_key')
    return key


def model_settings(body, api):
    """What an admin sets for one model -> the stored fields."""
    name = body.get('name')
    if not isinstance(name, str) or not 0 < len(name.strip()) <= 60 or not name.strip().isprintable(): _bad('The name is 1-60 characters.')
    model_id = body.get('model_id')
    if not isinstance(model_id, str) or not re.fullmatch(r'[^\s\x00-\x1f]{1,200}', model_id): _bad('The model ID is 1-200 characters without spaces.')
    thinking = body.get('thinking') or 'auto'
    if thinking not in THINKING: _bad('Thinking is auto, low, medium or high.')
    extra = body.get('extra') or ''
    extra_params(extra)
    timeout = body.get('timeout_s')
    answer = body.get('max_answer')
    return dict(name=name.strip(), model_id=model_id,
                per_day=_whole(body.get('per_day'), 1, 100000, 'Requests per day is 1 or more.', optional=True),
                timeout_s=_whole(TIMEOUT[2] if timeout is None else timeout, TIMEOUT[0], TIMEOUT[1], 'The timeout is 5-300 seconds.'),
                max_answer=_whole(DEFAULT_ANSWER[api] if answer is None else answer, *MAX_ANSWER, 'The longest answer is 256-64000 tokens.'),
                price_in=_price(body.get('price_in'), 'A price is 0 or more.'), price_out=_price(body.get('price_out'), 'A price is 0 or more.'),
                thinking=thinking, extra=extra)


def settings_from(body, model_ids):
    """The settings of the page (on/off, models of each task, limits) -> stored form. `model_ids` = models in use."""
    if not isinstance(body.get('on'), bool): _bad('on is true or false.', 'invalid_settings')
    tasks = {}
    for task in TASKS:
        t = (body.get('tasks') or {}).get(task) or {}
        first, backup = t.get('first'), t.get('backup')
        for m in (first, backup):
            if m is not None and (isinstance(m, bool) or m not in model_ids): _bad('Choose a model that is in use.', 'invalid_settings')
        if backup is not None and (first is None or backup == first): _bad('The backup model must differ from the first model.', 'invalid_settings')
        tasks[task] = dict(first=first, backup=backup)
    budget = body.get('budget')
    if budget is not None and (isinstance(budget, bool) or not isinstance(budget, (int, float)) or not 0 < budget <= 100000):
        _bad('The monthly budget is more than 0, or empty for none.', 'invalid_settings')
    return dict(on=body['on'], tasks=tasks,
                per_day=_whole(body.get('per_day'), 1, 100000, 'Requests per day is 1 or more.', code='invalid_settings'),
                per_user=_whole(body.get('per_user'), 1, 100000, 'Requests per user per day is 1 or more.', code='invalid_settings'),
                budget=None if budget is None else float(budget))


def cost(tokens_in, tokens_out, price_in, price_out):
    """USD of one request, or None when the model has no price."""
    if price_in is None and price_out is None: return None
    return (tokens_in * (price_in or 0) + tokens_out * (price_out or 0)) / 1_000_000


# Answers
_FENCE = re.compile(r'```(?:json)?[ \t]*\n(.*?)\n?[ \t]*```', re.S | re.I)


def _no_constant(_): raise ValueError('not JSON')


def read_json_object(text):
    """The JSON object of a model's answer, also out of a ```json fence -> dict or None."""
    if not isinstance(text, str) or len(text) > 500_000: return None
    for part in [text] + [m[1] for m in _FENCE.finditer(text)][:3]:
        try: value = json.loads(part.strip(), parse_constant=_no_constant)
        except (ValueError, RecursionError): continue
        if isinstance(value, dict): return value
    return None


def conforms(value, schema):
    """Does a value have the shape of a (small) JSON schema: type, enum, properties, required, additionalProperties, items?"""
    types = schema.get('type')
    if types is not None:
        types = [types] if isinstance(types, str) else types
        checks = dict(object=dict, array=list, string=str, integer=int, number=(int, float), boolean=bool, null=type(None))
        if not any(isinstance(value, checks[t]) and not (t in ('integer', 'number') and isinstance(value, bool)) for t in types): return False
    if 'enum' in schema and value not in schema['enum']: return False
    if isinstance(value, dict) and 'properties' in schema:
        if any(k not in value for k in schema.get('required', ())): return False
        if schema.get('additionalProperties') is False and any(k not in schema['properties'] for k in value): return False
        return all(conforms(v, schema['properties'][k]) for k, v in value.items() if k in schema['properties'])
    if isinstance(value, list) and 'items' in schema: return all(conforms(v, schema['items']) for v in value)
    return True


def obj(**properties):
    """A strict object schema: every key required, no other keys (both API forms ask for this)."""
    return dict(type='object', properties=properties, required=list(properties), additionalProperties=False)
