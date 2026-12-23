"""
SQLite-primary / Neon-backup
============================
CampusNotes always runs on its local SQLite database (instance/campusnotes.db).
Neon Postgres is ONLY a secondary backup store: a snapshot (blob) of the whole
SQLite file is kept in a small table there so the data survives hosts with an
ephemeral filesystem (e.g. Render free tier wiping the disk on redeploy).

How it works
------------
* Enabled only when NEON_DATABASE_URL (or BACKUP_DATABASE_URL) is set.
  With neither set, every function here is a no-op and the app behaves
  exactly as before. Credentials are read from the environment only.
* On boot (app.init_db, BEFORE db.create_all() and BEFORE demo_seed):
  if the local SQLite file is missing / empty / has no rows, the latest
  Neon snapshot is restored. A local database that already has rows is
  never overwritten. demo_seed then only fills in what is missing
  (it is idempotent and keyed), so restored real data is preserved.
* After writes: app.after_request calls schedule_backup(), which debounces
  (default 30s, BACKUP_DEBOUNCE_SECONDS) and snapshots in a background
  thread. A periodic thread also snapshots every BACKUP_INTERVAL_SECONDS
  (default 3600). Backups never block or fail a request: every error is
  caught and logged, and unchanged databases (same SHA-256) are skipped.
* Manual: POST /admin/backup-now (admin login required), or the CLI:
      python backup.py backup|status|restore [--force]

Limitations: only the SQLite database rows are backed up. Uploaded files
(static/uploads/...) are NOT backed up, so a restored note/assignment row
may point at a file that no longer exists on a fresh host.
"""
import hashlib
import os
import sqlite3
import sys
import tempfile
import threading

TABLE = 'campusnotes_sqlite_backups'
_lock = threading.Lock()
_timer = None
_periodic_started = False


def backup_url():
    """Neon connection string from the environment, or None when disabled."""
    url = (os.environ.get('NEON_DATABASE_URL')
           or os.environ.get('BACKUP_DATABASE_URL') or '').strip()
    return url or None


def enabled():
    return backup_url() is not None


def _connect(url=None):
    """Open a Neon connection. psycopg is imported lazily so the app still
    runs (backup disabled) if the driver is missing."""
    import psycopg  # psycopg[binary] in requirements.txt
    return psycopg.connect(url or backup_url(), connect_timeout=10,
                           autocommit=True)


def _ensure_table(conn):
    with conn.cursor() as cur:
        cur.execute(
            f'CREATE TABLE IF NOT EXISTS {TABLE} ('
            ' id BIGSERIAL PRIMARY KEY,'
            ' created_at TIMESTAMPTZ NOT NULL DEFAULT now(),'
            ' checksum TEXT NOT NULL,'
            ' size_bytes BIGINT NOT NULL,'
            ' snapshot BYTEA NOT NULL)')


# --------------------------------------------------------------------- local

def local_state(path):
    """'missing' | 'empty' (no tables, or every table has 0 rows) |
    'nonempty' | 'unreadable' (corrupt / not a SQLite file)."""
    if not path or not os.path.exists(path) or os.path.getsize(path) == 0:
        return 'missing'
    try:
        conn = sqlite3.connect(f'file:{path}?mode=ro', uri=True)
        try:
            tables = [r[0] for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
                " AND name NOT LIKE 'sqlite_%'")]
            for table in tables:
                if conn.execute(
                        f'SELECT EXISTS(SELECT 1 FROM "{table}")').fetchone()[0]:
                    return 'nonempty'
            return 'empty'
        finally:
            conn.close()
    except sqlite3.Error:
        return 'unreadable'


def snapshot_bytes(path):
    """Consistent copy of the SQLite file via the SQLite backup API
    (safe while the app is writing / in WAL mode). Returns (bytes, sha256)."""
    fd, tmp = tempfile.mkstemp(suffix='.db')
    os.close(fd)
    try:
        src = sqlite3.connect(path)
        try:
            dst = sqlite3.connect(tmp)
            try:
                src.backup(dst)
            finally:
                dst.close()
        finally:
            src.close()
        with open(tmp, 'rb') as fh:
            data = fh.read()
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return data, hashlib.sha256(data).hexdigest()


# -------------------------------------------------------------------- backup

def backup_now(path, url=None, connect_fn=None):
    """Snapshot the local SQLite DB into Neon. Never raises.
    Returns a status dict: {ok, skipped?, checksum?, size_bytes?, error?}."""
    if not (url or backup_url()):
        return {'ok': False, 'skipped': True, 'error': 'backup not configured'}
    try:
        data, checksum = snapshot_bytes(path)
        conn = (connect_fn or _connect)(url or backup_url())
        try:
            _ensure_table(conn)
            with conn.cursor() as cur:
                cur.execute(f'SELECT checksum FROM {TABLE}'
                            ' ORDER BY id DESC LIMIT 1')
                row = cur.fetchone()
                if row and row[0] == checksum:
                    return {'ok': True, 'skipped': True, 'checksum': checksum,
                            'size_bytes': len(data)}
                cur.execute(
                    f'INSERT INTO {TABLE} (checksum, size_bytes, snapshot)'
                    ' VALUES (%s, %s, %s)', (checksum, len(data), data))
                keep = max(1, int(os.environ.get('BACKUP_KEEP', '10')))
                cur.execute(
                    f'DELETE FROM {TABLE} WHERE id NOT IN'
                    f' (SELECT id FROM {TABLE} ORDER BY id DESC LIMIT %s)',
                    (keep,))
        finally:
            conn.close()
        print(f'[backup] snapshot stored in Neon ({len(data)} bytes, '
              f'sha256 {checksum[:12]}...)')
        return {'ok': True, 'skipped': False, 'checksum': checksum,
                'size_bytes': len(data)}
    except Exception as exc:  # backup must never break the app
        print(f'[backup] snapshot failed (app unaffected): {exc!r}')
        return {'ok': False, 'error': repr(exc)}


