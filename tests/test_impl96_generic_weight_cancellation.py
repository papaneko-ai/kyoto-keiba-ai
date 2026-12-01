import copy,unittest
from diagnostics.kyoto_meeting_weight_adapter import apply_cancellations,checked_weights
from diagnostics.kyoto_semantic_data import summarize
from diagnostics.kyoto_sp_weight_union import valid,stamp,FIELDS
DAY="20270104";STAMP="2027-01-03T23:30:00+00:00";START="2027-01-04T01:00:00+00:00"
def fixture():
    card={"state":"SOURCE_VERIFIED","run_id":"1","sha256":"a"*64,"utc":STAMP}
    row={"state":"ROSTER_VERIFIED","racecard":card,"start_utc":START,"named_roster_digest":"b"*64,"roster_digest":"c"*64,"horses":{str(n):{f:{"state":"MISSING"} for f in FIELDS} for n in (1,2,3)},"missing":[f"horse_{n}:{f}:MISSING" for n in (1,2,3) for f in FIELDS]}
    source={"day":DAY,"races":{"1":row},"totals":dict.fromkeys(FIELDS,0)}
    p={"day":DAY,"race":1,"run_id":"1","sha256":"a"*64,"utc":STAMP,"start_utc":START,"named_roster_digest":"b"*64,"roster_digest":"c"*64,"archive_sha256":"d"*64,"artifact_id":1,"cancelled_horses":[2]}
    return source,{"1":p}
class GenericWeightCancellation(unittest.TestCase):
    def test_only_two_cells(self):
        c,p=fixture();old=copy.deepcopy(c);o,a=apply_cancellations(DAY,c,p)
        self.assertEqual(len(a),2);self.assertEqual(c,old);self.assertEqual(o["totals"],c["totals"])
        for f in FIELDS:
            self.assertEqual(o["races"]["1"]["horses"]["2"][f]["state"],"VERIFIED_NOT_APPLICABLE")
            self.assertEqual(o["races"]["1"]["horses"]["1"][f]["state"],"MISSING")
            s=summarize(checked_weights(o))["families"][f]
            self.assertEqual((s["fixed_observed_inventory"],s["not_applicable_verified"],s["unresolved_known_inventory"]),(3,1,2))
        self.assertEqual(apply_cancellations(DAY,o,p),(o,[]))
    def test_reject_bad_binding(self):
        c,p=fixture()
        for k in ("sha256","named_roster_digest","run_id"):
            x=copy.deepcopy(p);x["1"][k]="bad";self.assertEqual(apply_cancellations(DAY,c,x),(c,[]))
    def test_preserve_numeric_and_conflict(self):
        c,p=fixture();row=c["races"]["1"]
        row["horses"]["2"][FIELDS[0]]={"state":"SOURCE_VERIFIED"}
        row["horses"]["2"][FIELDS[1]]={"state":"SAME_TIMESTAMP_CONFLICT"}
        self.assertEqual(apply_cancellations(DAY,c,p),(c,[]))
    def test_jst(self):
        p={"sha256":"a"*64,"value_digest":"b"*64,"utc":STAMP}
        self.assertTrue(valid(p,DAY,stamp(START)))
        self.assertFalse(valid({**p,"utc":"2027-01-03T14:59:00+00:00"},DAY,stamp(START)))
        self.assertFalse(valid({**p,"utc":START},DAY,stamp(START)))
