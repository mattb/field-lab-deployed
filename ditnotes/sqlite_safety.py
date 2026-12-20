"""Reject SQLite builds affected by the upstream WAL-reset corruption bug.

Official fix: https://www.sqlite.org/wal.html#walreset
Uses the same stdlib sqlite3 engine for metadata, queues and derived caches.
"""
import sqlite3

def version_supported(version):
    try:
        parts=tuple(int(x) for x in str(version).split('.'))
    except (ValueError,TypeError):return False
    if len(parts)!=3 or any(x<0 for x in parts):return False
    return parts>=(3,51,3) or (parts[:2]==(3,50) and parts[2]>=7) or (parts[:2]==(3,44) and parts[2]>=6)

def readiness():
    version=sqlite3.sqlite_version
    return {'ready':version_supported(version),'version':version,'required':'3.51.3+ or verified 3.50.7+/3.44.6+ backport','source':'https://www.sqlite.org/wal.html#walreset'}

def require_safe_sqlite():
    status=readiness()
    if not status['ready']:
        # RuntimeError intentionally avoids queue DatabaseError/corruption recovery:
        # an old interpreter must never cause a healthy queue to be quarantined.
        raise RuntimeError('SQLite '+status['version']+' lacks the upstream WAL-reset fix; use the bundled patched Python runtime')
    return status


class IntegrityFailure(sqlite3.DatabaseError):
    """A completed integrity or schema check found invalid data."""

def damaged(error):
    return isinstance(error, IntegrityFailure) or (getattr(error, 'sqlite_errorcode', 0) & 255) in (
        sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB)


def retryable(error):
    """Retry access failures only. A failed integrity check must stay paused."""
    if not isinstance(error, sqlite3.Error) or damaged(error):
        return False
    code = getattr(error, 'sqlite_errorcode', 0) & 255
    return code in (sqlite3.SQLITE_CANTOPEN, sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED,
                    sqlite3.SQLITE_READONLY, sqlite3.SQLITE_FULL, sqlite3.SQLITE_IOERR,
                    sqlite3.SQLITE_PERM) or str(error).lower() in (
        'unable to open database file', 'database is locked', 'database table is locked',
        'attempt to write a readonly database', 'database or disk is full', 'disk i/o error')


def recovery_action(error, attempts):
    """Only operator-facing text crosses into the progress views."""
    if not retryable(error):
        return 'Indexing is paused. Choose Export diagnostics in the Library and send the file for help. Keep your existing ingests in place.'
    code = getattr(error, 'sqlite_errorcode', 0) & 255
    if code == sqlite3.SQLITE_FULL or str(error) == 'database or disk is full':
        return 'Check available space on the Mac and the ingest drive. Field Lab will retry automatically.'
    if code in (sqlite3.SQLITE_READONLY, sqlite3.SQLITE_PERM) or 'readonly' in str(error):
        return 'Check that the Mac can write to the ingest drive. Field Lab will retry automatically.'
    if attempts >= 3:
        return 'Field Lab is still trying. Choose Export diagnostics in the Library and send the file for help. Leave the ingest drive connected.'
    return 'Field Lab will retry automatically. Leave the ingest drive connected.'