def fetch_latest(url=None, connect_fn=None):
    """Latest snapshot as (bytes, checksum), checksum-verified, or None."""
    conn = (connect_fn or _connect)(url or backup_url())
    try:
        _ensure_table(conn)
        with conn.cursor() as cur:
            cur.execute(f'SELECT checksum, snapshot FROM {TABLE}'
                        ' ORDER BY id DESC LIMIT 1')
            row = cur.fetchone()
    finally:
        conn.close()
    if not row:
        return None
    checksum, data = row[0], bytes(row[1])
    if hashlib.sha256(data).hexdigest() != checksum:
        raise ValueError('Neon snapshot checksum mismatch; refusing restore')
    return data, checksum


def restore_if_needed(path, url=None, connect_fn=None, force=False):
    """Restore the latest Neon snapshot when the local DB is missing/empty
    (or force=True). Never raises, never overwrites a non-empty local DB.
    Returns {restored, local_state, had_snapshot, error?}."""
    state = local_state(path)
    result = {'restored': False, 'local_state': state, 'had_snapshot': False}
    if not (url or backup_url()):
        return result
    if state == 'nonempty' and not force:
        return result
    if state == 'unreadable' and not force:
        result['error'] = 'local database unreadable; not overwriting it'
        print(f'[backup] {result["error"]}')
        return result
    try:
        latest = fetch_latest(url=url, connect_fn=connect_fn)
        if latest is None:
            print('[backup] no Neon snapshot yet; starting with local DB')
            return result
        result['had_snapshot'] = True
        data, checksum = latest
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(path)),
                                   suffix='.restore-tmp')
        try:
            with os.fdopen(fd, 'wb') as fh:
                fh.write(data)
            # Verify before replacing anything.
            conn = sqlite3.connect(f'file:{tmp}?mode=ro', uri=True)
            try:
                ok = conn.execute('PRAGMA integrity_check').fetchone()[0]
            finally:
                conn.close()
            if ok != 'ok':
                raise ValueError(f'snapshot integrity_check failed: {ok}')
            for suffix in ('-wal', '-shm', '-journal'):
                if os.path.exists(path + suffix):
                    os.remove(path + suffix)
            os.replace(tmp, path)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
        result['restored'] = True
        print(f'[backup] restored SQLite DB from Neon snapshot '
              f'({len(data)} bytes, sha256 {checksum[:12]}...)')
    except Exception as exc:  # boot must continue with local/demo data
        result['error'] = repr(exc)
        print(f'[backup] restore failed, continuing with local DB: {exc!r}')
    return result


def status(url=None, connect_fn=None):
    """Latest snapshot metadata (no blob), or {'configured': False}."""
    if not (url or backup_url()):
        return {'configured': False}
    try:
        conn = (connect_fn or _connect)(url or backup_url())
        try:
            _ensure_table(conn)
            with conn.cursor() as cur:
                cur.execute(f'SELECT created_at, checksum, size_bytes,'
                            f' (SELECT COUNT(*) FROM {TABLE}) FROM {TABLE}'
                            ' ORDER BY id DESC LIMIT 1')
                row = cur.fetchone()
        finally:
            conn.close()
        if not row:
            return {'configured': True, 'snapshots': 0}
        return {'configured': True, 'snapshots': row[3],
                'latest_at': str(row[0]), 'checksum': row[1],
                'size_bytes': row[2]}
    except Exception as exc:
        return {'configured': True, 'error': repr(exc)}


# ---------------------------------------------------------------- scheduling

def schedule_backup(path, delay=None):
    """Debounced background backup after writes. Coalesces bursts into one
    snapshot; runs on a daemon thread so it never blocks a request."""
    global _timer
    if not enabled():
        return
    if delay is None:
        delay = float(os.environ.get('BACKUP_DEBOUNCE_SECONDS', '30'))
    with _lock:
        if _timer is not None:
            _timer.cancel()
        _timer = threading.Timer(delay, backup_now, args=(path,))
        _timer.daemon = True
        _timer.start()


def start_periodic_backup(path):
    """Hourly (BACKUP_INTERVAL_SECONDS) background snapshot, once per process."""
    global _periodic_started
    if not enabled() or _periodic_started:
        return
    _periodic_started = True
    interval = max(60.0, float(os.environ.get('BACKUP_INTERVAL_SECONDS', '3600')))

    def _loop():
        while True:
            threading.Event().wait(interval)
            backup_now(path)

    threading.Thread(target=_loop, daemon=True, name='neon-backup').start()


# ----------------------------------------------------------------------- CLI

def _default_path():
    from config import db_path
    return db_path


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'status'
    if cmd == 'backup':
        print(backup_now(_default_path()))
    elif cmd == 'restore':
        print(restore_if_needed(_default_path(), force='--force' in sys.argv))
    elif cmd == 'status':
        print(status())
    else:
        print(__doc__)
        sys.exit(2)
