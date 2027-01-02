"""Incident rows in the account database (models in auth.py, so backups hold them). The rules are in domain/incidents.py and
application/incident_service.py; here only queries. One `tx()` is one transaction: what the service reads (rows locked where
the database can) and what it changes are saved together."""
import contextlib, datetime

from sqlalchemy import delete, func, or_, select

from monishield.domain import incidents
from monishield.infrastructure.auth import Incident, IncidentEvent


class IncidentStore:
    def __init__(self, ctx): self.ctx = ctx   # ctx.auth (the database) is opened at server start

    @contextlib.contextmanager
    def tx(self):
        with self.ctx.auth._tx() as s: yield _Tx(s)


class _Tx:
    def __init__(self, s): self.s = s

    def get(self, iid): return self.s.scalar(select(Incident).where(Incident.id == iid).with_for_update())

    def latest(self, key): return self.s.scalar(select(Incident).where(Incident.key == key).order_by(Incident.id.desc()).limit(1).with_for_update())

    def others_open(self, key, iid):
        return self.s.scalar(select(func.count()).select_from(Incident).where(Incident.key == key, Incident.id != iid, Incident.state != 'resolved')) > 0

    def live(self, kind):
        """Incidents of a kind that are not finished: open, or their problem is still there."""
        return list(self.s.scalars(select(Incident).where(Incident.kind == kind, or_(Incident.state != 'resolved', Incident.present.is_(True))).with_for_update()))

    def add(self, **fields):
        row = Incident(**fields)
        self.s.add(row); self.s.flush()
        return row

    def listed(self, states, since, limit):
        """Newest first; resolved ones only when resolved at `since` or later."""
        q = select(Incident).where(Incident.state.in_(states), or_(Incident.state != 'resolved', Incident.resolved_at >= since))
        return list(self.s.scalars(q.order_by(Incident.opened_at.desc(), Incident.id.desc()).limit(limit)))

    def counts(self, since):
        q = select(Incident.state, func.count()).where(or_(Incident.state != 'resolved', Incident.resolved_at >= since)).group_by(Incident.state)
        found = dict(self.s.execute(q).all())
        return {s: found.get(s, 0) for s in incidents.STATES}

    def spans(self, since):
        return list(self.s.execute(select(Incident.opened_at, Incident.resolved_at).where(Incident.state == 'resolved', Incident.resolved_at >= since)).all())

    def events(self, iid):
        """The timeline, newest first."""
        return list(self.s.scalars(select(IncidentEvent).where(IncidentEvent.incident_id == iid).order_by(IncidentEvent.at.desc(), IncidentEvent.id.desc())))

    def last_event(self, iid):
        return self.s.scalar(select(IncidentEvent).where(IncidentEvent.incident_id == iid).order_by(IncidentEvent.id.desc()).limit(1))

    def event(self, iid, at, who, action, detail=None):
        self.s.add(IncidentEvent(incident_id=iid, at=at, who=who, action=action, detail=detail or {}))
        self.s.flush()
        # a long-lived incident: the oldest lines after the opening one make room
        q = select(IncidentEvent.id).where(IncidentEvent.incident_id == iid).order_by(IncidentEvent.id)
        ids = list(self.s.scalars(q))
        if len(ids) > incidents.MAX_EVENTS: self.s.execute(delete(IncidentEvent).where(IncidentEvent.id.in_(ids[1:len(ids) - incidents.MAX_EVENTS + 1])))

    def noted(self, kind, exclude):
        """[(incident, event)] of resolved incidents of a kind whose events may hold a note, newest resolution first."""
        q = (select(Incident, IncidentEvent).join(IncidentEvent, IncidentEvent.incident_id == Incident.id)
             .where(Incident.kind == kind, Incident.state == 'resolved', Incident.id != exclude, IncidentEvent.action.in_(('note', 'resolved')))
             .order_by(Incident.resolved_at.desc(), Incident.id.desc(), IncidentEvent.id.desc()).limit(500))
        return list(self.s.execute(q).all())

    def prune(self, before):
        old = select(Incident.id).where(Incident.state == 'resolved', Incident.resolved_at < before)
        self.s.execute(delete(IncidentEvent).where(IncidentEvent.incident_id.in_(old)))   # SQLite does not always cascade
        return self.s.execute(delete(Incident).where(Incident.id.in_(old))).rowcount
