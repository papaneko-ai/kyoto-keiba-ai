import json,tempfile,unittest
from pathlib import Path
from diagnostics.kyoto_day_workout_replay import replay
from diagnostics.kyoto_impl33_workout_runtime import append_snapshot,previous
from diagnostics.kyoto_impl30_day_coverage import digest
from test_kyoto_impl33_workout_generic import sample
DAY="20270104";KEY=b"a"*32
class GenericWorkoutReplay(unittest.TestCase):
    def test_late_and_unbound_originals_retained_without_prestart_credit(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);r={"day":DAY,"run_id":55,"snapshots":[]}
            raw=sample().decode().replace("2026年11月28日","2027年1月4日").replace("11/24","1/2").encode()
            for race,stamp in [(9,"2027-01-04T00:00:00Z"),(9,"2027-01-04T08:00:00Z"),(10,"2027-01-04T00:00:00Z")]:
                append_snapshot(p,r,KEY,{"kind":"PRIMARY","race":race,"stamp":stamp,"raw":raw,
                    "url":f"https://white-green.jp/race/{DAY}-kyoto-{race:02d}/"})
            roster={"9":{"roster":{"2":"A","5":"B"},"start":"2027-01-04T04:00:00Z","named_roster_digest":digest(((2,2,"A"),(5,5,"B")))}}
            out=replay(DAY,roster,[(55,p)],KEY)
            self.assertEqual(out["authenticated_snapshots"],3)
            self.assertEqual(sum(x["prestart_observation"] for x in out["source_observations"]),1)
            self.assertEqual(len(out["races"]["9"]["horses"]),2)
            self.assertEqual(out["source_http_requests"],0)
    def test_bad_snapshot_does_not_erase_valid_sibling(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);r={"day":DAY,"run_id":55,"snapshots":[]}
            for n in [1,2]:append_snapshot(p,r,KEY,{"kind":"PRIMARY","race":n,"stamp":"2027-01-04T00:00:00Z","raw":b"x","url":"https://white-green.jp/"})
            (p/"source_000.aesgcm").write_bytes(b"corrupted")
            out=replay(DAY,{},[(55,p)],KEY)
            self.assertEqual(out["authenticated_snapshots"],1)
            self.assertEqual(len(out["errors"]),1)
            self.assertEqual(len(out["source_observations"]),1)

    def test_previous_salvages_sibling_after_corrupt_snapshot(self):
        import shutil
        from unittest.mock import patch
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);r={"day":DAY,"run_id":55,"snapshots":[]}
            for n in [1,2]:append_snapshot(p,r,KEY,{"kind":"PRIMARY","race":n,"stamp":"2027-01-04T00:00:00Z","raw":b"x","url":"https://white-green.jp/"})
            (p/"source_000.aesgcm").write_bytes(b"corrupted")
            def download(rid,name,dest):
                for f in p.iterdir():shutil.copyfile(f,Path(dest)/f.name)
            errors=[]
            from datetime import datetime,timezone
            with patch("diagnostics.kyoto_impl33_workout_runtime.eligible_runs",return_value=[{"id":55}]),patch("diagnostics.kyoto_impl33_workout_runtime.now",return_value=datetime(2027,1,5,tzinfo=timezone.utc)):
                rows=previous(DAY,KEY,SimpleNamespace(download=download),on_error=errors.append)
            self.assertEqual([x["race"] for x in rows],[2])
            self.assertEqual(errors[0]["snapshot"],0)
