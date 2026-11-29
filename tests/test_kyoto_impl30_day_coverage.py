"""Cross-slot source union: independently parse fixture bytes and test conflicts."""
import copy,json,shutil,unittest
from unittest.mock import patch
from urllib.parse import urlsplit,parse_qs
from diagnostics.kyoto_g04_all_horse_profiles import capture
from diagnostics.kyoto_impl30_day_coverage import extract_slot,combine,proof,include_postrace,digest
from diagnostics.kyoto_impl25_c12_all_runs_handoff import gather,WEEKENDS
from tests import test_kyoto_g04_all_horse_profiles as fixture

DAY=fixture.DAY
STAMP="2026-11-21T00:01:00Z"
LATER="2026-11-21T00:05:00Z"

class ActualOriginalTests(unittest.TestCase):
    setUp=fixture.AllHorseProfile.setUp
    fetch=fixture.AllHorseProfile.fetch

    def test_missing_market_sales_time_cannot_erase_racecard_or_profile(self):
        capture(root=self.root,day=DAY,fetch=self.fetch,clock=lambda:STAMP,allowed=True)
        with patch("diagnostics.kyoto_impl30_day_coverage.records_from_g03",side_effect=ValueError("sales opening not known")):
            slot=extract_slot(self.root,DAY,101)
        result=combine(DAY,[slot])
        self.assertEqual(slot["market_input_error"],"ValueError")
        self.assertEqual(result["totals"]["racecards"],12)
        self.assertEqual(result["totals"]["profile"],36)
        self.assertEqual(result["totals"]["prior_form"],36)
        self.assertEqual(result["totals"]["quinella"],0)
        self.assertFalse(result["prediction_ready"])

    def test_independent_sp_union_on_unlisted_meeting_dates(self):
        for day in ("20261128","20270104","20300212"):
            ymd=f"{day[:4]}-{day[4:6]}-{day[6:]}"
            stamp=ymd+"T00:01:00+00:00"
            named=digest(((1,1,"A"),(2,2,"B")))
            roster=digest({"kind":"INDEPENDENT_SP_PRESTART_ROSTER","named_digest":named})
            card={**proof("a"*64,stamp,roster),"channel":"SP","source_kind":"INDEPENDENT_SP_PRESTART_ROSTER"}
            track={**proof("a"*64,stamp,"晴"),"channel":"SP","source_kind":"INDEPENDENT_SP_PRESTART_CARD"}
            row={"numbers":[1,2],"named_roster_digest":named,"roster_digest":roster,"racecard":card,
                "start_utc":ymd+"T06:00:00+00:00","horses":{"1":{},"2":{}},"track":{"weather":track},"markets":{}}
            result=combine(day,[],sp_slots=[{"day":day,"run_id":"101","races":{"1":row}}])
            self.assertEqual(result["totals"]["racecards"],1)
            self.assertEqual(result["totals"]["weather"],1)
            self.assertFalse(result["prediction_ready"])

    def test_complementary_profile_originals_are_unioned_not_summed(self):
        other=self.root.parent/"other"
        shutil.copytree(self.root,other)
        def part(url,first):
            # One slot obtains horse 1,2; another horse 2,3.
            n=int(parse_qs(urlsplit(url).query)["CNAME"][0][-5:-3])
            if n==(3 if first else 1):raise TimeoutError("fixture_missing")
            return self.fetch(url)
        a=capture(root=self.root,day=DAY,fetch=lambda u:part(u,True),clock=lambda:STAMP,allowed=True)
        b=capture(root=other,day=DAY,fetch=lambda u:part(u,False),clock=lambda:LATER,allowed=True)
        self.assertEqual((a["profile_verified_count"],b["profile_verified_count"]),(24,24))
        first=extract_slot(self.root,DAY,101)
        second=extract_slot(other,DAY,102)
        result=combine(DAY,[first,second])
        self.assertEqual(result["totals"]["racecards"],12)
        self.assertEqual(result["totals"]["registered_horses_known"],36)
        self.assertEqual(result["totals"]["profile"],36)
        self.assertEqual(result["totals"]["prior_form"],36)
        self.assertEqual(result["totals"]["workout"],0)
        self.assertFalse(result["full_data_acquisition_certified"])
        self.assertEqual(result,combine(DAY,[second,first]))
        # Tamper with a profile original. The stored success flag is insufficient.
        p=other/"g04_profile_r01_h03.html"
        p.write_bytes(p.read_bytes()+b"tamper")
        tampered=combine(DAY,[first,extract_slot(other,DAY,102)])
        self.assertEqual(tampered["totals"]["profile"],35)
        self.assertIn("horse_3:profile:MISSING",tampered["races"]["1"]["missing"])

    def test_profile_and_history_fields_survive_independent_parser_failures(self):
        from diagnostics.jra_prior_form_offline import HEADERS
        broken='<table><tr><th class="date">年月日</th><th class="place">場</th><th class="dist">距離</th></tr></table>'
        classes={0:"date",1:"place",3:"dist"}
        headers="".join(f'<th class="{classes.get(i,"")}">{v}</th>' for i,v in enumerate(HEADERS))
        values=("2026年10月1日","京都","テスト","芝1600","良","8","2","1","騎手","54","450","1:35.0","","馬")
        history="<table><tr>"+headers+"</tr><tr>"+"".join(f"<td>{v}</td>" for v in values)+"</tr></table>"
        def fetch(url):
            token=parse_qs(urlsplit(url).query)["CNAME"][0]
            raw=self.fetch(url)
            if "pw110101" in token:return raw.replace(b"</html>",broken.encode("cp932")+b"</html>")
            if "pw110102" in token:return raw.replace("調教師名".encode("cp932"),"不明".encode("cp932")).replace(b"</html>",history.encode("cp932")+b"</html>")
            if "pw110103" in token:return fixture.profile("別の馬")
            return raw
        r=capture(root=self.root,day=DAY,fetch=fetch,clock=lambda:STAMP,allowed=True)
        self.assertEqual(r["profile_verified_count"],33)
        self.assertEqual(len(list(self.root.glob("g04_profile_r*_h*.html"))),36)
        got=combine(DAY,[extract_slot(self.root,DAY,101)])
        h=got["races"]["1"]["horses"]
        self.assertEqual(h["1"]["profile"]["state"],"SOURCE_VERIFIED")
        self.assertEqual(h["1"]["prior_form"]["state"],"MISSING")
        self.assertEqual(h["2"]["profile"]["state"],"MISSING")
        self.assertEqual(h["2"]["prior_form"]["state"],"SOURCE_VERIFIED")
        self.assertEqual(h["3"]["profile"]["state"],"MISSING")
        self.assertEqual(h["3"]["prior_form"]["state"],"MISSING")
        self.assertEqual(got["totals"]["profile"],34)
        self.assertEqual(got["totals"]["prior_form"],34)
        self.assertFalse(got["prediction_ready"])
        # Duplicate one horse's receipt; the other 35 originals remain eligible.
        p=self.root/"g04_receipt.json"
        d=json.loads(p.read_text());d["profiles"].append(copy.deepcopy(d["profiles"][0]))
        p.write_text(json.dumps(d))
        again=combine(DAY,[extract_slot(self.root,DAY,101)])
        self.assertEqual(again["totals"]["profile"],33)
        self.assertEqual(again["totals"]["prior_form"],34)
        self.assertEqual(again["totals"]["racecards"],12)
        self.assertFalse(again["full_data_acquisition_certified"])

    def test_roster_conflict_and_two_slot_markets_never_certify_pair(self):
        slot=extract_slot(self.root,DAY,101)
        other=copy.deepcopy(slot);other["run_id"]="102"
        a,b=slot["races"]["1"],other["races"]["1"]
        a["markets"]["quinella"]={**proof("a"*64,STAMP,"Q"),"cancelled_horses":[]}
        b["markets"]["bracket_quinella"]={**proof("b"*64,LATER,"B"),"cancelled_horses":[]}
        result=combine(DAY,[slot,other])
        self.assertEqual(result["totals"]["quinella"],1)
        self.assertEqual(result["totals"]["bracket_quinella"],1)
        self.assertEqual(result["totals"]["paired_same_slot_races"],0)
        b["roster_digest"]="different"
        result=combine(DAY,[slot,other])
        self.assertEqual(result["races"]["1"]["state"],"ROSTER_OR_START_CONFLICT")
        self.assertEqual(result["totals"]["racecards"],11)
        self.assertFalse(result["horse_denominator_complete"])
        evidence=result["races"]["1"]["retained_conflict_sources"]
        self.assertEqual(len(evidence),2)
        self.assertEqual(set(evidence[0]["markets"]),{"quinella"})
        self.assertEqual(set(evidence[1]["markets"]),{"bracket_quinella"})
        self.assertEqual(result["races"]["1"]["markets"],{})
        self.assertEqual(result["totals"]["quinella"],0)
        self.assertEqual(result["totals"]["bracket_quinella"],0)
        self.assertTrue(all(not e["pair_certified"] for e in evidence))

    def test_same_run_partial_pc_sp_union_and_preserve_older_complete_pair(self):
        slot=extract_slot(self.root,DAY,101)
        row=slot["races"]["1"]
        q={**proof("a"*64,STAMP,"Q"),"cancelled_horses":[],"channel":"PC"}
        b={**proof("b"*64,LATER,"B"),"cancelled_horses":[],"channel":"SP"}
        row["markets"]={"quinella":q};row["paired_same_slot"]=False
        mobile={"day":DAY,"run_id":"101","races":{"1":{**{k:row[k] for k in ("roster_digest","named_roster_digest","start_utc")},"markets":{"bracket_quinella":b},"paired_same_slot":False}}}
        result=combine(DAY,[slot],sp_slots=[mobile])
        r=result["races"]["1"]
        self.assertTrue(r["paired_same_slot"])
        self.assertEqual(result["totals"]["paired_same_slot_races"],1)
        pair=r["same_slot_market_pairs"][0]
        self.assertTrue(pair["mixed_channel"]);self.assertEqual(pair["capture_span_seconds"],240)
        self.assertFalse(pair["simultaneous_snapshot_asserted"]);self.assertFalse(pair["prediction_ready"])
        newer=copy.deepcopy(slot);newer["run_id"]="102"
        newer["races"]["1"]["markets"]={"quinella":{**proof("c"*64,LATER,"new"),"channel":"PC","cancelled_horses":[]}}
        r=combine(DAY,[slot,newer],sp_slots=[mobile])["races"]["1"]
        self.assertFalse(r["paired_same_slot"])
        self.assertEqual(r["markets"]["quinella"]["run_id"],"102")
        self.assertEqual(r["same_slot_market_pairs"],[pair])
        wrong=copy.deepcopy(mobile);wrong["races"]["1"]["markets"]["bracket_quinella"]["cancelled_horses"]=[2]
        r=combine(DAY,[slot],sp_slots=[wrong])["races"]["1"]
        self.assertFalse(r["paired_same_slot"]);self.assertNotIn("same_slot_market_pairs",r)
        other=copy.deepcopy(mobile);other["run_id"]="102"
        self.assertFalse(combine(DAY,[slot],sp_slots=[other])["races"]["1"]["paired_same_slot"])
        other=copy.deepcopy(mobile);other["races"]["1"]["markets"]["bracket_quinella"]["value_digest"]="f"*64
        r=combine(DAY,[slot],sp_slots=[mobile,other])["races"]["1"]
        self.assertFalse(r["paired_same_slot"]);self.assertNotIn("same_slot_market_pairs",r)

    def test_roster_conflict_retains_race_bound_track_without_merging_horses(self):
        a=extract_slot(self.root,DAY,101)
        b=copy.deepcopy(a);b["run_id"]="102"
        x=a["races"]["1"];y=b["races"]["1"]
        y["roster_digest"]="conflicting"
        x["track"]["weather"]=proof(x["racecard"]["sha256"],x["racecard"]["utc"],"sun")
        y["track"]["dirt_going"]=proof(y["racecard"]["sha256"],y["racecard"]["utc"],"good")
        y["track"]["turf_going"]=proof("f"*64,y["racecard"]["utc"],"forged-unbound")
        x["horses"]["1"]["profile"]=proof("a"*64,STAMP,"horse-a")
        y["horses"]["1"]["prior_form"]=proof("b"*64,STAMP,"horse-b")
        r=combine(DAY,[a,b]);row=r["races"]["1"]
        self.assertEqual(row["state"],"ROSTER_OR_START_CONFLICT")
        self.assertEqual(row["track"]["weather"]["state"],"SOURCE_VERIFIED")
        self.assertEqual(row["track"]["dirt_going"]["state"],"SOURCE_VERIFIED")
        self.assertEqual(row["track"]["turf_going"]["state"],"MISSING")
        self.assertEqual(row["horses"],{})
        self.assertEqual(r["totals"]["profile"],0)
        self.assertEqual(r["totals"]["prior_form"],0)
        self.assertIn("profile",row["retained_conflict_sources"][0]["horses"]["1"])
        self.assertIn("prior_form",row["retained_conflict_sources"][1]["horses"]["1"])
        self.assertEqual(r,combine(DAY,[b,a]))
        # Conflicting simultaneous weather is not selected.
        y["track"]["weather"]=proof(y["racecard"]["sha256"],y["racecard"]["utc"],"rain")
        self.assertEqual(combine(DAY,[a,b])["races"]["1"]["track"]["weather"]["state"],"SAME_TIMESTAMP_CONFLICT")

    def test_same_timestamp_disagreement_is_not_selected(self):
        a=extract_slot(self.root,DAY,101)
        b=copy.deepcopy(a);b["run_id"]="102"
        a["races"]["1"]["horses"]["1"]["body_weight_kg"]=proof("a"*64,STAMP,450)
        b["races"]["1"]["horses"]["1"]["body_weight_kg"]=proof("b"*64,STAMP,452)
        r=combine(DAY,[a,b])
        self.assertEqual(r["races"]["1"]["horses"]["1"]["body_weight_kg"]["state"],"SAME_TIMESTAMP_CONFLICT")
        duplicate=combine(DAY,[a,a])
        self.assertEqual(duplicate["authenticated_pc_slots"],1)
        self.assertEqual(duplicate["totals"],combine(DAY,[a])["totals"])
        self.assertEqual(duplicate["rejected_pc_slots"],[{"run_id":"101","reason":"IDENTICAL_DUPLICATE_SLOT_IGNORED"}])

    def test_invalid_and_conflicting_slots_do_not_veto_independent_rosters(self):
        good=extract_slot(self.root,DAY,101)
        a=copy.deepcopy(good);a["run_id"]="102"
        b=copy.deepcopy(a);b["races"]["1"]["roster_digest"]="conflict"
        wrong=copy.deepcopy(good);wrong["day"]="20261122";wrong["run_id"]="103"
        for slots in ([a,wrong,good,b],[b,good,wrong,a]):
            got=combine(DAY,slots)
            self.assertEqual(got["totals"],combine(DAY,[good])["totals"])
            self.assertEqual(got["authenticated_pc_slots"],1)
            self.assertEqual(got["rejected_pc_slots"],[
                {"run_id":"102","reason":"CONFLICTING_DUPLICATE_SLOT"},
                {"run_id":"103","reason":"INVALID_SLOT_IDENTITY_OR_SHAPE"}])
            self.assertFalse(got["full_data_acquisition_certified"])

    def test_postrace_replay_matches_exact_prerace_denominator(self):
        slot=extract_slot(self.root,DAY,101)
        coverage=combine(DAY,[slot])
        from diagnostics.kyoto_g03_to_g06_input_adapter import records_from_g03
        inputs=records_from_g03(self.root,day=DAY,skip_invalid_races=True)
        roster={n:item["expected_named_runners"] for n,item in inputs.items() if item}
        starts={n:item["verified_start_utc"] for n,item in inputs.items() if item}
        from datetime import timedelta
        from diagnostics.kyoto_g04_all_horse_profiles import _utc
        stamp=(_utc(starts[1])+timedelta(hours=1)).isoformat()
        obs={"state":"DUAL_PAGE_EXPLICIT_FINAL","day":DAY,"race":1,"result_utc":stamp,"payout_utc":stamp,
             "result_sha256":"a"*64,"payout_sha256":"b"*64,
             "markets":{"quinella":{"payout_per_100":{"1-2":400}},"bracket_quinella":{"payout_per_100":{"1-2":300}}}}
        replay={"schema":"kyoto_impl30_postrace_replay.v1","day":DAY,"prior_artifact_index_complete":True,
                "races":{"1":{"state":"SOURCE_REVISION_CHAIN","revisions":[{"run_id":"103","version":1,"observation":obs}]}}}
        combined=include_postrace(coverage,replay,roster=roster,starts=starts)
        self.assertEqual(combined["totals"]["official_result"],1)
        self.assertEqual(combined["totals"]["official_payout"],1)
        self.assertNotIn("official_result",combined["races"]["1"]["missing"])
        self.assertIn("official_result",coverage["races"]["1"]["missing"])
        self.assertFalse(combined["full_data_acquisition_certified"])
        replay["prior_artifact_index_complete"]=False
        pending=include_postrace(coverage,replay,roster=roster,starts=starts)
        self.assertEqual(pending["totals"]["official_result"],0)
        replay["prior_artifact_index_complete"]=True
        roster[1]=((1,1,"wrong horse"),)
        pending=include_postrace(coverage,replay,roster=roster,starts=starts)
        self.assertEqual(pending["races"]["1"]["postrace"]["state"],"ROSTER_OR_START_CONFLICT")

