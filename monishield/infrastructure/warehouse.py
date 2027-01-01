"""DuckDB data warehouse (Warehouse port adapter for the application layer). ONE connection owned by the server process (TRD K1);
each operation opens its own cursor. Page queries (read side) live in monishield/infrastructure/queries/."""
import contextlib, datetime, json, threading

from monishield.domain.errors import Busy
from monishield.infrastructure import db, ingest
from monishield.infrastructure.queries import command


class DuckWarehouse:
    def __init__(self, ctx):
        self.ctx = ctx   # the connection (ctx.con) is only opened when the server starts
        self.version, self.writing, self._mark = 0, 0, threading.Lock()   # kept page answers (interfaces/api/answers.py)

    @contextlib.contextmanager
    def _writes(self):
        """Around every change of the data: `writing` while it runs, a new `version` after it, also when it fails."""
        with self._mark: self.writing += 1
        try: yield
        finally:
            with self._mark: self.writing, self.version = self.writing - 1, self.version + 1

    def stamp(self):
        """The version of the data, or None while something is being written."""
        with self._mark: return None if self.writing else self.version

    @contextlib.contextmanager
    def _cur(self):
        cur = self.ctx.con.cursor()
        try: yield cur
        finally: cur.close()

    # Ingest
    def ingest(self, folder=None, force=False, progress=None):
        """-> ingest summary. Another ingest running -> Busy."""
        with self._writes(), self._cur() as cur:
            try: return ingest.run(self.ctx.cfg, cur, folder=folder, force=force, progress=progress, wait=1800)
            except ingest.Busy: raise Busy('Another ingest is running.') from None

    def snapshot_wanted(self, missing_only=False):
        cfg = self.ctx.cfg
        if not cfg.duckdb_snapshot: return False
        if missing_only:
            import os
            return not os.path.exists(db.snapshot_path(cfg))
        return True

    def snapshot(self):
        """Read-only copy for DbGate (S4_DUCKDB_SNAPSHOT). Errors are raised to the caller."""
        with self._cur() as cur: db.snapshot(cur, self.ctx.cfg)

    @contextlib.contextmanager
    def exclusive(self):
        """Ingest lock for derive/folder deletion: must not run concurrently with an ingest."""
        if not ingest._lock.acquire(blocking=False): raise Busy('An ingest is running; try again after it finishes.')
        try: yield self
        finally: ingest._lock.release()

    def derive_all(self, folder=None):
        with self._writes(), self._cur() as cur: return ingest.derive_all(cur, folder)

    def forget(self, folder):
        with self._writes(), self._cur() as cur: return ingest.forget(cur, folder)

    # Folder
    def last_run(self):
        with self._cur() as cur:
            r = cur.execute("""SELECT started_at, finished_at, status, files_seen, files_changed, message, run_id FROM ingest_run
                              WHERE finished_at IS NOT NULL ORDER BY run_id DESC LIMIT 1""").fetchone()
        return r and dict(started_at=str(r[0].replace(microsecond=0)), finished_at=str(r[1].replace(microsecond=0)), status=r[2], files_seen=r[3],
                          files_changed=r[4], warnings=json.loads(r[5]) if r[5] else [], run_id=r[6])

    def known_folders(self):
        with self._cur() as cur: return {str(r[0]) for r in cur.execute('SELECT folder FROM folder_state').fetchall()}

    def ignored(self):
        with self._cur() as cur: return ingest.ignored(cur)

    def services(self):
        """Service names seen in any folder (for the per-service notification thresholds)."""
        with self._cur() as cur: return [r[0] for r in cur.execute('SELECT DISTINCT service FROM agg_service ORDER BY 1').fetchall()]

    def format_usage(self, since):
        """-> [(ns, service, folder 'YYYY-MM-DD', lines, lines not read by the service's format)] for the folders from `since` on."""
        with self._cur() as cur:
            return [(ns, svc, str(f), int(n or 0), int(u or 0)) for ns, svc, f, n, u in cur.execute(
                'SELECT ns, service, folder, sum(lines), sum(lines_unmatched) FROM ingest_file WHERE folder >= ? GROUP BY ns, service, folder', [since]).fetchall()]

    def newest_folder(self):
        with self._cur() as cur: r = cur.execute('SELECT max(folder) FROM folder_state').fetchone()[0]
        return None if r is None else str(r)

    def folder_table(self):
        """-> ({folder: dict(lines, files, files_corrupt)}, {ignored folder: dict(by, at)})."""
        with self._cur() as cur:
            rows = {str(f): dict(lines=l, files=n, files_corrupt=c) for f, l, n, c in cur.execute('SELECT folder, lines, files, files_corrupt FROM folder_state').fetchall()}
            ign = {f: dict(by=b, at=str(a.replace(microsecond=0)) if a else None) for f, b, a in cur.execute('SELECT ignored_folder, by_user, at_utc FROM folder_ignored').fetchall()}
        return rows, ign

    def ignore(self, folder, by):
        with self._writes(), self._cur() as cur:
            cur.execute('INSERT OR REPLACE INTO folder_ignored VALUES (?, ?, ?)', [folder, by, datetime.datetime.now(datetime.UTC).replace(tzinfo=None)])

    def unignore(self, folder):
        """-> False when the folder is not currently ignored."""
        with self._writes(), self._cur() as cur:
            if not cur.execute('SELECT 1 FROM folder_ignored WHERE ignored_folder = ?', [folder]).fetchone(): return False
            cur.execute('DELETE FROM folder_ignored WHERE ignored_folder = ?', [folder])
        return True

    # Notifications and realtime map (no IPs)
    def folder_facts(self, folder, crs):
        """One folder's aggregate numbers for notification evaluation (monishield/domain/alerts.py)."""
        with self._cur() as cur:
            a = command._kpi(cur, folder, crs)
            b = command.baseline(cur, folder, crs, a)
            cats = [r[0] for r in cur.execute("""SELECT category, sum(hits) h FROM agg_crs_url WHERE folder = ? AND severity = 3
                                                 GROUP BY 1 ORDER BY h DESC LIMIT 3""", [folder]).fetchall()] if crs and a['crit_req'] else []
            files = cur.execute('SELECT count(*) FROM ingest_file WHERE folder = ?', [folder]).fetchone()[0]
            warn = cur.execute('SELECT coalesce(sum(warn), 0) FROM agg_service WHERE folder = ?', [folder]).fetchone()[0]
            # average log lines of the previous folders (daily report: is this one complete?)
            lines_avg = cur.execute("""SELECT avg(n) FROM (SELECT sum(lines) n FROM agg_service WHERE folder IN
                                         (SELECT folder FROM folder_state WHERE folder < ? ORDER BY folder DESC LIMIT ?) GROUP BY folder)""",
                                    [folder, command.WINDOW]).fetchone()[0]
        return dict(kpi=a, base=b, ngx_keys=command.NGX_KEYS, crit_cats=cats, files=files, warn=warn, lines_avg=lines_avg)

    def folder_totals(self, folder):
        """-> dict(files, lines) of one folder, or None when this database does not have it (daily report: the Kafka side)."""
        with self._cur() as cur:
            r = cur.execute('SELECT (SELECT count(*) FROM ingest_file WHERE folder = $f), (SELECT sum(lines) FROM agg_service WHERE folder = $f)',
                            {'f': folder}).fetchone()
        return dict(files=r[0], lines=int(r[1])) if r and r[0] else None

    def ip_locations(self):
        """{public ip: (lat, lon, city, country)} from the offline location database (ip_info). Used in memory only, never sent."""
        with self._cur() as cur:
            return {ip: (round(la, 3), round(lo, 3), city, cc) for ip, la, lo, city, cc in
                    cur.execute('SELECT ip, lat, lon, city, country FROM ip_info WHERE lat IS NOT NULL AND NOT coalesce(is_private, false)').fetchall()}

    def request_origins(self, folder):
        """[(lat, lon, requests, city, country)] of the nginx requests of one folder (public home page map, made coarse by the caller)."""
        with self._cur() as cur:
            return cur.execute("""SELECT i.lat, i.lon, sum(f.n)::BIGINT, any_value(i.city), any_value(i.country)
                                  FROM agg_flow f JOIN ip_info i USING (ip)
                                  WHERE f.folder = ? AND i.lat IS NOT NULL AND NOT coalesce(i.is_private, false) GROUP BY i.lat, i.lon""", [folder]).fetchall()
