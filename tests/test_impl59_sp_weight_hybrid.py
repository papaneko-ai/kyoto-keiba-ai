"""Current mobile mass and delta are independently complementary."""
import copy,json,tempfile,unittest
from pathlib import Path
from hashlib import sha256
from diagnostics.kyoto_sp_body_weight import extract
from diagnostics.kyoto_impl39_sp_market_union import assess,context
from diagnostics.kyoto_impl30_day_coverage import digest,proof,combine
from diagnostics.kyoto_weekend_postflight import check_originals
from diagnostics.kyoto_impl31_sp_saved_roster_audit import assess_checked
DAY="20261129";STAMP="2026-11-29T02:00:00Z";START="2026-11-29T06:45:00+00:00"
NAMES=((1,1,"馬A"),(2,2,"馬B"),(3,3,"馬C"))
def card(weights=("480kg (+4)","446kg (初出走)","未発表"),header="馬体重",extra=""):
    rows="".join(f'<tr><td class="wban">{f}</td><td class="uban">{n}</td><td><a href="/JRADB/accessU.html">{name}</a></td><td>{w}</td><td class="past">499kg (+9)</td></tr>' for (n,f,name),w in zip(NAMES,weights))
    return (f'<html><h2>2026年11月29日 京都 11R 出馬表 3頭 発走15:45</h2><table><tr><th>枠</th><th>馬番</th><th>馬名</th><th>{header}</th><th>前走</th></tr>{rows}{extra}</table></html>').encode("cp932")
def pc():
    return {"day":DAY,"run_id":"1","races":{"11":{"roster_digest":"a"*64,"named_roster_digest":digest(NAMES),"start_utc":START,
        "racecard":proof("b"*64,STAMP),"horses":{str(n):{} for n,_,_ in NAMES},"track":{},"markets":{}}}}
