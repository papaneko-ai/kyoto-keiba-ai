import json,unittest,copy,hashlib
from pathlib import Path
from diagnostics.kyoto_moisture_day_union import build,apply,collect,FIELDS,URL,NEXT_DAYS,FIXED
DAY="20261129";NEXT="20270104"
def context(day):
    d=day[:4]+"-"+day[4:6]+"-"+day[6:]
    return {"schema":"kyoto_impl30_day_source_coverage.v1","day":day,"race_denominator":12,
        "races":{str(n):{"state":"ROSTER_VERIFIED","start_utc":d+"T03:00:00+00:00","named_roster_digest":"b"*64} for n in range(1,13)}}
def source(day,rid,kind="LIVE_CAPTURE",capture="01:00",values=None,measurement="06:00"):
    from datetime import datetime,timedelta,timezone
    d=datetime.strptime(day,"%Y%m%d").replace(tzinfo=timezone(timedelta(hours=9)))
    hour,minute=map(int,measurement.split(":"))
    measured=d.replace(hour=hour,minute=minute).astimezone(timezone.utc).isoformat()
    cap=day[:4]+"-"+day[4:6]+"-"+day[6:]+"T"+capture+":00+00:00"
    return {"run_id":rid,"artifact_id":rid+100,"artifact_sha256":"a"*64,"kind":kind,
        "observation":{"schema":"kyoto_impl44_official_moisture.v1","day":day,"venue":"京都","source_url":URL,
        "source_sha256":"c"*64,"captured_at_utc":cap,"prediction_ready":False,"official_publication_time_verified":False,
        "observations":[{"measurement_utc":measured,"fields":values if values is not None else {f:"9.0" for f in FIELDS}}]}}
def reviewed():
    return {"counts":{f:{"expected":12,"verified":0,"unknown_denominator_races":0} for f in FIELDS},
        "races":[{"race":n,"state":"GAPS","missing":[{"family":f} for f in FIELDS],"bound_evidence":[]} for n in range(1,13)],
        "all_reviewed_cells_present":False,"full_acquisition_certified":False}
