import json,unittest,copy
from unittest.mock import patch
from diagnostics.kyoto_g03_independent_partial import verify_partial
from diagnostics.kyoto_g04_all_horse_profiles import capture
from diagnostics.kyoto_impl30_profile_resume import candidates
from diagnostics.kyoto_impl30_day_coverage import extract_slot,combine
from tests import test_kyoto_g04_all_horse_profiles as fixture
DAY=fixture.DAY;STAMP="2026-11-21T00:01:00Z"
class ProfileContinuity(unittest.TestCase):
    setUp=fixture.AllHorseProfile.setUp
    fetch=fixture.AllHorseProfile.fetch
    def pending_card(self,n):
        f=self.root/"g03_receipt.json";d=json.loads(f.read_text())
        r=d["races"][str(n)];r["state"]="ORIGINAL_SAVED_PENDING_PARSE"
        raw=(self.root/f"g03_official_racecard_{n:02d}.html").read_bytes()
        r["original_bytes"]=len(raw)
        for k in ("runners","runner_count","start_time_jst","local_race_key"):r.pop(k,None)
        d["complete"]=False;f.write_text(json.dumps(d))
    def test_pending_g03_does_not_block_profiles_or_coverage(self):
        self.pending_card(2)
        proof=verify_partial(self.root,expected_day=DAY,include_records=True)
        self.assertEqual(len(proof["observed_records"]["2"]["runners"]),3)
        self.assertNotIn("observed_records",verify_partial(self.root,expected_day=DAY))
        r=capture(root=self.root,day=DAY,fetch=self.fetch,clock=lambda:STAMP,allowed=True,allow_partial=True)
        self.assertEqual(r["profile_verified_count"],36)
        self.assertEqual(len(candidates(self.root,DAY,101)),36)
        c=combine(DAY,[extract_slot(self.root,DAY,101)])
        self.assertEqual(c["totals"]["racecards"],12);self.assertEqual(c["totals"]["profile"],36)
    def test_profile_parser_interrupt_preserves_original_binding(self):
        with patch("diagnostics.kyoto_g04_all_horse_profiles.parse_horse_history",side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                capture(root=self.root,day=DAY,fetch=self.fetch,clock=lambda:STAMP,allowed=True,allow_partial=True)
        d=json.loads((self.root/"g04_receipt.json").read_text())
        self.assertFalse(d["capture_complete"]);self.assertFalse(d["all_profiles_parsed"])
        self.assertEqual(d["profiles"][0]["state"],"ORIGINAL_SAVED_PENDING_PARSE")
        self.assertEqual(len(candidates(self.root,DAY,101,include_partial=True)),1)
        self.assertEqual(candidates(self.root,DAY,101),{})
        from diagnostics.kyoto_impl30_day_coverage import extract_slot
        got=extract_slot(self.root,DAY,101)
        self.assertEqual(sum("profile" in h for r in got["races"].values() for h in r["horses"].values()),1)
    def test_same_JST_day_and_actual_cutoff(self):
        r=capture(root=self.root,day=DAY,fetch=self.fetch,clock=lambda:"2026-11-20T23:00:00Z",allowed=True,allow_partial=True)
        self.assertEqual(r["profile_verified_count"],36)
        self.assertEqual(len(candidates(self.root,DAY,101)),36)
        f=self.root/"g04_receipt.json";d=json.loads(f.read_text())
        d["profiles"][0]["race_cutoff_utc"]="2026-11-21T23:59:00Z"
        f.write_text(json.dumps(d))
        self.assertEqual(len(candidates(self.root,DAY,101)),35)
