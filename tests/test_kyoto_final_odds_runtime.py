import copy,io,json,tempfile,unittest,zipfile
from datetime import datetime,timezone
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from diagnostics.kyoto_final_odds_runtime import (
    REPO,PARENT,WORKFLOW,MARKETS,FINAL,BoundedTransport,capture_day,
    open_archive,previous_markets,replay_race,flat,run_identity
)
from diagnostics.kyoto_final_odds_route import seed_from_result,FinalOddsRejected
from diagnostics.kyoto_nov15_encrypted_evidence import encrypt_evidence,decrypt_evidence
from tests.test_kyoto_final_odds_route import result_source,metadata,menu,market,DAY,STAMP,HOST,URL
KEY="a"*64
HEAD="b"*40
def source(race):
    raw=result_source().replace("1レース".encode("cp932"),f"{race}レース".encode("cp932")).replace(b"pw151ouS12301",f"pw151ouS123{race:02d}".encode())
    meta=metadata(raw)
    return {"raw":raw,"meta":meta,"seed":seed_from_result(raw,meta,DAY,race),
            "source":{"run_id":21,"artifact_id":22,"archive_sha256":"c"*64,"workflow_head_sha":HEAD}}
def page(body,url,token):
    return {"raw":body,"sha256":sha256(body).hexdigest(),"bytes":len(body),"captured_at_utc":STAMP,
            "requested_url":url,"response_url":url,"observed_action_token":token,"method":"POST"}
class FixtureTransport:
    def __init__(self,fail=None):self.fail=fail;self.count=0;self.blocked=False;self.calls=[];self.race=1
    def __call__(self,channel,url,*,cname,referer):
        self.count+=1;self.calls.append(cname)
        if "pw151ouS" in cname:
            self.race=int(cname.split("Z/")[0][-10:-8]);body=menu()
            body=body.replace(b"pw15q12301",f"pw15q123{self.race:02d}".encode()).replace(b"pw15b12301",f"pw15b123{self.race:02d}".encode())
        else:
            m="quinella" if "pw15q" in cname else "bracket_quinella"
            if self.fail and (self.race,m)==self.fail[:2]:
                status=self.fail[2]
                if status==429:self.blocked=True
                raise HTTPError(url,status,"injected",{},None)
            body=market(m)
        body=body.replace("1レース".encode("cp932"),f"{self.race}レース".encode("cp932"))
        return page(body,url,cname)
def run(rid,workflow=WORKFLOW):
    return {"id":rid,"head_branch":"main","head_repository":{"full_name":REPO},"head_sha":HEAD,
            "path":".github/workflows/"+workflow,"created_at":"2026-11-28T13:00:00Z","status":"completed",
            "event":"workflow_run" if workflow==WORKFLOW else "workflow_dispatch"}
def zipped(path):
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,"w") as z:
        for name in ("manifest.json","originals.tar.gz.aesgcm"):z.write(path/name,name)
    return buf.getvalue()
def fixture_api(blob,rid=31,workflow=WORKFLOW):
    rr=run(rid,workflow);name=f"kyoto-{'final-odds' if workflow==WORKFLOW else 'postrace'}-{rid}-{DAY}"
    a={"id":32,"name":name,"expired":False,"size_in_bytes":len(blob),"digest":"sha256:"+sha256(blob).hexdigest(),
       "workflow_run":{"id":rid,"head_sha":HEAD}}
    def get(path):
        if path==f"actions/runs/{rid}":return copy.deepcopy(rr)
        if path.startswith(f"actions/runs/{rid}/artifacts"):return {"total_count":1,"artifacts":[copy.deepcopy(a)]}
        if path.startswith(f"actions/workflows/{workflow}/runs"):return {"total_count":1,"workflow_runs":[copy.deepcopy(rr)]}
        raise AssertionError(path)
    return get,a
