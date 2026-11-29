import stat, tempfile, unittest
from pathlib import Path
from identity_boundary import IdentityBoundary
from tenant_boundary import resolve_tenant_context
from tenant_sqlite_repository import TenantRepositoryConflict, TenantSQLiteRepository
NOW=1800000000.0
A="11111111-1111-4111-8111-111111111111"; B="22222222-2222-4222-8222-222222222222"
class TenantSQLiteRepositoryTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(); self.path=Path(self.tmp.name)/"tenant.sqlite3"; self.repo=TenantSQLiteRepository(self.path)
  claims={"iss":"https://identity.example.test/","sub":"tenant-user","aud":["business-os-api"],"jti":"repo-test","iat":NOW-60,"nbf":NOW-60,"exp":NOW+600,"scope":"business-os:read business-os:artifact:write","roles":["business-os:operator"]}
  p=IdentityBoundary(token_verifier=lambda _:claims,expected_issuer=claims["iss"],expected_audience="business-os-api",clock=lambda:NOW).authenticate("Bearer signed-token")
  self.a=resolve_tenant_context(p,lambda *_:{"tenant_id":A,"role":"operator"}); self.b=resolve_tenant_context(p,lambda *_:{"tenant_id":B,"role":"operator"}); self.viewer=resolve_tenant_context(p,lambda *_:{"tenant_id":A,"role":"viewer"}); self.p=p
 def tearDown(self): self.tmp.cleanup()
 def test_viewer_cannot_create_records(self):
  from tenant_boundary import TenantBoundaryError
  with self.assertRaises(TenantBoundaryError): self.repo.create_record(self.viewer,"blocked",{"v":1})
  self.assertIsNone(self.repo.get_record(self.a,"blocked"))
 def test_private_file_permissions(self): self.assertEqual(stat.S_IMODE(self.path.stat().st_mode),0o600)
 def test_owner_only_reads_and_lists(self):
  self.repo.create_record(self.a,"r1",{"secret":"A"}); self.assertEqual(self.repo.get_record(self.a,"r1")["payload"],{"secret":"A"})
  self.assertIsNone(self.repo.get_record(self.b,"r1")); self.assertEqual(self.repo.list_records(self.b),[])
 def test_same_record_id_isolated_by_tenant(self):
  self.repo.create_record(self.a,"shared",{"v":"A"}); self.repo.create_record(self.b,"shared",{"v":"B"})
  self.assertEqual(self.repo.get_record(self.a,"shared")["payload"]["v"],"A"); self.assertEqual(self.repo.get_record(self.b,"shared")["payload"]["v"],"B")
 def test_idempotency_is_tenant_scoped_and_exact_replay_only(self):
  self.assertTrue(self.repo.create_record(self.a,"a1",{"v":1},idempotency_key="same"))
  self.assertTrue(self.repo.create_record(self.b,"b1",{"v":2},idempotency_key="same"))
  self.assertFalse(self.repo.create_record(self.a,"a1",{"v":1},idempotency_key="same"))
  with self.assertRaises(TenantRepositoryConflict): self.repo.create_record(self.a,"a1",{"v":2},idempotency_key="same")
  with self.assertRaises(TenantRepositoryConflict): self.repo.create_record(self.a,"a2",{"v":1},idempotency_key="same")
 def test_duplicate_record_id_within_tenant_rejected(self):
  self.repo.create_record(self.a,"r",{"v":1})
  with self.assertRaises(TenantRepositoryConflict): self.repo.create_record(self.a,"r",{"v":2})
 def test_forged_context_rejected(self):
  from tenant_boundary import TenantContext, TenantBoundaryError
  with self.assertRaises(TenantBoundaryError): self.repo.list_records(TenantContext(A,self.p.issuer,self.p.subject,"operator"))
 def test_list_limit_is_bounded(self):
  for v in (0,101,True,"10"):
   with self.subTest(limit=v),self.assertRaises(ValueError): self.repo.list_records(self.a,limit=v)
 def test_symlink_parent_rejected(self):
  actual=Path(self.tmp.name)/"actual"; actual.mkdir(mode=0o700); alias=Path(self.tmp.name)/"alias"; alias.symlink_to(actual,target_is_directory=True)
  with self.assertRaises(ValueError): TenantSQLiteRepository(alias/"data.sqlite3")
if __name__=="__main__": unittest.main()
