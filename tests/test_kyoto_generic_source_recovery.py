import hashlib,io,json,tempfile,unittest,zipfile
from pathlib import Path
from diagnostics.kyoto_generic_source_recovery import identity,exact_inventory,recover,REPO,SOURCE,CONDITION
def run(path=CONDITION,title="kyoto-condition:20270104:utc-2330"):
    return {"id":9,"head_repository":{"full_name":REPO},"head_branch":"main","event":"workflow_dispatch","status":"completed","conclusion":"failure","head_sha":"a"*40,"path":".github/workflows/"+path,"display_title":title}
def bundle():
    o=io.BytesIO()
    with zipfile.ZipFile(o,"w") as z:
        z.writestr("manifest.json","{}");z.writestr("originals.tar.gz.aesgcm",b"cipher")
    return o.getvalue()
def item(lane,blob,rid=9):
    return {"id":10 if lane in ("moisture","pc") else 11,"name":f"kyoto-{lane}-{rid}-20270104",
        "digest":"sha256:"+hashlib.sha256(blob).hexdigest(),"size_in_bytes":len(blob),"expired":False,"workflow_run":{"id":rid}}
class GenericRecovery(unittest.TestCase):
    def test_identity_and_scope(self):
        self.assertEqual(identity(run(),9),("20270104",("moisture","cushion")))
        self.assertEqual(identity(run(SOURCE,"kyoto-meeting:20270104:daytime:utc-0015"),9)[1],("pc","sp"))
        for delta in ({"head_branch":"candidate"},{"event":"pull_request"},{"status":"in_progress"},{"display_title":"kyoto-condition:20270230"},{"path":".github/workflows/other.yml"}):
            with self.assertRaises(ValueError):identity({**run(),**delta},9)
    def test_partial_original_reopened_without_other_lane(self):
        blob=bundle();a=item("moisture",blob)
        def gather(day,**kw):
            found=kw["api"](f"repos/{REPO}/actions/artifacts?per_page=100&page=1")
            self.assertEqual(found["artifacts"],[a])
            with tempfile.TemporaryDirectory() as d:
                kw["download"](9,a["name"],Path(d))
                self.assertEqual((Path(d)/"originals.tar.gz.aesgcm").read_bytes(),b"cipher")
            with self.assertRaises(ValueError):kw["api"](f"repos/{REPO}/actions/runs/99")
            return {"archive_receipts":[{"lane":"moisture","authenticated_originals":True}],"github_run_listing_complete":True}
        v=recover(9,run(),{"total_count":1,"artifacts":[a]},gather=gather,key="key",api=None,fetch_zip=lambda i:blob,deadline=1)
        self.assertEqual(v["lane_status"]["moisture"]["state"],"AUTHENTICATED_ORIGINAL_REPLAYED")
        self.assertEqual(v["lane_status"]["cushion"]["state"],"ARTIFACT_ABSENT")
        self.assertFalse(v["replay"]["github_run_listing_complete"])
    def test_wrong_digest_and_duplicate_are_local(self):
        blob=bundle();a=item("pc",blob);b=item("sp",blob)
        found,errors=exact_inventory({"total_count":3,"artifacts":[a,a,b]},9,"20270104",("pc","sp"))
        self.assertEqual(set(found),{"sp"});self.assertEqual(errors["pc"],"ARTIFACT_AMBIGUOUS")
        def gather(day,**kw):
            with tempfile.TemporaryDirectory() as d:
                with self.assertRaisesRegex(ValueError,"artifact_zip_digest"):kw["download"](9,a["name"],Path(d))
            return {"archive_receipts":[]}
        v=recover(9,run(SOURCE,"kyoto-meeting:20270104:daytime"),{"total_count":2,"artifacts":[a,b]},gather=gather,key="key",api=None,fetch_zip=lambda i:b"wrong",deadline=1)
        self.assertEqual(v["lane_status"]["pc"]["state"],"ORIGINAL_REPLAY_UNESTABLISHED")
        self.assertEqual(v["source_network_requests"],0)

    def test_archive_fetch_reuse_and_scope(self):
        blob=bundle();a=item("pc",blob);calls=[]
        def gather(day,**kw):
            with tempfile.TemporaryDirectory() as d:
                p=Path(d)
                for i in range(2):
                    folder=p/str(i);folder.mkdir()
                    kw["download"](9,a["name"],folder)
                with self.assertRaises(ValueError):
                    kw["read_archive"](day,"9","pc",999,p/"other","key")
            return {"archive_receipts":[]}
        v=recover(9,run(SOURCE,"kyoto-meeting:20270104:daytime"),{"total_count":1,"artifacts":[a]},
            gather=gather,key="key",api=None,fetch_zip=lambda i:calls.append(i) or blob,deadline=1)
        self.assertEqual(calls,[10])
        self.assertEqual(v["lane_status"]["pc"]["verified_archive_sha256"],a["digest"][7:])
        self.assertEqual(v["lane_status"]["pc"]["state"],"ORIGINAL_REPLAY_UNESTABLISHED")
        self.assertEqual(v["lane_status"]["sp"]["state"],"ARTIFACT_ABSENT")

    def test_incomplete_run_index_exact_siblings_remain_independent(self):
        from diagnostics.kyoto_generic_source_recovery import source_inventory
        blob=bundle();a=item("pc",blob);calls=[]
        def api(path):
            calls.append(path)
            if "&name=" not in path:return {"total_count":2,"artifacts":[a]}
            if "&name=kyoto-pc-" in path:return {"total_count":1,"artifacts":[a]}
            raise TimeoutError("simulated unavailable SP index")
        inventory,complete,errors=source_inventory(api,9,"20270104",("pc","sp"))
        self.assertFalse(complete);self.assertEqual(errors,{"sp":"ARTIFACT_INDEX_UNAVAILABLE"})
        self.assertEqual(inventory["artifacts"],[a])
        def gather(day,**kw):
            with tempfile.TemporaryDirectory() as d:kw["download"](9,a["name"],Path(d))
            return {"archive_receipts":[{"lane":"pc","authenticated_originals":True}]}
        got=recover(9,run(SOURCE,"kyoto-meeting:20270104:daytime"),inventory,gather=gather,
            key="key",api=api,fetch_zip=lambda i:blob,deadline=1,inventory_complete=complete,inventory_errors=errors)
        self.assertEqual(got["lane_status"]["pc"]["state"],"AUTHENTICATED_ORIGINAL_REPLAYED")
        self.assertEqual(got["lane_status"]["sp"]["state"],"ARTIFACT_INDEX_UNAVAILABLE")
        self.assertFalse(got["exact_run_inventory_complete"])
        self.assertFalse(got["replay"]["full_data_acquisition_certified"])
        self.assertEqual(len(calls),3)
