"""Storage of the endpoint checks (infrastructure/checks_store.py)."""
import datetime

import pytest

from monishield.infrastructure import checks_store, metrics_store

UTC = datetime.timezone.utc
NOW = datetime.datetime(2027, 1, 10, 12, 0, tzinfo=UTC)
OFFSET = 7 * 3600


@pytest.fixture
def store(tmp_path):
    m = metrics_store.MetricsStore(str(tmp_path / 'metrics.duckdb'))
    yield checks_store.ChecksStore(m)
    m.close()


def result(t, ok=True, ms=100, reason=None): return dict(t=t, ok=ok, ms=ms if ok else None, code=200 if ok else None, reason=reason)


def ago(**kw): return NOW - datetime.timedelta(**kw)


def test_record_moves_state_and_opens_and_closes_an_outage(store):
    assert store.record(1, 0, result(ago(minutes=5)), 2)[1:] == (None, None)
    store.record(1, 0, result(ago(minutes=4), False, reason='refused'), 2)
    _s, opened, _c = store.record(1, 0, result(ago(minutes=3), False, reason='refused'), 2)
    assert opened['reason'] == 'refused' and store.outages(ago(days=1))[0]['ended'] is None
    assert store.record(1, 0, result(ago(minutes=3)), 2)[1:] == (None, None)          # the same time again: ignored
    _s, _o, closed = store.record(1, 0, result(ago(minutes=1)), 2)
    assert closed and store.outages(ago(days=1))[0]['ended'] == ago(minutes=1).replace(tzinfo=None)
    assert store.state(1, 0)['fails'] == 0 and store.states()[(1, 0)]['good_ms'] == 100


def test_days_are_local_rolled_up_once_and_never_shrink(store):
    evening = datetime.datetime(2027, 1, 8, 18, 0, tzinfo=UTC)        # 01:00 on the 9th at +07:00
    for i in range(4): store.record(1, 0, result(evening + datetime.timedelta(minutes=i), ms=1600 if i == 0 else 100), 2)
    day = datetime.date(2027, 1, 9)
    assert store.days(day, NOW, OFFSET)[1][0][day] == (4, 4, 1)       # read before any roll-up
    store.rollup(OFFSET); store.rollup(OFFSET)
    assert store.days(day, NOW, OFFSET)[1][0][day] == (4, 4, 1)
    store.prune(evening + datetime.timedelta(days=7, minutes=2), 7, 90)   # two of the four results are gone
    store.rollup(OFFSET)
    assert store.days(day, NOW, OFFSET)[1][0][day] == (4, 4, 1)
    store.prune(NOW + datetime.timedelta(days=100), 7, 90)
    assert store.days(day, NOW, OFFSET) == {}


def test_reset_forget_certificate_and_series(store):
    for place in (0, 3):
        store.record(1, place, result(ago(minutes=10), False, reason='dns'), 1)
        store.record(2, place, result(ago(minutes=10)), 1)
    cert = dict(expires_at=NOW + datetime.timedelta(days=30), issuer='Example CA', name_ok=True, problem=None)
    assert store.set_cert(1, 0, cert, NOW) and not store.set_cert(1, 0, cert, NOW) and not store.set_cert(1, 0, None, NOW)
    assert store.set_cert(1, 0, dict(cert, problem='tls_name'), NOW)
    store.reset(1, NOW, [3])
    assert {o['place']: o['ended'] is not None for o in store.outages(ago(days=1), 1)} == {0: False, 3: True}
    assert store.state(1, 3) is None and store.state(1, 0)
    rows = store.series(2, ago(hours=24), 300)
    assert {(r['place'], r['bucket'], r['ms']) for r in rows} == {(0, 286, 100), (3, 286, 100)}
    store.forget(place=3)
    assert (2, 3) not in store.states()
    store.forget(eid=1)
    assert store.outages(ago(days=1)) == [] and store.certs() == {}
