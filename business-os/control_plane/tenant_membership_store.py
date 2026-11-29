"""Private local membership registry prototype; not a production identity service."""
from __future__ import annotations
from datetime import datetime, timezone
import os, sqlite3, stat, uuid
from pathlib import Path

if __package__:
    from .tenant_boundary import TenantBoundaryError
else:
    from tenant_boundary import TenantBoundaryError

TENANT_ROLES=frozenset({"owner","admin","operator","viewer"})

def _identity(value: object, label: str, maximum: int) -> str:
    if not isinstance(value,str) or not value.strip() or value!=value.strip() or len(value)>maximum:
        raise ValueError(f"{label} is invalid")
    return value

def _tenant_id(value: object) -> str:
    if not isinstance(value,str) or len(value)!=36:
        raise ValueError("tenant_id must be a canonical UUID")
    try: parsed=str(uuid.UUID(value))
    except (ValueError,TypeError,AttributeError) as exc: raise ValueError("tenant_id must be a canonical UUID") from exc
    if parsed!=value: raise ValueError("tenant_id must be a canonical lowercase UUID")
    return parsed

class SQLiteTenantMembershipStore:
    """Single-host membership registry. Provisioning calls must be trusted server operations."""
    def __init__(self,db_path: str|Path):
        db=Path(db_path)
        if str(db_path)==":memory:" or not db.is_absolute() or ".." in db.parts: raise ValueError("db_path must be persistent, absolute and traversal-free")
        cur=Path(db.anchor)
        for part in db.parts[1:]:
            cur=cur/part
            if cur.is_symlink(): raise ValueError("symlink path components are forbidden")
        db.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
        if stat.S_IMODE(db.parent.stat().st_mode)&0o077: raise ValueError("database directory must be private")
        existed=db.exists()
        if existed and (not db.is_file() or stat.S_IMODE(db.stat().st_mode)&0o077): raise ValueError("existing database must be a private regular file")
        self.db_path=str(db); self._initialize()
        if not existed: os.chmod(self.db_path,0o600)
    def _connect(self):
        c=sqlite3.connect(self.db_path,timeout=10,isolation_level=None)
        c.row_factory=sqlite3.Row; c.execute("PRAGMA foreign_keys=ON"); c.execute("PRAGMA busy_timeout=10000"); c.execute("PRAGMA synchronous=FULL")
        return c
    def _initialize(self):
        c=self._connect()
        try:
            c.execute("PRAGMA journal_mode=WAL")
            c.execute("""CREATE TABLE IF NOT EXISTS tenant_memberships(
              issuer TEXT NOT NULL, subject TEXT NOT NULL, tenant_id TEXT NOT NULL,
              role TEXT NOT NULL CHECK(role IN ('owner','admin','operator','viewer')),
              active INTEGER NOT NULL CHECK(active IN (0,1)), created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL, PRIMARY KEY(issuer,subject,tenant_id))""")
            c.execute("CREATE INDEX IF NOT EXISTS tenant_membership_lookup_idx ON tenant_memberships(issuer,subject,active)")
        finally: c.close()
    def add_membership(self,issuer: str,subject: str,tenant_id: str,role: str="operator") -> None:
        issuer=_identity(issuer,"issuer",2048); subject=_identity(subject,"subject",256); tenant_id=_tenant_id(tenant_id)
        if role not in TENANT_ROLES: raise ValueError("unsupported tenant membership role")
        now=datetime.now(timezone.utc).isoformat(); c=self._connect()
        try:
            c.execute("BEGIN IMMEDIATE")
            c.execute("INSERT INTO tenant_memberships VALUES(?,?,?,?,1,?,?)",(issuer,subject,tenant_id,role,now,now))
            c.commit()
        except sqlite3.IntegrityError as exc:
            if c.in_transaction: c.rollback()
            raise ValueError("membership already exists") from exc
        except Exception:
            if c.in_transaction: c.rollback()
            raise
        finally: c.close()
    def set_membership_active(self,issuer: str,subject: str,tenant_id: str,active: bool) -> None:
        issuer=_identity(issuer,"issuer",2048); subject=_identity(subject,"subject",256); tenant_id=_tenant_id(tenant_id)
        if not isinstance(active,bool): raise ValueError("active must be boolean")
        c=self._connect()
        try:
            c.execute("BEGIN IMMEDIATE")
            cur=c.execute("UPDATE tenant_memberships SET active=?,updated_at=? WHERE issuer=? AND subject=? AND tenant_id=?",(int(active),datetime.now(timezone.utc).isoformat(),issuer,subject,tenant_id))
            if cur.rowcount!=1: raise ValueError("membership not found")
            c.commit()
        except Exception:
            if c.in_transaction: c.rollback()
            raise
        finally: c.close()
    def lookup_active_membership(self,issuer: str,subject: str) -> dict|None:
        issuer=_identity(issuer,"issuer",2048); subject=_identity(subject,"subject",256); c=self._connect()
        try:
            rows=c.execute("SELECT tenant_id,role FROM tenant_memberships WHERE issuer=? AND subject=? AND active=1",(issuer,subject)).fetchall()
            if not rows: return None
            if len(rows)!=1: raise TenantBoundaryError("multiple active tenant memberships require an explicit tenant-selection flow")
            return {"tenant_id":_tenant_id(rows[0]["tenant_id"]),"role":rows[0]["role"]}
        finally: c.close()
    def lookup_active_tenant(self,issuer: str,subject: str) -> str|None:
        membership=self.lookup_active_membership(issuer,subject)
        return membership["tenant_id"] if membership else None
