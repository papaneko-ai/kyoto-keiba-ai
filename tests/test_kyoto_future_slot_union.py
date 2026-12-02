import copy,unittest
from diagnostics.kyoto_future_slot_union import merge_caches,sp_options
from diagnostics.kyoto_future_source_bridge import cache_for,choose
DAY="20270104";T="2027-01-04T00:00:00+00:00";START="2027-01-04T02:00:00+00:00"
R=[1,2,"pc","a"*40,"b"*64];S=[3,4,"sp","c"*40,"d"*64]
class Union(unittest.TestCase):
    def test_resume_and_dedup(self):
        a=cache_for(DAY,[R],[{"ref":R,"races":{"1":{"race":1}}}])
        b=cache_for(DAY,[S],(),[{"ref":S,"races":{"2":{"weights":{"1":{"body_weight_kg":480}}}}}])
        u=merge_caches([a,b],DAY)
        self.assertEqual(u,merge_caches([b,a,u],DAY))
        self.assertEqual(len(u["archive_refs"]),2)
    def test_conflict_local(self):
        a=cache_for(DAY,[R],[{"ref":R,"races":{"1":{"race":1}}}])
        b=copy.deepcopy(a);b["pc_slots"][0]["races"]["1"]["race"]=2
        c=cache_for(DAY,[S],(),[{"ref":S,"races":{"2":{}}}])
        out=merge_caches([a,b,c],DAY)
        self.assertEqual(out,merge_caches([c,b,a],DAY))
        self.assertFalse(out["pc_slots"]);self.assertEqual(len(out["sp_slots"]),1)
        self.assertEqual(out,merge_caches([a,out],DAY))
    def test_new_mobile_races(self):
        a=cache_for(DAY,[S],(),[{"ref":S,"races":{"1":{"weights":{}}}}])
        b=cache_for(DAY,[S],(),[{"ref":S,"races":{"2":{"weights":{}}}}])
        out=merge_caches([a,b],DAY)
        self.assertEqual(set(out["sp_slots"][0]["races"]),{"1","2"})
        self.assertEqual(out,merge_caches([b,a],DAY))
    def test_same_time_values(self):
        p={"captured_at_utc":T,"run_id":1,"source_sha256":"a"*64}
        self.assertIsNone(choose([(450,p),(470,p)]))
        self.assertEqual(choose([(450,p),(470,{**p,"captured_at_utc":"2027-01-04T01:00:00+00:00"})])[0],470)
