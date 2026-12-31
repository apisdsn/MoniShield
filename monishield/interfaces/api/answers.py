"""Kept page answers (stage 67): the encoded JSON body of a page read stays in memory until the data or the settings change.

For pages that depend on nothing but the database of one source and the settings (pages.py): not on the user, the time or
personal data in the parameters. Sign-in and the folder check still run on every request before a kept body is used.
An answer is stored only when nothing was written while it was computed (DuckWarehouse.stamp) and the settings stayed the
same; while something is written, pages are computed for every request. Errors are never kept. One server process (K1)."""
import collections, contextlib, threading

from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse

from monishield.domain import analysis, detect, log_formats, services, timezone

MAX_BYTES, MAX_BODY, MAX_ENTRIES = 32 << 20, 4 << 20, 2000


class Answers:
    """Least recently used bodies, at most MAX_BYTES in total (and MAX_ENTRIES: a parameter can make many small ones)."""

    def __init__(self, state):
        self.state, self.size = state, 0
        self._lock = threading.Lock()
        self._kept = collections.OrderedDict()   # key -> (data version, body)
        self._busy = {}                          # key -> [lock, requests holding or waiting for it]

    def get(self, source, key, compute):
        """-> the body of `compute()` (the query's plain data) for this key of the source ctx, computed once per data version."""
        warehouse, settings = source.warehouse, self._settings()
        if warehouse.stamp() is None: return _encode(compute())
        key = (source.source, settings, *key)
        if (body := self._find(key, warehouse.stamp())) is not None: return body
        with self._one_at_a_time(key):
            stamp = warehouse.stamp()
            if (body := self._find(key, stamp)) is not None: return body
            body = _encode(compute())
            if stamp is not None and warehouse.stamp() == stamp and self._settings() == settings: self._keep(key, stamp, body)
            return body

    def clear(self):
        with self._lock: self._kept.clear(); self.size = 0

    def _settings(self):
        """Hash of everything besides the database that changes a page. Only the hash is kept: the repr holds secrets."""
        return hash(repr((self.state.cfg, analysis.all_current(), services.current(), timezone.current(), log_formats.current(), detect.PARANOIA)))

    def _find(self, key, stamp):
        with self._lock:
            hit = self._kept.get(key)
            if stamp is None or not hit or hit[0] != stamp: return None
            self._kept.move_to_end(key)
            return hit[1]

    def _keep(self, key, stamp, body):
        if len(body) > MAX_BODY: return
        with self._lock:
            if old := self._kept.pop(key, None): self.size -= len(old[1])
            self._kept[key] = (stamp, body); self.size += len(body)
            while self.size > MAX_BYTES or len(self._kept) > MAX_ENTRIES: self.size -= len(self._kept.popitem(last=False)[1][1])

    @contextlib.contextmanager
    def _one_at_a_time(self, key):
        """Requests for the same missing answer wait for the first one instead of running the same queries together."""
        with self._lock:
            entry = self._busy.setdefault(key, [threading.Lock(), 0])
            entry[1] += 1
        try:
            with entry[0]: yield
        finally:
            with self._lock:
                entry[1] -= 1
                if not entry[1]: del self._busy[key]


def _encode(data): return JSONResponse(jsonable_encoder(data)).body   # the bytes FastAPI sends for a returned dict