class RuntimeTests(unittest.TestCase):
    def test_local_failure_retains_other_market_and_other_race(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"capture";f=FixtureTransport((1,"quinella",404))
            got=capture_day(root,DAY,{1:source(1),2:source(2)},{},f,parent_run=21)
            self.assertEqual(len(got["races"]),12)
            self.assertEqual(got["current_observed_markets"],3,got)
            self.assertEqual(got["races"]["1"]["current_markets"]["bracket_quinella"]["state"],FINAL)
            self.assertEqual(got["races"]["2"]["current_markets"]["quinella"]["state"],FINAL)
            self.assertTrue((root/flat(1,"bracket_quinella.html")).is_file())
            self.assertFalse(got["global_stop"]);self.assertEqual(f.count,6)
            self.assertEqual(got["prestart_credit"],0);self.assertFalse(got["settlement_authorized"])
    def test_refusal_is_shared_and_prior_retained(self):
        with tempfile.TemporaryDirectory() as tmp:
            f=FixtureTransport((1,"quinella",429))
            prior={(2,"quinella"):{"source_sha256":"d"*64}}
            got=capture_day(Path(tmp)/"capture",DAY,{1:source(1),2:source(2)},prior,f,parent_run=21)
            self.assertEqual(f.count,2);self.assertTrue(got["global_stop"])
            self.assertEqual(got["races"]["2"]["prior_markets"]["quinella"],prior[(2,"quinella")])
            self.assertEqual(got["races"]["2"]["state"],"SHARED_SOURCE_STOP_RETAIN_PRIOR")
    def test_verified_prior_market_supplements_only_remaining_and_replay_is_byte_bound(self):
        with tempfile.TemporaryDirectory() as tmp,patch("diagnostics.kyoto_nov15_encrypted_evidence.DAY",DAY):
            root=Path(tmp);selected={1:source(1)};all_seeds={(21,1):selected[1]}
            old=root/"old";f=FixtureTransport((1,"quinella",503))
            got=capture_day(old,DAY,selected,{},f,parent_run=21)
            self.assertEqual(got["current_observed_markets"],1)
            replay=replay_race(old,DAY,1,selected[1],out=root/"replayed")
            self.assertEqual(set(replay),{"bracket_quinella"})
            sealed=root/"sealed";encrypt_evidence(old,sealed,key_hex=KEY,repo=REPO,run_id=31)
            blob=zipped(sealed);get,a=fixture_api(blob)
            received=root/"prior";received.mkdir()
            prior,errors=previous_markets(received,DAY,"33",KEY,selected,all_seeds,get=get,fetch_zip=lambda aid:blob)
            self.assertEqual(set(prior),{(1,"bracket_quinella")},errors)
            self.assertEqual(prior[(1,"bracket_quinella")]["artifact_id"],32)
            f=FixtureTransport();new=capture_day(root/"new",DAY,selected,prior,f,parent_run=21)
            self.assertEqual(new["reused_markets"],1);self.assertEqual(new["current_observed_markets"],1)
            self.assertEqual(f.count,2);self.assertFalse(any("pw15b" in token for token in f.calls))
            bad=root/"bad";bad.mkdir()
            changed=copy.deepcopy(selected);changed[1]["seed"]["seed_sha256"]="0"*64
            self.assertEqual(previous_markets(bad,DAY,"33",KEY,changed,all_seeds,get=get,fetch_zip=lambda aid:blob)[0],{})
            (old/flat(1,"bracket_quinella.html")).write_bytes(b"tampered")
            with self.assertRaises(FinalOddsRejected):replay_race(old,DAY,1,selected[1],out=root/"bad_replay")
            with self.assertRaisesRegex(FinalOddsRejected,"archive_zip_digest"):
                open_archive(root/"tamper",DAY,31,WORKFLOW,KEY,get=get,fetch_zip=lambda aid:blob[:-1]+b"x")
    def test_missing_seed_never_issues_requests(self):
        with tempfile.TemporaryDirectory() as tmp:
            f=FixtureTransport();v=capture_day(Path(tmp)/"capture",DAY,{}, {},f,parent_run=21)
            self.assertEqual(f.count,0);self.assertTrue(all(r["state"]=="NO_AUTHENTICATED_RESULT_SEED" for r in v["races"].values()))
    def test_source_transport_cap_and_refusal_not_acquisition_clock(self):
        class Pacer:
            def before_request(self):pass
        stamp=datetime.fromisoformat(STAMP.replace("Z","+00:00"))
        def invoke(status=None,cap=1,clock=lambda:stamp):
            calls=[]
            def request(opener,channel,url,**kw):
                calls.append(kw)
                if status:raise HTTPError(url,status,"injected",{},None)
                return {"ok":True}
            t=BoundedTransport(DAY,clock=clock,pacer=Pacer(),request=request,cap=cap)
            return t,calls
        url=HOST+"/JRADB/accessO.html"
        call=lambda t:t("PC",url,cname="pw15abc/AA",referer=URL)
        t,c=invoke();self.assertEqual(call(t),{"ok":True})
        with self.assertRaises(FinalOddsRejected):call(t)
        self.assertEqual(len(c),1);self.assertTrue(t.blocked)
        for status,blocked in ((404,False),(429,True)):
            t,c=invoke(status=status,cap=2)
            with self.assertRaises(HTTPError):call(t)
            self.assertEqual(t.blocked,blocked)
        t,c=invoke(clock=lambda:datetime(2026,11,29,0,tzinfo=timezone.utc))
        self.assertEqual(call(t),{"ok":True})
        self.assertEqual(len(c),1)
    def test_generic_explicit_meeting_identity_accepts_delayed_run(self):
        from diagnostics.kyoto_final_odds_runtime import GENERIC_PARENT,GENERIC_FINAL
        for workflow,title in [(GENERIC_PARENT,"kyoto-meeting:20270104:postrace:utc-1000"),(GENERIC_FINAL,"kyoto-final-odds:20270104:source-31")]:
            row=run(31,workflow);row.update(event="workflow_dispatch",display_title=title,created_at="2027-01-06T00:00:00Z")
            self.assertEqual(run_identity(row,31,"20270104",workflow),row)
            with self.assertRaises(FinalOddsRejected):run_identity(row,31,"20270105",workflow)
    def test_run_identity_wrong_branch_or_day(self):
        for key,value in (("head_branch","candidate"),("created_at","2026-11-29T13:00:00Z"),("path",".github/workflows/other.yml")):
            row=run(31);row[key]=value
            with self.assertRaises(FinalOddsRejected):run_identity(row,31,DAY,WORKFLOW)
if __name__=="__main__":unittest.main()