class WeightHybrid(unittest.TestCase):
    def test_only_semantically_current_weight_and_independent_delta(self):
        markers={}
        self.assertEqual(extract(card(),NAMES,first_starts=markers),{1:(480,4),2:(446,None)})
        self.assertEqual(markers,{2:446})
        self.assertEqual(extract(card(header="前走馬体重"),NAMES),{})
        self.assertEqual(extract(card(weights=("馬体重:480kg (+4)","446kg (初出走)","未発表"),header="情報"),NAMES),{1:(480,4)})
        self.assertEqual(extract(card(weights=("480kg (-4)","446kg (0)","520kg (未発表)")),NAMES),{1:(480,-4),2:(446,0),3:(520,None)})
    def test_observed_composite_horse_cell_and_history_boundary(self):
        header="馬名 / 単勝オッズ(人気) 性齢 / 毛色 / 馬体重 騎手名(負担重量) / 調教師名"
        def composite(weights,head=header):
            rows="".join(f'<tr><td class="wban">{f}</td><td class="uban">{n}</td><td class="uma"><div class="bamei"><a href="/JRADB/accessU.html">{name}</a></div>{w}<span class="kakoBtn"><span class="batai">499kg (+9)</span></span>56kg</td></tr>' for (n,f,name),w in zip(NAMES,weights))
            return (f'<table><tr><th>枠</th><th>馬番</th><th>{head}</th></tr>{rows}</table>').encode("cp932")
        x='<div class="batai">牡3 / 鹿毛 / 480kg (+4)</div>'
        y='<div class="batai">牝2 / 栗毛 / 446kg (初出走)</div>'
        z='<div class="batai">未発表</div>'
        self.assertEqual(extract(composite([x,y,z]),NAMES),{1:(480,4),2:(446,None)})
        self.assertEqual(extract(composite([x,y,z],head="馬名 性齢 毛色 前走馬体重"),NAMES),{})
        self.assertEqual(extract(composite([x+x,y,z]),NAMES),{2:(446,None)})
        self.assertEqual(extract(composite(['<div class="past">'+x+'</div>',y,z]),NAMES),{2:(446,None)})
        self.assertEqual(extract(composite([x.replace('牡3','56kg'),y,z]),NAMES),{2:(446,None)})
        self.assertEqual(extract(composite([x.replace('牡3 / 鹿毛 / ','').replace('+4','−4'),y,z]),NAMES),{1:(480,-4),2:(446,None)})
    def test_sp_roster_and_weights_survive_absent_odds_and_merge_pc_or_independent(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);url=f"https://sp.jra.jp/JRADB/accessD.html?CNAME=sw01dde01082026050611{DAY}%2FAA"
            nav=f'<a href="{url}">京都 11R</a>'.encode("cp932")
            (root/"official_sp_discovery_1.html").write_bytes(nav)
            (root/"sp_discovery_receipt.json").write_text(json.dumps({"day":DAY,"not_pc_derived":True,"attempts":[{"file":"official_sp_discovery_1.html","url":"https://sp.jra.jp/","sha256":sha256(nav).hexdigest(),"captured_at_utc":STAMP}]}))
            raw=card();(root/"r11_official_sp_racecard.html").write_bytes(raw)
            rec={"day":DAY,"channel":"SP","race_number":11,"local_target_race_key":f"KYOTO:{DAY}:11","observed_sp_source_url":url,"racecard_fetched":True,"racecard_sha256":sha256(raw).hexdigest(),"racecard_captured_at_utc":STAMP}
            (root/"r11_sp_receipt.json").write_text(json.dumps(rec))
            p=pc();post=check_originals(root,day=DAY,channel="SP");rosters=assess_checked(root,DAY,post)
            slot=assess(root,DAY,2,post,rosters,context([p],DAY))
            out=combine(DAY,[p],sp_slots=[slot])
            self.assertEqual(out["totals"]["body_weight_kg"],2);self.assertEqual(out["totals"]["body_weight_change_kg"],1)
            self.assertEqual(out["races"]["11"]["horses"]["1"]["body_weight_kg"]["channel"],"SP")
            self.assertEqual(out["totals"]["paired_same_slot_races"],0)
            first=out["races"]["11"]["horses"]["2"]["body_weight_change_kg"]
            self.assertEqual(first["state"],"VERIFIED_NOT_APPLICABLE")
            self.assertFalse(first["numeric_credit"])
            self.assertEqual(first["evidence"]["sha256"],sha256(raw).hexdigest())
            self.assertNotIn("horse_2:body_weight_change_kg:MISSING",out["races"]["11"]["missing"])
            self.assertEqual(out["races"]["11"]["horses"]["3"]["body_weight_change_kg"]["state"],"MISSING")
            forged=copy.deepcopy(slot)
            forged["races"]["11"]["horse_weights"]["2"]["weight_change_first_start"]["sha256"]="f"*64
            self.assertEqual(combine(DAY,[p],sp_slots=[forged])["races"]["11"]["horses"]["2"]["body_weight_change_kg"]["state"],"MISSING")
            numeric=copy.deepcopy(p)
            numeric["races"]["11"]["horses"]["2"]["body_weight_change_kg"]=proof("c"*64,STAMP,3)
            self.assertEqual(combine(DAY,[numeric],sp_slots=[slot])["races"]["11"]["horses"]["2"]["body_weight_change_kg"]["state"],"SOURCE_VERIFIED")
            independent=assess(root,DAY,2,post,rosters,{})
            self.assertEqual(combine(DAY,[],sp_slots=[independent])["totals"]["body_weight_kg"],2)
            bad=copy.deepcopy(slot);bad["races"]["11"]["horse_weights"]["1"]["body_weight_kg"]["sha256"]="f"*64
            checked=combine(DAY,[p],sp_slots=[bad])
            self.assertEqual(checked["totals"]["body_weight_kg"],1)
            self.assertEqual(checked["totals"]["body_weight_change_kg"],1)
            # Same timestamp disagreement may not pick a side.
            p["races"]["11"]["horses"]["1"]["body_weight_kg"]=proof("c"*64,STAMP,490)
            self.assertEqual(combine(DAY,[p],sp_slots=[slot])["races"]["11"]["horses"]["1"]["body_weight_kg"]["state"],"SAME_TIMESTAMP_CONFLICT")
if __name__=="__main__":unittest.main()
