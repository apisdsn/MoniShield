"""Incidents page (docs/15-incidents.md), for every signed-in user. Names of services, servers and endpoints are in the answers
(site data); user IP addresses never are. Notes are free text of a person, so these answers are not compressed (wire.ZIPPED).

  GET  /api/v1/incidents?state=open|new|acknowledged|resolved   list, counts per state, median time to resolve (7 days)
  GET  /api/v1/incidents/count                                  the number of new ones (the sidebar asks every minute)
  GET  /api/v1/incidents/{id}                                   one incident, its timeline, what helped last time
  POST /api/v1/incidents/{id}/acknowledge|resolve|reopen|note
"""
from fastapi import APIRouter, Depends, Path, Request
from pydantic import BaseModel, Field

from .common import client_ip, require_user_ready

router = APIRouter(prefix='/api/v1/incidents')
ID = Path(ge=1, le=2**31 - 1)


def _service(request): return request.app.state.incidents


class NoteBody(BaseModel):
    note: str = Field(max_length=2000)


class ResolveBody(BaseModel):
    note: str | None = Field(default=None, max_length=2000)


@router.get('')
def incidents(request: Request, state: str = 'open', user=Depends(require_user_ready)):
    return _service(request).overview(state)


@router.get('/count')
def count(request: Request, user=Depends(require_user_ready)):
    return dict(new=_service(request).new_count())


@router.get('/{iid}')
def incident(request: Request, iid: int = ID, user=Depends(require_user_ready)):
    return _service(request).detail(iid)


def _done(request, action, iid, user, out):
    request.app.state.auth.audit(f'incident.{action}', user, f'#{iid}', client_ip(request))
    return out


@router.post('/{iid}/acknowledge')
def acknowledge(request: Request, iid: int = ID, user=Depends(require_user_ready)):
    return _done(request, 'acknowledge', iid, user, _service(request).acknowledge(iid, user))


@router.post('/{iid}/resolve')
def resolve(request: Request, body: ResolveBody = ResolveBody(), iid: int = ID, user=Depends(require_user_ready)):
    return _done(request, 'resolve', iid, user, _service(request).resolve(iid, user, body.note))


@router.post('/{iid}/reopen')
def reopen(request: Request, iid: int = ID, user=Depends(require_user_ready)):
    return _done(request, 'reopen', iid, user, _service(request).reopen(iid, user))


@router.post('/{iid}/note')
def note(request: Request, body: NoteBody, iid: int = ID, user=Depends(require_user_ready)):
    return _done(request, 'note', iid, user, _service(request).note(iid, user, body.note))