class MoistureDay(unittest.TestCase):
    def test_historical_measurement_retained_no_prestart_credit(self):
        s=source(DAY,1,"HISTORICAL_RESEARCH",capture="05:55")
        ledger=build(DAY,context(DAY),[s]);self.assertEqual(ledger["historical_field_count"],4)
        cov=reviewed();merged,added=apply(cov,ledger)
        self.assertEqual(cov,merged);self.assertEqual(sum(added.values()),0)
        self.assertFalse(ledger["prediction_ready"])
    def test_future_live_partial_late_and_conflicting_cells(self):
        a=source(NEXT,1,values={FIELDS[0]:"9",FIELDS[1]:"9.2",FIELDS[2]:"bad"})
        b=source(NEXT,2,values={FIELDS[0]:"9.1",FIELDS[3]:"6.6"})
        late=source(NEXT,3,capture="04:00",values={FIELDS[2]:"5.8"})
        ctx=context(NEXT);ctx["races"]["1"]["start_utc"]="2027-01-04T00:30:00+00:00"
        ctx["races"]["2"]["state"]="ROSTER_OR_START_CONFLICT"
        ledger=build(NEXT,ctx,[a,b,late])
        self.assertEqual(ledger["races"]["3"]["fields"][FIELDS[0]]["state"],"CONFLICT")
        cov=reviewed();merged,added=apply(cov,ledger)
        self.assertEqual(added,{FIELDS[0]:0,FIELDS[1]:10,FIELDS[2]:0,FIELDS[3]:10})
        self.assertTrue(all(t["expected"]==12 for t in merged["counts"].values()))
        self.assertEqual(cov,reviewed())
    def test_later_measurement_and_existing_proof_are_not_overwritten(self):
        a=source(NEXT,1,values={FIELDS[0]:"9"})
        b=source(NEXT,2,capture="02:00",measurement="10:00",values={FIELDS[0]:"8"})
        ledger=build(NEXT,context(NEXT),[a,b])
        self.assertEqual(ledger["races"]["1"]["fields"][FIELDS[0]]["proof"]["value_pct"],"8")
        c=reviewed();c["races"][0]["missing"].pop(0);c["counts"][FIELDS[0]]["verified"]=1
        c["races"][0]["bound_evidence"].append({"family":FIELDS[0],"sha256":"d"*64})
        merged,added=apply(c,ledger)
        self.assertEqual(added[FIELDS[0]],11);self.assertEqual(merged["races"][0]["bound_evidence"],c["races"][0]["bound_evidence"])
        self.assertEqual(merged["counts"][FIELDS[0]]["verified"],12)
    def test_invalid_proof_in_one_cell_preserves_other_fields_and_races(self):
        ledger=build(NEXT,context(NEXT),[source(NEXT,1)])
        ledger["races"]["1"]["fields"][FIELDS[0]]["proof"]["sha256"]="invalid"
        cov=reviewed();merged,added=apply(cov,ledger)
        self.assertEqual(added[FIELDS[0]],11)
        self.assertTrue(all(added[f]==12 for f in FIELDS[1:]))
        self.assertEqual(len(merged["moisture_cell_errors"]),1)
        self.assertEqual(cov,reviewed())
    def test_invalid_live_day_and_future_measurement_not_promoted(self):
        s=source(DAY,1);self.assertEqual(build(DAY,context(DAY),[s])["historical_field_count"],0)
        s=source(NEXT,1,capture="01:00",measurement="11:00")
        self.assertEqual(build(NEXT,context(NEXT),[s])["historical_field_count"],0)
    def test_fixed_research_archive_is_reopened_and_kind_bound(self):
        a={"id":FIXED["original_artifact_id"],"expired":False,"size_in_bytes":20,"digest":"sha256:"+FIXED["original_artifact_sha256"]}
        s=source(DAY,1,"HISTORICAL_RESEARCH",capture="05:55")["observation"]
        s.update(source_sha256=FIXED["raw_sha256"],captured_at_utc=FIXED["capture_utc"])
        def get(path):return {"total_count":1,"artifacts":[a]}
        def read(day,rid,art,key,reader,**kw):
            self.assertEqual((day,rid,art),(DAY,FIXED["original_run"],a))
            self.assertFalse(kw["require_live"]);return {"observation":s}
        out=collect(DAY,"key","reader",get=get,read=read)
        self.assertEqual(out["sources"][0]["kind"],"HISTORICAL_RESEARCH")
        a["digest"]="sha256:"+"0"*64
        self.assertEqual(collect(DAY,"key","reader",get=get,read=read)["sources"],[])
    def test_live_archive_identity_workflow_revision_and_clock(self):
        p=Path(__file__).resolve().parents[1]/".github/workflows/kyoto-moisture-source.yml"
        raw=p.read_bytes();blob=hashlib.sha1(("blob "+str(len(raw))).encode()+bytes([0])+raw).hexdigest()
        r={"id":101,"created_at":"2027-01-03T23:17:00Z","head_sha":"1"*40,
           "head_repository":{"full_name":"papaneko-ai/kyoto-keiba-ai"},"head_branch":"main",
           "path":".github/workflows/kyoto-moisture-source.yml","event":"workflow_dispatch","status":"completed"}
        a={"id":201,"name":"kyoto-moisture-101-20270104","digest":"sha256:"+"a"*64,"size_in_bytes":20,"expired":False}
        o=source(NEXT,101,capture="00:00")["observation"]
        result={"observation":o,"requested_at_utc":"2027-01-03T23:18:00Z"}
        def get(path):
            if "/runs?" in path:return {"total_count":1,"workflow_runs":[r]}
            if path.startswith("contents/"):return {"sha":blob}
            if "/artifacts?" in path:return {"total_count":1,"artifacts":[a]}
            raise AssertionError(path)
        def read(day,rid,artifact,key,reader,**kw):
            self.assertTrue(kw["require_live"]);self.assertEqual(artifact,a);return result
        out=collect(NEXT,"key","reader",get=get,read=read)
        self.assertEqual([x["kind"] for x in out["sources"]],["LIVE_CAPTURE"],out)
        original=blob;blob="2"*40
        self.assertEqual(collect(NEXT,"key","reader",get=get,read=read)["sources"],[])
        blob=original
        result["requested_at_utc"]="2027-01-03T23:16:00Z"
        self.assertEqual(collect(NEXT,"key","reader",get=get,read=read)["sources"],[])
        r["head_branch"]="unapproved"
        self.assertFalse(collect(NEXT,"key","reader",get=get,read=read)["index_complete"])
    def test_live_workflow_guard_is_exact_and_no_native_schedule(self):
        p=Path(__file__).resolve().parents[1]/".github/workflows/kyoto-moisture-source.yml";s=p.read_text()
        self.assertIn("workflow_dispatch:",s)
        self.assertNotIn("schedule:",s)
        for d in NEXT_DAYS:self.assertIn(d,s)
        self.assertIn("github.ref == 'refs/heads/main'",s)
        self.assertIn("MOISTURE-SOURCE-ONLY",s)
        self.assertIn(FIXED["source"],s)
        self.assertIn("KYOTO_MOISTURE_HTTP_APPROVED: 'YES'",s)
        self.assertIn("if-no-files-found: error",s)
if __name__=="__main__":unittest.main()
