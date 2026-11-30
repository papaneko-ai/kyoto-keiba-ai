import unittest,tempfile,json
from pathlib import Path
from hashlib import sha256
from diagnostics.kyoto_impl44_moisture_capture import parse_original,capture,replay,URL,ORIGINAL
DAY="20261129";STAMP="2026-11-29T00:30:00Z"
def fixture(time="11月29日（日曜）6時00分",turf='<span class="mg">9.0</span><span class="m4c">9.2</span>',dirt='<span class="mg">5.8</span><span class="m4c">6.6</span>',venue="京都"):
    return ('<div id="moist_data_list"><div title="'+venue+'"><div class="unit"><div class="time">'+time+'</div><div class="turf">'+turf+'</div><div class="dirt">'+dirt+'</div></div></div></div>').encode("cp932")
class Moisture(unittest.TestCase):
    def test_observed_classes_are_position_independent(self):
        r=parse_original(fixture(turf='<span class="m4c">9.2</span><span class="mg">9.0</span>'),DAY,URL,STAMP)
        self.assertEqual(r["observations"][0]["fields"],{"turf_moisture_finish_pct":"9","turf_moisture_turn4_pct":"9.2","dirt_moisture_finish_pct":"5.8","dirt_moisture_turn4_pct":"6.6"})
        self.assertEqual(r["observations"][0]["measurement_utc"],"2026-11-28T21:00:00+00:00")
        self.assertFalse(r["official_publication_time_verified"])
    def test_bad_cell_does_not_block_other_fields(self):
        r=parse_original(fixture(turf='<span class="mg">bad</span><span class="m4c">9.2</span>'),DAY,URL,STAMP)
        self.assertEqual(len(r["observations"][0]["fields"]),3)
        self.assertEqual(r["observations"][0]["missing_fields"],["turf_moisture_finish_pct"])
    def test_date_venue_and_future_rejections(self):
        for label in ("11月28日（土曜）6時00分","11月29日（土曜）6時00分","11月29日（日曜）10時00分"):
            self.assertEqual(parse_original(fixture(time=label),DAY,URL,STAMP)["observations"],[])
        with self.assertRaises(ValueError):parse_original(fixture(venue="東京"),DAY,URL,STAMP)
        with self.assertRaises(ValueError):parse_original(fixture(),DAY,URL+"?guess=1",STAMP)
    def test_raw_retained_and_replay_rejects_tampering(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/"raw";raw=fixture();r=capture(root,DAY,lambda u:raw,lambda:STAMP)
            self.assertEqual(r["state"],"ORIGINAL_PARSED")
            self.assertEqual(replay(root,DAY),r["observation"])
            (root/ORIGINAL).write_bytes(raw+b"x")
            with self.assertRaises(ValueError):replay(root,DAY)
    def test_late_future_meeting_original_is_replayable(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/"raw";day="20270104";stamp="2027-01-04T13:00:00Z"
            r=capture(root,day,lambda _:fixture(time="1月4日（月曜）6時00分"),lambda:stamp)
            self.assertEqual(r["state"],"ORIGINAL_PARSED")
            self.assertEqual(len(replay(root,day)["observations"][0]["fields"]),4)
    def test_duplicate_location_only_rejects_cell(self):
        r=parse_original(fixture(turf='<span class="mg">9.0</span><span class="mg">9.1</span><span class="m4c">9.2</span>'),DAY,URL,STAMP)
        self.assertEqual(len(r["observations"][0]["fields"]),3)
    def test_original_replay_ignores_stale_interpretation(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/"raw";r=capture(root,DAY,lambda _:fixture(),lambda:STAMP)
            p=root/"receipt.json";stored=json.loads(p.read_text())
            stored["observation"]["observations"]=[]
            p.write_text(json.dumps(stored))
            self.assertEqual(replay(root,DAY),r["observation"])
if __name__=="__main__":unittest.main()
