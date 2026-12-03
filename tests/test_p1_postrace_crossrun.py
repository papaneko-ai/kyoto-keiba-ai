import json,tempfile,unittest
from pathlib import Path
from hashlib import sha256
from diagnostics.kyoto_impl30_postrace_replay import replay_history,reopen_navigation
from diagnostics.kyoto_impl30_day_coverage import include_postrace,digest
from tests.test_kyoto_impl30_postrace_replay import captured
from tests.test_kyoto_impl30_final_reconcile import DAY,STAMP,ROSTER,START

def remove(root,names):
    p=root/"receipt.json";r=json.loads(p.read_text())
    for n in names:(root/n).unlink(missing_ok=True)
    r["requests"]=[x for x in r["requests"] if x["file"] not in names]
    p.write_text(json.dumps(r))

class Complement(unittest.TestCase):
    def make(self,root,price=400,corrupt=False):
        first=root/"first";second=root/"second"
        roster,starts,_=captured(first)
        captured(second,price=price,stamp="2026-11-28T13:00:00Z")
        remove(first,{"payout_meeting.html","payout_menu.html"})
        remove(second,{f"r{n:02d}_result.html" for n in range(1,13)})
        if corrupt:(second/"results_meeting.html").write_bytes(b"bad result family")
        return first,second,roster,starts
    def replay(self,entries,roster,starts):
        return replay_history(None,day=DAY,repo="papaneko-ai/kyoto-keiba-ai",key="a"*64,current_run=None,roster=roster,starts=starts,archive_entries=entries)
    def test_complement_and_independent_payout_when_result_corrupt(self):
        for corrupt in (False,True):
            with tempfile.TemporaryDirectory() as tmp:
                first,second,roster,starts=self.make(Path(tmp),corrupt=corrupt)
                self.assertIn("payout_meeting.html",reopen_navigation(second,DAY,only_payouts=True)[0])
                before={str(p):sha256(p.read_bytes()).hexdigest() for root in (first,second) for p in root.iterdir()}
                rows=[(101,first,None),(102,second,None)]
                report=self.replay(rows,roster,starts)
                x=report["cross_run_source_support"]["races"]["1"]
                self.assertEqual(x["state"],"CROSS_RUN_SUPPORT_AVAILABLE")
                self.assertEqual((x["result_run_id"],x["payout_run_id"]),("101","102"))
                self.assertEqual(set(x["fields"]),{"quinella_payout","bracket_quinella_payout"})
                self.assertEqual(x["fields"]["quinella_payout"]["source"]["value"]["payout_per_100"],{"1-2":400})
                self.assertFalse(x["strict_finality_credit"]);self.assertFalse(x["settlement_authorized"])
                self.assertEqual(report["races"]["1"]["state"],"NO_EXPLICIT_FINAL_OBSERVATION")
                self.assertEqual(report["cross_run_source_support"],self.replay(list(reversed(rows)),roster,starts)["cross_run_source_support"])
                coverage={"day":DAY,"totals":{},"races":{str(n):{"state":"ROSTER_VERIFIED","named_roster_digest":digest(ROSTER),"start_utc":START,"missing":["official_result","official_payout"]} for n in range(1,13)}}
                union=include_postrace(coverage,report,roster=roster,starts=starts)
                self.assertEqual(union["totals"]["cross_run_payout_content_support"],1)
                self.assertEqual(union["totals"]["official_payout"],0)
                self.assertEqual(union["races"]["1"]["cross_run_postrace_support"],x)
                self.assertEqual(before,{str(p):sha256(p.read_bytes()).hexdigest() for root in (first,second) for p in root.iterdir()})
    def test_mismatch_not_replaced_by_older_payout(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);first,second,roster,starts=self.make(root,price=500)
            old=root/"old";captured(old,stamp="2026-11-28T12:10:00Z")
            remove(old,{f"r{n:02d}_result.html" for n in range(1,13)})
            report=self.replay([(101,first,None),(102,old,None),(103,second,None)],roster,starts)
            x=report["cross_run_source_support"]["races"]["1"]
            self.assertEqual(x["payout_run_id"],"103")
            self.assertNotIn("quinella_payout",x["fields"])
            self.assertIn("bracket_quinella_payout",x["fields"])
            self.assertEqual(report["races"]["1"]["state"],"NO_EXPLICIT_FINAL_OBSERVATION")
    def test_same_timestamp_conflict_and_invalid_payout_not_certified(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);first,second,roster,starts=self.make(root)
            third=root/"third";captured(third,price=500,stamp="2026-11-28T13:00:00Z")
            remove(third,{f"r{n:02d}_result.html" for n in range(1,13)})
            x=self.replay([(101,first,None),(102,second,None),(103,third,None)],roster,starts)["cross_run_source_support"]["races"]["1"]
            self.assertEqual(x["state"],"LATEST_TIMESTAMP_CONFLICT");self.assertEqual(x["fields"],{})
            (second/"payout_meeting.html").write_bytes(b"tampered")
            x=self.replay([(101,first,None),(102,second,None)],roster,starts)["cross_run_source_support"]["races"]["1"]
            self.assertEqual(x["fields"],{})
