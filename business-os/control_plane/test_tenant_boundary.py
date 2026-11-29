import unittest
import uuid

from identity_boundary import IdentityBoundary
from tenant_boundary import (
    TenantBoundaryError,
    TenantContext,
    require_tenant_access,
    resolve_tenant_context,
)


NOW = 1_800_000_000.0
TENANT_A = "11111111-1111-4111-8111-111111111111"
TENANT_B = "22222222-2222-4222-8222-222222222222"


class TenantBoundaryTests(unittest.TestCase):
    def setUp(self):
        claims = {
            "iss": "https://identity.example.test/",
            "sub": "operator-1",
            "aud": ["business-os-api"],
            "jti": "token-tenant-test",
            "iat": NOW - 60,
            "nbf": NOW - 60,
            "exp": NOW + 600,
            "scope": "business-os:read",
            "roles": ["business-os:operator"],
        }
        self.principal = IdentityBoundary(
            token_verifier=lambda _token: claims,
            expected_issuer="https://identity.example.test/",
            expected_audience="business-os-api",
            clock=lambda: NOW,
        ).authenticate("Bearer signed-test-token")

    def test_resolves_tenant_only_from_verified_issuer_and_subject(self):
        calls = []
        context = resolve_tenant_context(
            self.principal,
            lambda issuer, subject: calls.append((issuer, subject)) or TENANT_A,
        )
        self.assertEqual(context.tenant_id, TENANT_A)
        self.assertEqual(context.actor_id, "operator-1")
        self.assertEqual(
            calls, [("https://identity.example.test/", "operator-1")]
        )

    def test_rejects_missing_membership(self):
        with self.assertRaises(TenantBoundaryError):
            resolve_tenant_context(self.principal, lambda *_: None)

    def test_rejects_membership_lookup_failure(self):
        def unavailable(*_):
            raise OSError("membership database unavailable")
        with self.assertRaises(TenantBoundaryError):
            resolve_tenant_context(self.principal, unavailable)

    def test_rejects_unverified_principal_and_missing_resolver(self):
        for principal, resolver in (
            (object(), lambda *_: TENANT_A),
            (self.principal, None),
        ):
            with self.subTest(principal=principal, resolver=resolver):
                with self.assertRaises(TenantBoundaryError):
                    resolve_tenant_context(principal, resolver)

    def test_rejects_malformed_non_uuid_and_noncanonical_tenant_ids(self):
        for tenant in ("", "tenant-a", str(uuid.uuid4()).upper(), None, 42):
            with self.subTest(tenant=tenant), self.assertRaises(TenantBoundaryError):
                resolve_tenant_context(self.principal, lambda *_: tenant)

    def test_allows_exact_same_tenant_resource(self):
        context = TenantContext(TENANT_A, self.principal.issuer, self.principal.subject)
        require_tenant_access(context, TENANT_A)

    def test_rejects_cross_tenant_resource(self):
        context = TenantContext(TENANT_A, self.principal.issuer, self.principal.subject)
        with self.assertRaises(TenantBoundaryError):
            require_tenant_access(context, TENANT_B)

    def test_rejects_untrusted_or_malformed_context(self):
        with self.assertRaises(TenantBoundaryError):
            require_tenant_access({"tenant_id": TENANT_A}, TENANT_A)
        with self.assertRaises(TenantBoundaryError):
            require_tenant_access(
                TenantContext("not-a-uuid", self.principal.issuer, self.principal.subject),
                TENANT_A,
            )


if __name__ == "__main__":
    unittest.main()
