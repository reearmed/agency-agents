"""Additive tenant-scoped SQLite repository prototype; not wired to HTTP or production."""
from __future__ import annotations
from datetime import datetime, timezone
import hashlib, json, os, sqlite3, stat
from pathlib import Path
from typing import Any, Mapping
if __package__:
    from .guardrails import canonical_json
    from .tenant_boundary import TenantBoundaryError, TenantContext, require_tenant_access, require_tenant_write
else:
    from guardrails import canonical_json
    from tenant_boundary import TenantBoundaryError, TenantContext, require_tenant_access, require_tenant_write

class TenantRepositoryError(RuntimeError):
    """Base repository error."""
class TenantRepositoryConflict(TenantRepositoryError):
    """Tenant-scoped record or idempotency conflict."""

def _context(context: TenantContext) -> str:
    if not isinstance(context, TenantContext):
        raise TenantBoundaryError("resolved tenant context required")
    require_tenant_access(context, context.tenant_id)
    return context.tenant_id

def _key(value: object, label: str) -> str:
    if not isinstance(value, str) or not value or len(value) > 128 or value.strip() != value or any(ord(c)<32 for c in value):
        raise ValueError(f"{label} must be a valid non-empty string of at most 128 characters")
    return value

class TenantSQLiteRepository:
    """Single-host tenant record store for synthetic integration testing only."""
    def __init__(self, db_path: str | Path):
        db=Path(db_path)
        if str(db_path)==":memory:" or not db.is_absolute() or ".." in db.parts:
            raise ValueError("db_path must be persistent, absolute and traversal-free")
        cur=Path(db.anchor)
        for part in db.parts[1:]:
            cur=cur/part
            if cur.is_symlink(): raise ValueError("symlink path components are forbidden")
        db.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
        if stat.S_IMODE(db.parent.stat().st_mode)&0o077: raise ValueError("database directory must be private")
        existed=db.exists()
        if existed and (not db.is_file() or stat.S_IMODE(db.stat().st_mode)&0o077):
            raise ValueError("existing database must be a private regular file")
        self.db_path=str(db); self._initialize()
        if not existed: os.chmod(self.db_path,0o600)
    def _connect(self):
        c=sqlite3.connect(self.db_path,timeout=10,isolation_level=None)
        c.row_factory=sqlite3.Row
        c.execute("PRAGMA foreign_keys=ON"); c.execute("PRAGMA busy_timeout=10000")
        c.execute("PRAGMA synchronous=FULL")
        return c
    def _initialize(self):
        c=self._connect()
        try:
            c.execute("PRAGMA journal_mode=WAL")
            c.executescript("""
            CREATE TABLE IF NOT EXISTS tenant_records(
              tenant_id TEXT NOT NULL, record_id TEXT NOT NULL, payload_json TEXT NOT NULL,
              payload_sha256 TEXT NOT NULL CHECK(length(payload_sha256)=64), created_at TEXT NOT NULL,
              PRIMARY KEY(tenant_id,record_id));
            CREATE TABLE IF NOT EXISTS tenant_idempotency(
              tenant_id TEXT NOT NULL, idempotency_key TEXT NOT NULL, record_id TEXT NOT NULL,
              payload_sha256 TEXT NOT NULL CHECK(length(payload_sha256)=64), created_at TEXT NOT NULL,
              PRIMARY KEY(tenant_id,idempotency_key),
              FOREIGN KEY(tenant_id,record_id) REFERENCES tenant_records(tenant_id,record_id) ON DELETE RESTRICT);
            CREATE INDEX IF NOT EXISTS tenant_records_created_idx
              ON tenant_records(tenant_id,created_at DESC,record_id);
            """)
        finally: c.close()
    def create_record(self, context: TenantContext, record_id: str, payload: Mapping[str,Any], *, idempotency_key: str|None=None) -> bool:
        tenant=_context(context); require_tenant_write(context); record_id=_key(record_id,"record_id")
        if not isinstance(payload,Mapping): raise ValueError("payload must be a mapping")
        encoded=canonical_json(payload).decode("utf-8"); digest=hashlib.sha256(encoded.encode()).hexdigest()
        if idempotency_key is not None: idempotency_key=_key(idempotency_key,"idempotency_key")
        now=datetime.now(timezone.utc).isoformat(); c=self._connect()
        try:
            c.execute("BEGIN IMMEDIATE")
            if idempotency_key is not None:
                prior=c.execute("SELECT record_id,payload_sha256 FROM tenant_idempotency WHERE tenant_id=? AND idempotency_key=?",(tenant,idempotency_key)).fetchone()
                if prior:
                    if prior["record_id"]==record_id and prior["payload_sha256"]==digest:
                        c.commit(); return False
                    raise TenantRepositoryConflict("idempotency key reused with different intent")
            try:
                c.execute("INSERT INTO tenant_records VALUES(?,?,?,?,?)",(tenant,record_id,encoded,digest,now))
            except sqlite3.IntegrityError as exc: raise TenantRepositoryConflict("record ID already exists for this tenant") from exc
            if idempotency_key is not None:
                c.execute("INSERT INTO tenant_idempotency VALUES(?,?,?,?,?)",(tenant,idempotency_key,record_id,digest,now))
            c.commit(); return True
        except Exception:
            if c.in_transaction: c.rollback()
            raise
        finally: c.close()
    def get_record(self, context: TenantContext, record_id: str) -> dict[str,Any]|None:
        tenant=_context(context); record_id=_key(record_id,"record_id"); c=self._connect()
        try:
            r=c.execute("SELECT record_id,payload_json,payload_sha256,created_at FROM tenant_records WHERE tenant_id=? AND record_id=?",(tenant,record_id)).fetchone()
            if r is None: return None
            return {"record_id":r["record_id"],"payload":json.loads(r["payload_json"]),"payload_sha256":r["payload_sha256"],"created_at":r["created_at"]}
        finally: c.close()
    def list_records(self, context: TenantContext, *, limit: int=50) -> list[dict[str,Any]]:
        tenant=_context(context)
        if isinstance(limit,bool) or not isinstance(limit,int) or not 1<=limit<=100: raise ValueError("limit must be an integer from 1 to 100")
        c=self._connect()
        try:
            rows=c.execute("SELECT record_id,payload_json,payload_sha256,created_at FROM tenant_records WHERE tenant_id=? ORDER BY created_at DESC,record_id LIMIT ?",(tenant,limit)).fetchall()
            return [{"record_id":r["record_id"],"payload":json.loads(r["payload_json"]),"payload_sha256":r["payload_sha256"],"created_at":r["created_at"]} for r in rows]
        finally: c.close()
