"""Fail-closed tenant resolution for the Business OS control plane.

The tenant resolver is a trusted server-side membership lookup. Never resolve
tenant ownership from request JSON, URL parameters, headers, or agent output.
This module does not query a database or provide production membership storage.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import hmac
import uuid
from typing import Callable

if __package__:
    from .identity_boundary import VerifiedPrincipal
else:
    from identity_boundary import VerifiedPrincipal


_CONTEXT_SEAL = object()


class TenantBoundaryError(RuntimeError):
    """Tenant membership is missing, ambiguous, malformed, or unauthorized."""


@dataclass(frozen=True)
class TenantContext:
    """Immutable tenant and actor identity resolved from a verified principal."""

    tenant_id: str
    issuer: str
    actor_id: str
    _seal: object = field(default=None, repr=False, compare=False)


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


def resolve_tenant_context(
    principal: VerifiedPrincipal,
    membership_lookup: Callable[[str, str], str | None],
) -> TenantContext:
    """Resolve exactly one tenant through a trusted issuer+subject membership lookup.

    The lookup must read authoritative server-side membership state, reject
    disabled memberships, and return None for zero or ambiguous memberships.
    Multi-tenant users must select a tenant through a separately authenticated
    membership-selection flow; this resolver intentionally fails closed.
    """
    if not isinstance(principal, VerifiedPrincipal):
        raise TenantBoundaryError("verified principal required")
    if not callable(membership_lookup):
        raise TenantBoundaryError("trusted membership lookup required")
    try:
        tenant_id = membership_lookup(principal.issuer, principal.subject)
    except Exception as exc:
        raise TenantBoundaryError("tenant membership lookup unavailable") from exc
    if tenant_id is None:
        raise TenantBoundaryError("active tenant membership required")
    if (
        not isinstance(principal.issuer, str)
        or not principal.issuer.strip()
        or len(principal.issuer) > 2048
        or not isinstance(principal.subject, str)
        or not principal.subject.strip()
        or len(principal.subject) > 256
    ):
        raise TenantBoundaryError("verified principal identity is malformed")
    return TenantContext(
        tenant_id=_canonical_tenant_id(tenant_id),
        issuer=principal.issuer,
        actor_id=principal.subject,
        _seal=_CONTEXT_SEAL,
    )


def require_tenant_access(context: TenantContext, resource_tenant_id: str) -> None:
    """Reject cross-tenant resource access; caller must apply this to every row."""
    if not isinstance(context, TenantContext) or context._seal is not _CONTEXT_SEAL:
        raise TenantBoundaryError("trusted resolved tenant context required")
    context_tenant_id = _canonical_tenant_id(context.tenant_id)
    if (
        not isinstance(context.issuer, str)
        or not context.issuer.strip()
        or len(context.issuer) > 2048
        or not isinstance(context.actor_id, str)
        or not context.actor_id.strip()
        or len(context.actor_id) > 256
    ):
        raise TenantBoundaryError("tenant context identity is malformed")
    resource_id = _canonical_tenant_id(resource_tenant_id)
    if not hmac.compare_digest(context_tenant_id, resource_id):
        raise TenantBoundaryError("resource belongs to a different tenant")
