"""Durable privacy-minimized improvement log and candidate queue (not user DB)."""
import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from .config import DATA_DIR

DB = DATA_DIR / 'observations.sqlite3'

def connection():
    db = sqlite3.connect(DB, timeout=20)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA journal_mode=WAL')
    db.execute('CREATE TABLE IF NOT EXISTS gaps (id TEXT PRIMARY KEY, summary TEXT, category TEXT, reason TEXT, count INTEGER, status TEXT, created_at TEXT)')
    db.execute('CREATE TABLE IF NOT EXISTS candidates (id TEXT PRIMARY KEY, payload TEXT, status TEXT, created_at TEXT)')
    db.execute('CREATE TABLE IF NOT EXISTS metrics (id TEXT PRIMARY KEY, status TEXT, elapsed_ms INTEGER, version TEXT, sources TEXT, created_at TEXT)')
    return db

def now():
    return datetime.now(timezone.utc).isoformat()

def record_gap(category, reason, topic=''):
    # Only controlled topic labels are stored: no original question, user ID or JWT.
    summary = f'{category or "unknown"} / {reason}' + (f' / {topic}' if topic else '')
    ident = hashlib.sha256(summary.encode()).hexdigest()[:16]
    with connection() as db:
        db.execute('INSERT INTO gaps VALUES (?,?,?,?,1,?,?) ON CONFLICT(id) DO UPDATE SET count=count+1',
                   (ident, summary, category, reason, 'open', now()))
    return ident

def gaps():
    with connection() as db:
        return [dict(r) for r in db.execute('SELECT * FROM gaps ORDER BY count DESC, created_at DESC LIMIT 100')]

def log_metric(ident, status, elapsed_ms, version, sources):
    with connection() as db:
        db.execute('INSERT OR REPLACE INTO metrics VALUES (?,?,?,?,?,?)', (ident,status,elapsed_ms,version,json.dumps(sources),now()))
        db.execute("DELETE FROM metrics WHERE created_at < datetime('now','-30 days')")

def metrics():
    with connection() as db:
        return [dict(r) for r in db.execute('SELECT status, COUNT(*) AS count, ROUND(AVG(elapsed_ms)) AS average_ms, MAX(elapsed_ms) AS max_ms FROM metrics GROUP BY status')]

def save_candidate(item):
    with connection() as db:
        cursor = db.execute("INSERT INTO candidates VALUES (?,?,?,?) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload WHERE candidates.status='pending'", (item['id'],json.dumps(item,ensure_ascii=False),'pending',now()))
        return cursor.rowcount > 0

def candidate(ident):
    with connection() as db:
        r = db.execute('SELECT * FROM candidates WHERE id=?',(ident,)).fetchone()
        return {**json.loads(r['payload']), 'status':r['status']} if r else None

def candidates():
    """Resume pending human reviews after a browser refresh; exclude decisions."""
    with connection() as db:
        rows=db.execute("SELECT payload,status,created_at FROM candidates WHERE status='pending' ORDER BY created_at DESC,id DESC LIMIT 100")
        return [{**json.loads(r['payload']),'status':r['status'],'created_at':r['created_at']} for r in rows]

def set_candidate_status(ident, status):
    if status not in {'pending', 'approved', 'rejected'}:
        raise ValueError('Invalid candidate status.')
    with connection() as db:
        db.execute('UPDATE candidates SET status=? WHERE id=?',(status,ident))

