import tempfile, unittest
from pathlib import Path
from identity_boundary import VerifiedPrincipal
from tenant_boundary import TenantBoundaryError, resolve_tenant_context
from tenant_membership_store import SQLiteTenantMembershipStore
A="11111111-1111-4111-8111-111111111111"; B="22222222-2222-4222-8222-222222222222"
ISS="https://identity.example.test/"; SUB="member-1"
class MembershipStoreTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(); self.store=SQLiteTenantMembershipStore(Path(self.tmp.name)/"members.sqlite3")
 def tearDown(self): self.tmp.cleanup()
 def test_resolves_exactly_one_active_membership(self):
  self.store.add_membership(ISS,SUB,A,"admin")
  self.assertEqual(self.store.lookup_active_tenant(ISS,SUB),A)
  self.assertEqual(self.store.lookup_active_membership(ISS,SUB),{"tenant_id":A,"role":"admin"})
 def test_missing_membership_returns_none_and_resolver_fails_closed(self):
  principal=VerifiedPrincipal(issuer=ISS,subject=SUB,audience="business-os-api",token_id="membership-test",issued_at=1,expires_at=2,scopes=frozenset(),roles=frozenset())
  self.assertIsNone(self.store.lookup_active_tenant(ISS,SUB))
  with self.assertRaises(TenantBoundaryError): resolve_tenant_context(principal,self.store.lookup_active_membership)
 def test_disabled_membership_is_not_resolved(self):
  self.store.add_membership(ISS,SUB,A); self.store.set_membership_active(ISS,SUB,A,False)
  self.assertIsNone(self.store.lookup_active_tenant(ISS,SUB))
 def test_multiple_active_memberships_fail_closed(self):
  self.store.add_membership(ISS,SUB,A); self.store.add_membership(ISS,SUB,B)
  with self.assertRaises(TenantBoundaryError): self.store.lookup_active_tenant(ISS,SUB)
 def test_multiple_memberships_become_unambiguous_after_disable(self):
  self.store.add_membership(ISS,SUB,A); self.store.add_membership(ISS,SUB,B)
  self.store.set_membership_active(ISS,SUB,B,False)
  self.assertEqual(self.store.lookup_active_tenant(ISS,SUB),A)
 def test_duplicate_membership_rejected(self):
  self.store.add_membership(ISS,SUB,A)
  with self.assertRaises(ValueError): self.store.add_membership(ISS,SUB,A)
 def test_invalid_identity_role_and_tenant_rejected(self):
  for args in [(ISS,"",A,"operator"),(ISS,SUB,"NOT-UUID","operator"),(ISS,SUB,A,"superuser")]:
   with self.subTest(args=args),self.assertRaises(ValueError): self.store.add_membership(*args)
 def test_unknown_membership_cannot_be_activated_or_disabled(self):
  with self.assertRaises(ValueError): self.store.set_membership_active(ISS,SUB,A,True)
if __name__=="__main__": unittest.main()
