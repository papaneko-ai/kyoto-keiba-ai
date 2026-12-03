import unittest,copy
from diagnostics.kyoto_future_source_bridge import choose,materialize,finalize,ACT,REST,MASS,DELTA
from diagnostics.impl89_actual_prestart_features import observed
DAY="20270104";T="2027-01-04T00:00:00+00:00";START="2027-01-04T02:00:00+00:00"
def source(t=T,rid=1):return {"captured_at_utc":t,"run_id":rid,"source_sha256":"a"*64}
def slot():
    p=source()
    return {"ref":[1,2,"pc","b"*40,"c"*64],"errors":[],"races":{"1":{"race":1,"start_utc":START,"roster_digest":"d"*64,"card":p,
        "horses":{str(n):{"number":n,"frame":n,"name":str(n),"cancelled":False,"fields":{ACT:observed(2,p),REST:observed(20,p)},"profile_state":"SOURCE_NOT_ESTABLISHED"} for n in (1,2,3)},
        "weight_values":{"1":{MASS:480,DELTA:0}},"conditions":{"weather":"clear"}}}}
class Bridge(unittest.TestCase):
    def test_independent_cells(self):
        a=slot();b=copy.deepcopy(a);b["races"]["1"]["weight_values"]={"2":{MASS:460}}
        c,err=materialize([a,b],DAY);finalize(c)
        r=c[(DAY,1)];self.assertEqual(r["rows"][0]["values"][DELTA],0)
        self.assertEqual(r["rows"][1]["values"][MASS],460);self.assertNotIn(MASS,r["rows"][2]["values"])
        self.assertEqual(r["latest_feature_utc"],T);self.assertFalse(r["outcomes_included"])
    def test_conflict_local(self):
        a=slot();b=copy.deepcopy(a);b["races"]["1"]["weight_values"]={"1":{MASS:470},"2":{MASS:460}}
        c,err=materialize([a,b],DAY);r=c[(DAY,1)]
        self.assertNotIn(MASS,r["rows"][0]["values"]);self.assertEqual(r["rows"][1]["values"][MASS],460)
        self.assertEqual(r["rows"][0]["values"][DELTA],0)
    def test_selection(self):
        a=(1,source());b=(2,source("2027-01-04T01:00:00+00:00",2))
        self.assertEqual(choose([a,b]),b);self.assertEqual(choose([b,a]),b)
        self.assertIsNone(choose([a,(3,source())]))

    def test_saved_race_replay_failure_stays_local(self):
        import json,tempfile
        from pathlib import Path
        from unittest.mock import patch
        from diagnostics import impl89_actual_prestart_features as reader
        from diagnostics import kyoto_future_source_bridge as bridge
        ref=[1,2,"pc","b"*40,"c"*64]
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            raw=b"synthetic contract card"
            item={"original_sha256":reader.sha(raw),"state":"VERIFIED","start_time_jst":"11:00",
                "captured_at_utc":T,"runners":[{"number":1,"frame":1,"name":"A","profile_navigation":"exact",
                    "assigned_weight_kg":55}]}
            (root/"g03_receipt.json").write_text(json.dumps({"races":{str(n):item for n in (1,2,3)}}))
            for n in (1,3):(root/f"g03_official_racecard_{n:02d}.html").write_bytes(raw)
            with patch.object(reader,"verify_partial",return_value={"verified_race_numbers":[1,2,3]}),patch.object(reader,"candidates",return_value={}):
                result=reader.read_slot(root,ref,DAY)
            self.assertEqual(set(result["races"]),{"1","3"})
            self.assertEqual(result["races"]["3"]["horses"]["1"]["fields"]["assigned_weight_kg"]["value"],55)
            self.assertEqual(result["errors"],[{"race":2,"stage":"RACECARD_REPLAY_UNESTABLISHED","error_class":"FileNotFoundError"}])
            (root/"g03_official_racecard_01.html").write_bytes(b"corrupt")
            with patch.object(bridge,"read_slot",return_value=copy.deepcopy(result)):
                second=bridge.pc_slot(root,ref,DAY)
            self.assertEqual(set(second["races"]),{"3"})
            self.assertTrue(any(e["stage"]=="PC_CARD_REOPEN_UNESTABLISHED" and e["race"]==1 for e in second["errors"]))
    def test_prior_cache_authentication_failure_does_not_erase_peer(self):
        import base64,hashlib,tempfile
        from pathlib import Path
        from unittest.mock import patch
        from cryptography.exceptions import InvalidTag
        from diagnostics import kyoto_future_source_bridge as bridge
        from diagnostics import kyoto_future_packet_audit as audit
        workflow="impl99-future-source-bridge.yml"; raw=b"same trusted workflow"
        run=lambda n:{"id":n,"status":"completed","conclusion":"success","head_repository":{"full_name":bridge.REPO},
            "head_branch":"main","event":"workflow_run","path":".github/workflows/"+workflow,"head_sha":"a"*40}
        def fake_api(path):
            if "/actions/workflows/" in path:return {"total_count":2,"workflow_runs":[run(10),run(20)]}
            if "/contents/" in path:return {"content":base64.b64encode(raw).decode(),"sha":hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()}
            if "/artifacts?" in path:
                rid=int(path.split("/runs/")[1].split("/")[0])
                return {"total_count":1,"artifacts":[{"name":f"kyoto-future-packet-{rid+100}","expired":False,"digest":"sha256:"+"c"*64,"id":rid+1}]}
            return {}
        cache=bridge.cache_for(DAY)
        p={"bank_sha256":"b"*64,"results_used":False};p["packet_sha256"]=bridge.digest(p)
        body={"source_run":120,"packet":p,"slot_cache":cache,"archive_refs":[]}
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)/".github"/"workflows";folder.mkdir(parents=True);(folder/workflow).write_bytes(raw)
            with patch.dict(bridge.os.environ,{"GITHUB_WORKSPACE":tmp}),patch.object(bridge,"api",side_effect=fake_api),patch.object(bridge,"identity",return_value=(DAY,("pc",))),patch.object(bridge,"archive",return_value=b"authenticated ZIP contract"),patch.object(audit,"decode",side_effect=[InvalidTag(),body]):
                caches,errors,receipts=bridge.previous_caches(DAY,999,"test","b"*64)
        self.assertEqual(caches,[cache]);self.assertEqual(errors,[[10,"InvalidTag"]])
        self.assertEqual([r["run_id"] for r in receipts],[20])

    def test_deferred_mobile_rebind_and_resume(self):
        from unittest.mock import patch
        from diagnostics import kyoto_future_source_bridge as bridge
        from diagnostics.kyoto_future_slot_union import merge_caches
        from time import monotonic
        ref=[5,6,"sp","a"*40,"b"*64];other=[7,8,"sp","c"*40,"d"*64]
        def row(r):
            src={"run_id":r[0],"artifact_id":r[1],"lane":"sp","source_head":r[3],"archive_sha256":r[4],"source_sha256":"e"*64,"captured_at_utc":T}
            return {"roster_digest":"f"*64,"named_roster_digest":"e"*64,"start_utc":START,"card":src,"weights":{}}
        cache=merge_caches([bridge.cache_for(DAY,[ref,other],(),[{"ref":ref,"races":{"1":row(ref)}}])],DAY)
        cards={(DAY,1):{},(DAY,2):{}}
        def replay(r,day,subset,key,deadline):
            if r==tuple(other):raise ValueError("bad archive")
            self.assertEqual(set(subset),{(DAY,2)})
            return {"ref":list(r),"races":{"2":row(r)}},[]
        with patch.object(bridge,"reopen_deferred_sp",side_effect=replay) as op:
            mobile,err=bridge.resume_deferred_sp(cache,cards,DAY,"test",monotonic()+20)
            self.assertEqual(op.call_count,2)
        self.assertEqual(err,[[7,"SP_DEFERRED_ValueError"]])
        union=merge_caches([cache,bridge.cache_for(DAY,[ref,other],(),mobile)],DAY)
        self.assertEqual(set(union["sp_slots"][0]["races"]),{"1","2"})
        self.assertEqual(list(bridge.deferred_sp_candidates(union,cards,DAY,excluded=[other])),[])
        self.assertEqual(merge_caches([union,cache],DAY),union)
    def test_deferred_exact_identity_rejected(self):
        from unittest.mock import patch
        from diagnostics import kyoto_future_source_bridge as bridge
        from time import monotonic
        ref=[5,6,"sp","a"*40,"b"*64]
        with patch.object(bridge,"api",return_value={"head_sha":"c"*40}),patch.object(bridge,"identity",return_value=(DAY,("sp",))),patch.object(bridge,"source_inventory") as inventory:
            with self.assertRaises(ValueError):bridge.reopen_deferred_sp(ref,DAY,{},"test",monotonic()+20)
            inventory.assert_not_called()

    def test_standalone_mobile_original_to_research_input(self):
        import json,tempfile
        from pathlib import Path
        from diagnostics import kyoto_future_source_bridge as b
        ref=[5,6,"sp","a"*40,"b"*64]
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);n=1
            url=f"https://sp.jra.jp/JRADB/accessD.html?CNAME=sw01dde01082027010101{DAY}%2FAA"
            nav=f'<a href="{url}">京都 1R</a>'.encode("cp932")
            (root/"official_sp_discovery_1.html").write_bytes(nav)
            (root/"sp_discovery_receipt.json").write_text(json.dumps({"day":DAY,"not_pc_derived":True,"attempts":[{"file":"official_sp_discovery_1.html","url":"https://sp.jra.jp/","sha256":b.sha(nav),"captured_at_utc":T}]}))
            raw=('<html><h2>2027年1月4日 京都 1R 出馬表 3頭 発走時刻：11時00分</h2><table>'+''.join(f'<tr><td class="wban">{i}</td><td class="uban">{i}</td><td><a href="/JRADB/accessU.html">馬{i}</a></td></tr>' for i in (1,2,3))+'</table></html>').encode("cp932")
            (root/"r01_official_sp_racecard.html").write_bytes(raw)
            rec={"day":DAY,"channel":"SP","race_number":n,"local_target_race_key":f"KYOTO:{DAY}:01","observed_sp_source_url":url,"racecard_fetched":True,"racecard_sha256":b.sha(raw),"racecard_captured_at_utc":T}
            (root/"r01_sp_receipt.json").write_text(json.dumps(rec))
            s,_=b.sp_slot({},root,ref,DAY)
            self.assertEqual(set(s["races"]),{"1"},(s,b.check_originals(root,day=DAY,channel="SP")))
            cache=b.merge_caches([b.cache_for(DAY,[ref],(),[s])],DAY)
            cards,conflicts=b.cached_cards(cache,DAY)
            self.assertFalse(conflicts);self.assertEqual(len(cards[(DAY,1)]["rows"]),3)
            self.assertEqual(cards[(DAY,1)]["racecard"]["lane"],"sp")
            self.assertEqual(cards[(DAY,1)]["rows"][0]["values"],{})
            from diagnostics.kyoto_pair_research_fit import uniform
            self.assertEqual(len(uniform(cards[(DAY,1)])["quinella"]),3)
            pc=slot();pc["races"]["1"]["horses"]["1"]["name"]="different"
            c,errors=b.materialize([pc],DAY,[s])
            self.assertNotIn((DAY,1),c);self.assertTrue(errors)
            (root/"r01_official_sp_racecard.html").write_bytes(raw+b"tampered")
            self.assertFalse(b.sp_slot({},root,ref,DAY)[0]["races"])