class HandoffConnection(unittest.TestCase):
    def test_only_authenticated_slot_is_aggregated_in_next_week_handoff(self):
        from diagnostics.kyoto_impl31_handoff_budget import gather_bounded,_worker
        day="20261128";workflow,filename,_=WEEKENDS[day];repo="papaneko-ai/kyoto-keiba-ai"
        def api(path):
            if "auxiliary-refresh.yml/runs?" in path:return {"total_count":0,"workflow_runs":[]}
            if "/runs?" in path:return {"total_count":1,"workflow_runs":[{"id":101,"event":"schedule","name":workflow,"created_at":"2026-11-28T00:15:00Z","status":"completed","conclusion":"success","head_repository":{"full_name":repo},"path":".github/workflows/"+filename}]}
            if "/jobs?" in path:return {"total_count":2,"jobs":[{"id":201,"name":"pc-originals-independent","conclusion":"success","steps":[]},{"id":202,"name":"sp-originals-independent","conclusion":"success","steps":[]}]}
            return {"total_count":1,"artifacts":[{"id":301,"name":"kyoto-pc-101-20261128","expired":False}]}
        from subprocess import CompletedProcess
        def cli(args,**kwargs):
            self.assertEqual(args[:2],["gh","api"])
            self.assertIn("per_page=100&page=1",args[-1])
            return CompletedProcess(args,0,stdout=json.dumps(api(args[-1])),stderr="")
        result={"state":"SOURCE_ONLY","ciphertext_authenticated":True,"source_original_sha_utc_checked":True,"day_coverage_slot":{"day":day,"run_id":"101","races":{}}}
        with patch("diagnostics.kyoto_repair_control.subprocess.run",side_effect=cli),patch("diagnostics.kyoto_impl25_c12_all_runs_handoff._download"),patch("diagnostics.kyoto_weekend_day21_artifact_triage.assess_lane",return_value=result),patch("diagnostics.kyoto_impl31_handoff_budget.gather_bounded",side_effect=lambda d,r:gather_bounded(d,r,invoke=lambda task,end:_worker(*task))):
            report=gather(day,repo)
        self.assertEqual(report["day_source_coverage"]["authenticated_pc_slots"],1)
        self.assertEqual(report["day_source_coverage"]["race_denominator"],12)
        self.assertFalse(report["day_source_coverage"]["full_data_acquisition_certified"])
        result["ciphertext_authenticated"]=False
        with patch("diagnostics.kyoto_repair_control.subprocess.run",side_effect=cli),patch("diagnostics.kyoto_impl25_c12_all_runs_handoff._download"),patch("diagnostics.kyoto_weekend_day21_artifact_triage.assess_lane",return_value=result),patch("diagnostics.kyoto_impl31_handoff_budget.gather_bounded",side_effect=lambda d,r:gather_bounded(d,r,invoke=lambda task,end:_worker(*task))):
            rejected=gather(day,repo)
        self.assertEqual(rejected["day_source_coverage"]["authenticated_pc_slots"],0)

from tests.test_kyoto_impl31_auxiliary_priority import Aux
from tests.test_kyoto_impl31_independent_track_union import TrackUnion

if __name__=="__main__":unittest.main()
