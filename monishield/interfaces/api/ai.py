"""AI Models (admin only, docs/16-ai.md). The work is in monishield/application/ai_service.py.
  POST /api/v1/admin/ai/list                  settings, providers, models, usage of this month
  POST /api/v1/admin/ai/providers/connect     {catalog | provider_id, key, name, base_url, params, location, provider_name, headers}
  POST /api/v1/admin/ai/providers/update      {provider_id, name, base_url, params, location, headers, key}
  POST /api/v1/admin/ai/providers/remove      {provider_id}
  POST /api/v1/admin/ai/providers/models      {provider_id, refresh}
  POST /api/v1/admin/ai/providers/test-all    {group: account | key | own | null}
  POST /api/v1/admin/ai/sign-in/start         {catalog}
  POST /api/v1/admin/ai/sign-in/finish        {address, name}
  POST /api/v1/admin/ai/connections/test      {id}   (and /first, /remove)
  POST /api/v1/admin/ai/models/add            {provider_id, model_id, name, …}
  POST /api/v1/admin/ai/models/update         {id, …}   (and /test, /remove with {id})
  PUT  /api/v1/admin/ai/settings              {on, tasks, per_day, per_user, budget}
  POST /api/v1/admin/ai/usage                 {month}
Keys are only accepted in a request body and never returned; every read is a POST so that nothing stands in a URL."""
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from .common import ApiError, client_ip, require_admin

router = APIRouter(prefix='/api/v1/admin/ai')
OUTGOING_PER_MINUTE = 30


def _ai(request): return request.app.state.ai


def outgoing(request, admin):
    """Requests that make MoniShield call a provider are limited per admin."""
    if not request.app.state.ai_rates.hit(admin['user_id'], OUTGOING_PER_MINUTE):
        raise ApiError(429, 'too_many_requests', 'Too many AI requests. Wait a minute.', {'Retry-After': '60'})


@router.post('/list')
def overview(request: Request, admin=Depends(require_admin)): return _ai(request).overview(admin)


Text = Field(None, max_length=300)


class ConnectBody(BaseModel):
    catalog: str | None = Field(None, max_length=24)
    provider_id: int | None = None
    key: str | None = Field(None, max_length=500)
    name: str | None = Field(None, max_length=60)
    base_url: str | None = Text
    params: dict[str, str] | None = Field(None, max_length=3)
    location: str | None = Field(None, max_length=8)
    provider_name: str | None = Field(None, max_length=60)
    headers: dict[str, str] | None = Field(None, max_length=10)


@router.post('/providers/connect')
def connect(body: ConnectBody, request: Request, admin=Depends(require_admin)):
    outgoing(request, admin)
    return _ai(request).connect(body.model_dump(), admin, client_ip(request))


class UpdateProviderBody(BaseModel):
    provider_id: int
    name: str | None = Field(None, max_length=60)
    base_url: str | None = Text
    params: dict[str, str] | None = Field(None, max_length=3)
    location: str | None = Field(None, max_length=8)
    headers: dict[str, str] | None = Field(None, max_length=10)
    key: str | None = Field(None, max_length=500)


@router.post('/providers/update')
def update_provider(body: UpdateProviderBody, request: Request, admin=Depends(require_admin)):
    outgoing(request, admin)
    return _ai(request).update_provider(body.model_dump(), admin, client_ip(request))


class ProviderBody(BaseModel):
    provider_id: int


@router.post('/providers/remove')
def remove_provider(body: ProviderBody, request: Request, admin=Depends(require_admin)):
    _ai(request).remove_provider(body.provider_id, admin, client_ip(request))
    return _ai(request).overview(admin)


class ProviderModelsBody(ProviderBody):
    refresh: bool = False


@router.post('/providers/models')
def provider_models(body: ProviderModelsBody, request: Request, admin=Depends(require_admin)):
    if body.refresh: outgoing(request, admin)
    return _ai(request).provider_models(body.provider_id, body.refresh, admin)


class GroupBody(BaseModel):
    group: str | None = Field(None, max_length=8)


@router.post('/providers/test-all')
def test_all(body: GroupBody, request: Request, admin=Depends(require_admin)):
    outgoing(request, admin)
    return _ai(request).test_all(body.group, admin, client_ip(request))


class SignInBody(BaseModel):
    catalog: str = Field('openrouter', max_length=24)


@router.post('/sign-in/start')
def sign_in_start(body: SignInBody, request: Request, admin=Depends(require_admin)): return _ai(request).sign_in_start(body.catalog, admin)


class AddressBody(BaseModel):
    address: str = Field(max_length=2000)
    name: str | None = Field(None, max_length=60)


@router.post('/sign-in/finish')
def sign_in_finish(body: AddressBody, request: Request, admin=Depends(require_admin)):
    outgoing(request, admin)
    return _ai(request).sign_in_finish(body.address, body.name, admin, client_ip(request))


class IdBody(BaseModel):
    id: int


@router.post('/connections/test')
def test_connection(body: IdBody, request: Request, admin=Depends(require_admin)):
    outgoing(request, admin)
    return _ai(request).test_connection(body.id, admin, client_ip(request))


@router.post('/connections/first')
def use_first(body: IdBody, request: Request, admin=Depends(require_admin)): return _ai(request).use_first(body.id, admin, client_ip(request))


@router.post('/connections/remove')
def remove_connection(body: IdBody, request: Request, admin=Depends(require_admin)):
    _ai(request).remove_connection(body.id, admin, client_ip(request))
    return _ai(request).overview(admin)


class ModelFields(BaseModel):
    name: str | None = Field(None, max_length=60)
    model_id: str | None = Field(None, max_length=200)
    per_day: int | None = None
    timeout_s: int | None = None
    max_answer: int | None = None
    price_in: float | None = None
    price_out: float | None = None
    thinking: str | None = Field(None, max_length=8)
    extra: str | None = Field(None, max_length=2000)


class AddModelBody(ModelFields):
    provider_id: int
    model_id: str = Field(max_length=200)


@router.post('/models/add')
def add_model(body: AddModelBody, request: Request, admin=Depends(require_admin)):
    outgoing(request, admin)
    return _ai(request).add_model(body.model_dump(), admin, client_ip(request))


class UpdateModelBody(ModelFields):
    id: int


@router.post('/models/update')
def update_model(body: UpdateModelBody, request: Request, admin=Depends(require_admin)):
    return _ai(request).update_model(body.model_dump(exclude_unset=True), admin, client_ip(request))


@router.post('/models/test')
def test_model(body: IdBody, request: Request, admin=Depends(require_admin)):
    outgoing(request, admin)
    return _ai(request).test_model(body.id, admin, client_ip(request))


@router.post('/models/remove')
def remove_model(body: IdBody, request: Request, admin=Depends(require_admin)):
    _ai(request).remove_model(body.id, admin, client_ip(request))
    return _ai(request).overview(admin)


class TaskBody(BaseModel):
    first: int | None = None
    backup: int | None = None


class SettingsBody(BaseModel):
    on: bool
    tasks: dict[str, TaskBody] = Field(max_length=5)
    per_day: int
    per_user: int
    budget: float | None = None


@router.put('/settings')
def put_settings(body: SettingsBody, request: Request, admin=Depends(require_admin)):
    _ai(request).save_settings(body.model_dump(), admin, client_ip(request))
    return _ai(request).overview(admin)


class MonthBody(BaseModel):
    month: str | None = Field(None, pattern=r'^\d{4}-\d\d$')


@router.post('/usage')
def usage(body: MonthBody, request: Request, admin=Depends(require_admin)): return _ai(request).usage_view(admin, body.month)
