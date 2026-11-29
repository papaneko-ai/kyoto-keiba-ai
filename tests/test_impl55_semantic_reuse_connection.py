"""Connection tests only: exercise the prior production authority with a new meeting."""
import copy,json,tempfile,unittest
from pathlib import Path
from hashlib import sha256
from datetime import datetime
from diagnostics.kyoto_impl30_day_coverage import digest,proof,combine
from diagnostics.kyoto_impl39_sp_market_union import assess,context
from diagnostics.kyoto_weekend_postflight import check_originals
from diagnostics.kyoto_impl31_sp_saved_roster_audit import assess_checked
from diagnostics.kyoto_meeting_weight_adapter import overlay
DAY="20270104";STAMP="2027-01-04T02:00:00Z";START="2027-01-04T06:45:00+00:00"
NAMES=((1,1,"馬A"),(2,2,"馬B"),(3,3,"馬C"))
class ExistingAuthority(unittest.TestCase):
    def test_existing_reader_and_semantic_overlay_on_generic_meeting(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);url=f"https://sp.jra.jp/JRADB/accessD.html?CNAME=sw01dde01082026050611{DAY}%2FAA"
            nav=f'<a href="{url}">京都 11R</a>'.encode("cp932")
            (root/"official_sp_discovery_1.html").write_bytes(nav)
            (root/"sp_discovery_receipt.json").write_text(json.dumps({"day":DAY,"not_pc_derived":True,"attempts":[{"file":"official_sp_discovery_1.html","url":"https://sp.jra.jp/","sha256":sha256(nav).hexdigest(),"captured_at_utc":STAMP}]}))
            rows="".join(f'<tr><td class="wban">{f}</td><td class="uban">{n}</td><td class="uma"><a href="/JRADB/accessU.html">{name}</a><span class="batai">{w}</span></td></tr>' for (n,f,name),w in zip(NAMES,("480kg (+4)","446kg (初出走)","未発表")))
            raw=(f'<html><h2>2027年1月4日 京都 11R 出馬表 3頭 発走15:45</h2><table><tr><th>枠</th><th>馬番</th><th class="uma">馬名 性齢 毛色 馬体重</th></tr>{rows}</table></html>').encode("cp932")
            (root/"r11_official_sp_racecard.html").write_bytes(raw)
            (root/"r11_sp_receipt.json").write_text(json.dumps({"day":DAY,"channel":"SP","race_number":11,"local_target_race_key":f"KYOTO:{DAY}:11","observed_sp_source_url":url,"racecard_fetched":True,"racecard_sha256":sha256(raw).hexdigest(),"racecard_captured_at_utc":STAMP}))
            pc={"day":DAY,"run_id":"1","races":{"11":{"roster_digest":"a"*64,"named_roster_digest":digest(NAMES),"start_utc":START,"racecard":proof("b"*64,STAMP),"horses":{str(n):{} for n,_,_ in NAMES},"track":{},"markets":{}}}}
            post=check_originals(root,day=DAY,channel="SP")
            slot=assess(root,DAY,2,post,assess_checked(root,DAY,post),context([pc],DAY))
            base=combine(DAY,[pc],sp_slots=[slot])
            archives={(2,"sp"):(root,{"artifact_id":12,"archive_sha256":"c"*64})}
            out,report=overlay(DAY,base,[slot],archives,{11:[NAMES]},"a"*64)
            self.assertEqual(out["totals"]["body_weight_kg"],2)
            self.assertEqual(out["totals"]["body_weight_change_kg"],1)
            self.assertEqual(out["races"]["11"]["horses"]["2"]["body_weight_change_kg"]["state"],"VERIFIED_NOT_APPLICABLE")
            self.assertEqual(len(report["semantic_weight_replay"]["first_start_rows"]),1)
            self.assertEqual(out["races"]["11"]["horses"]["3"]["body_weight_change_kg"]["state"],"MISSING")
            self.assertEqual(overlay(DAY,base,[slot],archives,{11:[NAMES]},"a"*64),(out,report))
            self.assertEqual(base["totals"]["body_weight_kg"],0)
            no_digest,meaning=overlay(DAY,base,[slot],{}, {11:[NAMES]},"a"*64)
            self.assertEqual(no_digest["totals"]["body_weight_kg"],2)
            self.assertEqual(no_digest["races"]["11"]["horses"]["2"]["body_weight_change_kg"]["state"],"MISSING")
            for f in base["totals"]:
                if f not in ("body_weight_kg","body_weight_change_kg"):self.assertEqual(out["totals"][f],base["totals"][f])
if __name__=="__main__":unittest.main()
