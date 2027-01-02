"""Endpoints & SSL (docs/14-endpoints.md). Every signed-in user reads (an address without its query string); admins add, edit, delete,
check and test. The addresses travel in the bodies only, never in the path.

  GET    /api/v1/endpoints            the list with its counts (admins also get the places that can be chosen)
  GET    /api/v1/endpoints/{id}       one endpoint: 24 hours of answer times per place, outages, certificate, settings
  POST   /api/v1/endpoints            add          PUT /{id}  change        DELETE /{id}  remove with its history
  POST   /api/v1/endpoints/{id}/check check now from this server
  POST   /api/v1/endpoints/test       one check of what the dialog holds; nothing is stored
"""
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from monishield.domain import alerts
from .common import ApiError, client_ip, require_admin, require_user_ready

router = APIRouter(prefix='/api/v1/endpoints')
PER_MINUTE = 30   # Test Now and Check Now, per user: each opens a connection from this server


class Endpoint(BaseModel):
    name: str = Field('', max_length=200)
    url: str = Field('', max_length=2000)
    places: list[int | str] = Field(default_factory=list, max_length=200)
    interval_min: int = 1
    alert_after: int = 2
    expect_status: int = 200
    must_contain: str | None = Field(None, max_length=1000)
    cert_days: list[int] | None = Field(None, max_length=20)


def _svc(request: Request): return request.app.state.endpoints


def _limit(request: Request, user):
    if not request.app.state.endpoint_rates.hit(user['user_id'], PER_MINUTE):
        raise ApiError(429, 'rate_limited', 'Too many checks; wait a minute.', {'Retry-After': '60'})


def _admin(user): return user['role'] == 'admin'


@router.get('')
def list_endpoints(request: Request, user=Depends(require_user_ready)):
    events = alerts.load(request.app.state.cfg)['events']
    return _svc(request).overview(_admin(user), any(events[e] for e in alerts.ENDPOINT_WATCH))


@router.get('/{eid}')
def endpoint(eid: int, request: Request, user=Depends(require_user_ready)):
    return _svc(request).detail(eid, _admin(user))


@router.post('', status_code=201)
def add(body: Endpoint, request: Request, admin=Depends(require_admin)):
    return dict(id=_svc(request).create(body.model_dump(), admin, client_ip(request))['id'])


@router.post('/test')
def test(body: Endpoint, request: Request, admin=Depends(require_admin)):
    _limit(request, admin)
    return _svc(request).test(body.model_dump())


@router.put('/{eid}')
def change(eid: int, body: Endpoint, request: Request, admin=Depends(require_admin)):
    return dict(id=_svc(request).update(eid, body.model_dump(), admin, client_ip(request))['id'])


@router.delete('/{eid}')
def delete(eid: int, request: Request, admin=Depends(require_admin)):
    _svc(request).delete(eid, admin, client_ip(request))
    return dict(ok=True)


@router.post('/{eid}/check')
def check(eid: int, request: Request, admin=Depends(require_admin)):
    _limit(request, admin)
    _svc(request).check_now(eid)
    return dict(ok=True)
