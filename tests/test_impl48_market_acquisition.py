"""Offline regression for date-neutral market acquisition and fast SP planning."""
import hashlib,json,shutil,tempfile,unittest
from pathlib import Path
from datetime import datetime,timezone
from unittest.mock import patch,Mock
from urllib.error import HTTPError
from diagnostics.kyoto_sp_observed_source import _capture_sp_observed_markets
from diagnostics.kyoto_g03_all_races import acquire_all
from diagnostics.kyoto_nov15_encrypted_evidence import encrypt_evidence
from diagnostics.kyoto_weekend_day21_artifact_triage import assess_lane
from diagnostics.kyoto_impl31_sp_gap_plan import get_plan,plan_from_pc
from diagnostics.kyoto_impl30_day_coverage import extract_slot
from tests.test_kyoto_g03_all_races import DAY,PARENT,meeting,card,source_race

REPO="papaneko-ai/kyoto-keiba-ai"; KEY="ab"*32

class MarketIndependence(unittest.TestCase):
    def test_unlisted_dates_partial_market_and_transport_boundaries(self):
        for day in ("20261205","20270104","20300212"):
            for failure,other in ((None,True),(503,True),(403,False),(429,False)):
                with self.subTest(day=day,failure=failure),tempfile.TemporaryDirectory() as tmp:
                    root=Path(tmp);receipt={"network_requests_started":1};calls=[]
                    raw=f"<html><a onclick=\"doAction('/JRADB/accessO.html','sw01oddsmenu{day}/AA')\">オッズ</a></html>".encode("cp932")
                    quinella=f"<a onclick=\"doAction('/JRADB/accessO.html','sw01market12{day}/AA')\">馬連</a>" if failure is not None else ""
                    bracket=f"<a onclick=\"doAction('/JRADB/accessO.html','sw01bracket12{day}/BB')\">枠連</a>"
                    menu=("<html><title>オッズ</title>"+quinella+bracket+"</html>").encode("cp932")
                    def fetch(opener,channel,url,*,cname,referer,pacer):
                        calls.append(cname)
                        if "market12" in cname:raise HTTPError(url,failure,"fixture",{},None)
                        data=menu if "oddsmenu" in cname else b"bracket-original"
                        return {"raw":data,"sha256":hashlib.sha256(data).hexdigest(),"captured_at_utc":f"{day[:4]}-{day[4:6]}-{day[6:]}T01:00:00Z"}
                    with patch("diagnostics.kyoto_sp_observed_source.http_fetch",side_effect=fetch):
                        _capture_sp_observed_markets(root,object(),raw,"https://sp.jra.jp/JRADB/accessD.html",day,12,receipt,Mock())
                    self.assertEqual((root/"official_sp_bracket_quinella_odds.html").exists(),other)
                    self.assertEqual(sum("market12" in t for t in calls),int(failure is not None))
                    self.assertEqual(sum("bracket12" in t for t in calls),int(other))
                    self.assertFalse(receipt["sp_odds_originals_verified"])
                    self.assertEqual(receipt["sp_market_state"],"PARTIAL_RAW_MARKET_ORIGINALS_CAPTURED_UNVALIDATED" if other else "MARKET_PATH_UNAVAILABLE")
                    self.assertEqual(receipt["sp_market_link_states"]["bracket_quinella"],"OBSERVED")

class PlanningOriginals(unittest.TestCase):
    def test_actual_encrypted_future_fixture_uses_fast_market_reader(self):
        day="20270104";stamp="2027-01-04T00:00:00Z";now=datetime(2027,1,4,0,1,tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as tmp:
            home=Path(tmp);root=home/"pc";root.mkdir()
            result=acquire_all(day=day,root=home/"g03",meeting_raw=meeting().replace(b"pw01dde01082026",b"pw01dde01082027").replace(DAY.encode(),day.encode()),meeting_url=PARENT,
                fetch=lambda url:card(count=3,race=source_race(url),day=day),captured_at_utc=lambda:stamp,allowed=True)
            self.assertTrue(result["complete"],{k:v.get("state") for k,v in result["races"].items()})
            for f in (home/"g03").iterdir():f.rename(root/("g03_"+f.name))
            shutil.copyfile(root/"g03_official_meeting.html",root/"official_meeting.html")
            (root/"g03_receipt.json").write_text(json.dumps(result))
            (root/"receipt.json").write_text(json.dumps({"day":day,"channel":"PC"}))
            row={"filename":"official_meeting.html","sha256":hashlib.sha256((root/"official_meeting.html").read_bytes()).hexdigest(),"captured_at_utc":stamp}
            (root/"source_verification.json").write_text(json.dumps({"day":day,"channel":"PC","source_rows":[row]}))
            sealed=home/"sealed"
            encrypt_evidence(root,sealed,key_hex=KEY,repo=REPO,run_id="42",day=day)
            full=extract_slot(root,day,42)
            with patch("diagnostics.kyoto_impl30_day_coverage.candidates",side_effect=AssertionError("profile replay on live market path")),patch("diagnostics.kyoto_impl30_day_coverage._race_fields",side_effect=AssertionError("condition replay on live market path")):
                quick=assess_lane(sealed,day=day,channel="PC",key=KEY,repo=REPO,run_id="42",planning_only=True)
            self.assertTrue(quick["ciphertext_authenticated"]);self.assertTrue(quick["source_original_sha_utc_checked"])
            self.assertNotIn("day_coverage_slot",quick)
            slot=quick["market_planning_slot"];self.assertTrue(slot["market_planning_only"])
            self.assertEqual(set(slot["races"]),set(full["races"]))
            for n in slot["races"]:
                for f in ("start_utc","racecard","markets","roster_digest","named_roster_digest"):
                    self.assertEqual(slot["races"][n][f],full["races"][n][f])
            calls=[]
            def invoke(task,end):
                calls.append(task)
                return quick if task[0]=="plan-pc" else {"workflow_runs":[],"total_count":0}
            plan=get_plan(day,REPO,42,deadline=340,clock=lambda:100,wall=lambda:now,invoke=invoke)
            self.assertEqual(set(calls),{("plan-pc",day,REPO,42,"PC"),("generic-index",day,REPO,0,"main")})
            self.assertEqual(sorted(plan["race_order"]),list(range(1,13)))
            self.assertFalse(plan["official_market_success_claimed"])
            for wrongday,wrongrun in (("20270105","42"),(day,"43")):
                bad=assess_lane(sealed,day=wrongday,channel="PC",key=KEY,repo=REPO,run_id=wrongrun,planning_only=True)
                self.assertFalse(bad["ciphertext_authenticated"])
                self.assertNotIn("market_planning_slot",bad)

if __name__=="__main__":unittest.main()
