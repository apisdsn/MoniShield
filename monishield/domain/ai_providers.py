"""The AI providers an admin can connect (docs/16-ai.md): where each one answers, which of the two API forms it speaks and how one
signs in. No model lists: they come from the provider. Pure: standard library only.

Adding a provider = one line in CATALOG, with a base URL confirmed in the provider's own documentation or code."""
import dataclasses, re

APIS = ('openai', 'claude')
LOCATIONS = ('cloud', 'own')
PLACEHOLDER = re.compile(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?')   # a value put into a base URL: a name, nothing that changes the host


@dataclasses.dataclass(frozen=True)
class Provider:
    id: str
    name: str
    api: str                    # 'openai' | 'claude'
    base_url: str               # '' = the admin enters it
    location: str = 'cloud'     # 'cloud' | 'own'
    sign_in: str = 'key'        # 'key' | 'key+account' | 'none_or_key'
    logo: str = ''
    placeholders: tuple = ()    # names written {name} in base_url
    flags: tuple = ()           # 'max_completion_tokens', 'api_key_header', 'check_key', 'custom'
    example_url: str = ''       # what an own server's address looks like

    def public(self):
        d = dataclasses.asdict(self)
        d['placeholders'], d['flags'] = list(self.placeholders), list(self.flags)
        return d


def _p(pid, name, url, api='openai', **kw): return Provider(pid, name, api, url, logo=kw.pop('logo', pid), **kw)


def _own(pid, name, port): return Provider(pid, name, 'openai', '', 'own', 'none_or_key', pid, example_url=f'http://ai-server:{port}/v1')


CATALOG = (
    _p('claude', 'Claude', 'https://api.anthropic.com', 'claude'),
    _p('openai', 'OpenAI', 'https://api.openai.com/v1', flags=('max_completion_tokens',)),
    _p('gemini', 'Gemini', 'https://generativelanguage.googleapis.com/v1beta/openai'),
    _p('mistral', 'Mistral', 'https://api.mistral.ai/v1'),
    _p('deepseek', 'DeepSeek', 'https://api.deepseek.com'),
    _p('xai', 'xAI', 'https://api.x.ai/v1'),
    _p('meta', 'Meta', 'https://api.meta.ai/v1'),
    _p('groq', 'Groq', 'https://api.groq.com/openai/v1'),
    _p('openrouter', 'OpenRouter', 'https://openrouter.ai/api/v1', sign_in='key+account', flags=('check_key',)),
    _p('azure', 'Azure OpenAI', 'https://{resource}.openai.azure.com/openai/v1', placeholders=('resource',), flags=('max_completion_tokens', 'api_key_header')),
    _p('bedrock', 'AWS Bedrock', 'https://bedrock-mantle.{region}.api.aws/v1', placeholders=('region',), logo='aws'),
    _p('qwen', 'Qwen', 'https://dashscope-intl.aliyuncs.com/compatible-mode/v1'),
    _p('kimi', 'Kimi', 'https://api.moonshot.ai/v1'),
    _p('glm', 'GLM', 'https://api.z.ai/api/paas/v4'),
    _p('minimax', 'MiniMax', 'https://api.minimax.io/v1'),
    _p('cohere', 'Cohere', 'https://api.cohere.ai/compatibility/v1'),
    _p('perplexity', 'Perplexity', 'https://api.perplexity.ai'),
    _p('together', 'Together AI', 'https://api.together.ai/v1'),
    _p('fireworks', 'Fireworks AI', 'https://api.fireworks.ai/inference/v1'),
    _p('cerebras', 'Cerebras', 'https://api.cerebras.ai/v1'),
    _p('nvidia', 'NVIDIA NIM', 'https://integrate.api.nvidia.com/v1'),
    _p('huggingface', 'Hugging Face', 'https://router.huggingface.co/v1'),
    _p('vercel', 'Vercel AI Gateway', 'https://ai-gateway.vercel.sh/v1'),
    _p('cloudflare', 'Cloudflare', 'https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/v1', placeholders=('account_id',)),
    _p('ollama-cloud', 'Ollama Cloud', 'https://ollama.com/v1', logo='ollama'),
    _p('sambanova', 'SambaNova', 'https://api.sambanova.ai/v1'),
    _p('siliconflow', 'SiliconFlow', 'https://api.siliconflow.com/v1'),
    _p('nebius', 'Nebius', 'https://api.tokenfactory.nebius.com/v1'),
    _p('hyperbolic', 'Hyperbolic', 'https://api.hyperbolic.xyz/v1'),
    _p('volcengine', 'Volcengine Ark', 'https://ark.cn-beijing.volces.com/api/v3'),
    _p('xiaomi', 'Xiaomi MiMo', 'https://api.xiaomimimo.com/v1'),
    _p('tencent', 'Tencent Cloud', 'https://tokenhub-intl.tencentcloudmaas.com/v1'),
    _p('qianfan', 'Baidu Qianfan', 'https://qianfan.baidubce.com/v2'),
    _p('sensenova', 'SenseNova', 'https://token.sensenova.cn/v1'),
    _p('upstage', 'Upstage', 'https://api.upstage.ai/v1'),
    _p('novita', 'Novita AI', 'https://api.novita.ai/v3/openai'),
    _p('chutes', 'Chutes', 'https://llm.chutes.ai/v1'),
    _p('featherless', 'Featherless', 'https://api.featherless.ai/v1'),
    _p('venice', 'Venice AI', 'https://api.venice.ai/api/v1'),
    _p('baseten', 'Baseten', 'https://inference.baseten.co/v1'),
    _p('friendli', 'FriendliAI', 'https://api.friendli.ai/serverless/v1'),
    _p('nous', 'Nous Research', 'https://inference-api.nousresearch.com/v1'),
    _own('ollama', 'Ollama', 11434),
    _own('vllm', 'vLLM', 8000),
    _own('lmstudio', 'LM Studio', 1234),
    _own('xinference', 'Xinference', 9997),
    Provider('custom-openai', 'OpenAI-Compatible', 'openai', '', 'cloud', 'none_or_key', 'custom', flags=('custom',)),
    Provider('custom-claude', 'Claude-Compatible', 'claude', '', 'cloud', 'none_or_key', 'custom', flags=('custom',)),
)
BY_ID = {p.id: p for p in CATALOG}


def get(pid): return BY_ID.get(pid)


def fill(provider, params):
    """The base URL of a provider with its placeholders filled -> text. ValueError names the placeholder that is wrong."""
    url = provider.base_url
    for name in provider.placeholders:
        value = (params or {}).get(name)
        if not isinstance(value, str) or not PLACEHOLDER.fullmatch(value): raise ValueError(name)
        url = url.replace('{' + name + '}', value.lower() if name != 'account_id' else value)
    return url
