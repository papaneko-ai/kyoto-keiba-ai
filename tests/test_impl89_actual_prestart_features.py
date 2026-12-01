import unittest,copy
from diagnostics.impl89_actual_prestart_features import *
class ActualFeatureTests(unittest.TestCase):
    def test_prior_features_no_future_and_zero_real(self):
        row={"date":"2026-11-01","field_size":10,"finish_position":4,"surface":"芝","distance_m":1600}
        p={"prior_rows":[row],"invalid_rows":[],"profile_captured_before_cutoff":True}
        v=profile_values(p,DAY)
        self.assertEqual(v["recent_three_mean_finish_percentile"],6/9)
        self.assertEqual(v["recent_three_wins"],0)
        self.assertEqual(profile_values({**p,"prior_rows":[]},DAY),{})
        with self.assertRaises(ValueError):profile_values({**p,"prior_rows":[{**row,"date":"2026-11-29"}]},DAY)
        self.assertEqual(date_values(["2026-11-01"],DAY),{"recent_90day_date_count":1,"last_observed_prior_race_days_ago":28})
    def test_time_and_conflict_locality(self):
        start="2026-11-29T06:00:00Z";ref=REFS[0]
        src=proof(ref,"a"*64,"2026-11-29T01:00:00Z")
        late=proof(ref,"b"*64,start)
        self.assertFalse(eligible(late,DAY,start))
        def slot(v):
            return {"races":{"1":{"race":1,"start_utc":start,"roster_digest":"c"*64,"card":src,
                "horses":{"1":{"number":1,"frame":1,"name":"A","cancelled":False,"profile_state":"SOURCE_NOT_ESTABLISHED",
                "fields":{"recent_three_wins":observed(v,src),"assigned_weight_kg":observed(55,src),"prior_valid_finishes":observed(3,late)}}}}}}
        s=[slot(0),slot(1)];d=combine_slots(s,DAY);r=d["rows"][0]
        self.assertEqual(r["fields"]["recent_three_wins"]["interpretation"],"CONFLICT")
        self.assertEqual(r["fields"]["assigned_weight_kg"]["value"],55)
        self.assertIsNone(r["fields"]["prior_valid_finishes"]["value"])
        self.assertEqual(combine_slots(list(reversed(s)),DAY)["rows"],d["rows"])
        self.assertEqual(summary(d)["numeric_or_categorical_values"],1)
    def test_encrypted_export_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"sealed";data={"day":DAY,"rows":[{"feature":123}]}
            manifest=seal_dataset(data,p,"ab"*32,"1")
            self.assertEqual(set(x.name for x in p.iterdir()),{"manifest.json","feature_dataset.json.aesgcm"})
            raw=(p/"feature_dataset.json.aesgcm").read_bytes()
            self.assertEqual(sha(raw),manifest["ciphertext_sha256"])
            box=AESGCM(bytes.fromhex("ab"*32))
            self.assertEqual(json.loads(box.decrypt(bytes.fromhex(manifest["nonce_hex"]),raw,manifest["aad"].encode())),data)
