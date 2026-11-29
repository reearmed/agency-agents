"""Fail-closed tenant resolution for the Business OS control plane."""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import hmac
import secrets
import uuid
from typing import Callable, Mapping

if __package__:
    from .identity_boundary import VerifiedPrincipal
else:
    from identity_boundary import VerifiedPrincipal

_CONTEXT_KEY = secrets.token_bytes(32)
_ALLOWED_ROLES = frozenset({"owner", "admin", "operator", "viewer"})
_WRITE_ROLES = frozenset({"owner", "admin", "operator"})


class TenantBoundaryError(RuntimeError):
    """Tenant membership is missing, ambiguous, malformed, or unauthorized."""


@dataclass(frozen=True)
class TenantContext:
    """Immutable tenant and actor identity resolved from trusted membership."""

    tenant_id: str
    issuer: str
    actor_id: str
    membership_role: str
    _seal: bytes = field(default=b"", repr=False, compare=False)


def _canonical_tenant_id(value: object) -> str:
    if not isinstance(value, str) or len(value) > 36:
        raise TenantBoundaryError("tenant membership did not return a UUID")
    try:
        parsed = uuid.UUID(value)
    except (ValueError, AttributeError, TypeError) as exc:
        raise TenantBoundaryError("tenant membership did not return a UUID") from exc
    canonical = str(parsed)
    if value != canonical:
        raise TenantBoundaryError("tenant identifier must use canonical UUID form")
    return canonical


def _signature(tenant_id: str, issuer: str, actor_id: str, role: str) -> bytes:
    message = "\\0".join((tenant_id, issuer, actor_id, role)).encode("utf-8")
    return hmac.new(_CONTEXT_KEY, message, hashlib.sha256).digest()


def resolve_tenant_context(
    principal: VerifiedPrincipal,
    membership_lookup: Callable[[str, str], Mapping[str, str] | None],
) -> TenantContext:
    """Resolve one active tenant and role using a trusted issuer+subject lookup."""
    if not isinstance(principal, VerifiedPrincipal):
        raise TenantBoundaryError("verified principal required")
    if not callable(membership_lookup):
        raise TenantBoundaryError("trusted membership lookup required")
    try:
        membership = membership_lookup(principal.issuer, principal.subject)
    except Exception as exc:
        raise TenantBoundaryError("tenant membership lookup unavailable") from exc
    if membership is None:
        raise TenantBoundaryError("active tenant membership required")
    if not isinstance(membership, Mapping) or set(membership) != {"tenant_id", "role"}:
        raise TenantBoundaryError("membership must provide exactly tenant_id and role")
    tenant_id = _canonical_tenant_id(membership["tenant_id"])
    role = membership["role"]
    if not isinstance(role, str) or role not in _ALLOWED_ROLES:
        raise TenantBoundaryError("active tenant membership has an invalid role")
    if (
        not isinstance(principal.issuer, str)
        or not principal.issuer.strip()
        or len(principal.issuer) > 2048
        or not isinstance(principal.subject, str)
        or not principal.subject.strip()
        or len(principal.subject) > 256
    ):
        raise TenantBoundaryError("verified principal identity is malformed")
    seal = _signature(tenant_id, principal.issuer, principal.subject, role)
    return TenantContext(tenant_id, principal.issuer, principal.subject, role, seal)


def _validate_context(context: TenantContext) -> None:
    if not isinstance(context, TenantContext):
        raise TenantBoundaryError("trusted resolved tenant context required")
    tenant_id = _canonical_tenant_id(context.tenant_id)
    if (
        not isinstance(context.issuer, str)
        or not context.issuer.strip()
        or len(context.issuer) > 2048
        or not isinstance(context.actor_id, str)
        or not context.actor_id.strip()
        or len(context.actor_id) > 256
        or not isinstance(context.membership_role, str)
        or context.membership_role not in _ALLOWED_ROLES
        or not isinstance(context._seal, bytes)
    ):
        raise TenantBoundaryError("tenant context fields are malformed")
    expected = _signature(tenant_id, context.issuer, context.actor_id, context.membership_role)
    if not hmac.compare_digest(context._seal, expected):
        raise TenantBoundaryError("tenant context was forged or modified")


def require_tenant_access(context: TenantContext, resource_tenant_id: str) -> None:
    """Reject forged context and cross-tenant resource access."""
    _validate_context(context)
    resource_id = _canonical_tenant_id(resource_tenant_id)
    if not hmac.compare_digest(context.tenant_id, resource_id):
        raise TenantBoundaryError("resource belongs to a different tenant")


def require_tenant_role(context: TenantContext, allowed_roles: frozenset[str] | set[str]) -> None:
    """Require a trusted tenant role for a specific operation."""
    _validate_context(context)
    if (
        not isinstance(allowed_roles, (set, frozenset))
        or not allowed_roles
        or not allowed_roles <= _ALLOWED_ROLES
    ):
        raise TenantBoundaryError("invalid server-owned tenant role policy")
    if context.membership_role not in allowed_roles:
        raise TenantBoundaryError("tenant membership role is not authorized for this operation")


def require_tenant_write(context: TenantContext) -> None:
    """Writes are limited to owner, admin and operator; viewers are read-only."""
    require_tenant_role(context, _WRITE_ROLES)
