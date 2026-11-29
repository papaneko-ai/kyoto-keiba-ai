import copy,unittest
from datetime import datetime,timezone
from diagnostics.kyoto_weekend_closure_review import index,slots,coverage_gaps,REPO,PREFIX,FAMILIES,HORSE,TRACK,MARKETS,EXTRA
DAY="20261129";FILE="two-source-production-observer.yml";NOW=datetime(2026,11,29,14,tzinfo=timezone.utc)
def workouts(d):
 w={"schema":"kyoto_independent_workout_day_replay.v1","day":DAY,"races":{}}
 for n,r in d["races"].items():
  if r.get("state")!="ROSTER_VERIFIED":continue
  w["races"][n]={"named_roster_digest":r["named_roster_digest"],"start":r["start_utc"],"horses":{h:{"state":"INDEPENDENT_WORKOUT_SOURCE_REPLAYED","mode":"PRIMARY","value_digest":"c"*64,"record_count":2,"source_proofs":[{"run_id":"3","sha256":"d"*64,"utc":"2026-11-28T11:00:00+00:00","provider":"white-green.jp"}]} for h in r["horses"] if r["horses"][h].get("workout")}}
 return w
def assess(day,d,allowed):
 return coverage_gaps(day,d,allowed,workouts(d),[3])
def run(rid=1,event="schedule",title="kyoto-native:15 0 29 11 *"):
 return {"id":rid,"event":event,"name":title,"head_repository":{"full_name":REPO},"head_branch":"main","path":PREFIX+FILE,"head_sha":"a"*40,"created_at":"2026-11-29T00:17:00Z","status":"completed","conclusion":"success"}
def data():
 def proof(after=False):
  return {"state":"SOURCE_VERIFIED","run_id":"1","utc":"2026-11-29T10:00:00Z" if after else "2026-11-29T00:00:00Z","sha256":"a"*64,"value_digest":"b"*64}
 r={"state":"ROSTER_VERIFIED","roster_digest":"a"*64,"named_roster_digest":"b"*64,"start_utc":"2026-11-29T05:00:00Z","racecard":proof(),"horses":{str(n):{f:proof() for f in HORSE} for n in (1,2)},"track":{f:proof() for f in TRACK},"supplementary_track_observations":{f:proof() for f in EXTRA},"markets":{f:{**proof(),"cancelled_horses":[]} for f in MARKETS},"paired_same_slot":True,"postrace":{"state":"DUAL_PAGE_FINAL_SOURCE_RECONCILED","run_id":"1","result":proof(True),"payout":proof(True)}}
 return {"schema":"kyoto_impl30_day_source_coverage.v1","day":DAY,"race_denominator":12,"postrace_history_index_complete":True,"races":{str(n):copy.deepcopy(r) for n in range(1,13)}}
class ClosureTests(unittest.TestCase):
 def test_night_reader_is_separately_pinned_and_preserves_postrace_producer(self):
  from pathlib import Path
  from diagnostics.kyoto_impl30_collector_selection import POSTRACE_INDEPENDENT_READER_RECEIPT as rec, POSTRACE_REFUND_RECEIPT as previous, POSTRACE_SP_INPUT_RECEIPT as producer
  wf=Path(__file__).resolve().parents[1]/".github/workflows"
  text=(wf/"kyoto-weekend-closure-review.yml").read_text()
  from diagnostics.kyoto_impl30_collector_selection import SP_CURRENT_WEIGHT_READER_RECEIPT as weight_reader
  self.assertEqual(weight_reader["previous_reader_source"],rec["source"])
  self.assertEqual(weight_reader["preflight_run"],46228036279)
  self.assertEqual(weight_reader["original_replay_run"],46228065299)
  self.assertEqual(weight_reader["day"],DAY)
  self.assertNotEqual(weight_reader["source"],producer["source"])
  from diagnostics.kyoto_impl30_collector_selection import POSTRACE_ITEM_READER_RECEIPT as item_reader
  self.assertEqual(item_reader["previous_reader_source"],weight_reader["source"])
  self.assertEqual(item_reader["original_replay_run"],46229366408)
  self.assertEqual(item_reader["preflight_run"],46229165420)
  self.assertNotEqual(item_reader["source"],producer["source"])
  from diagnostics.kyoto_impl30_collector_selection import CURRENT_CONDITION_READER_RECEIPTS as readers
  self.assertEqual(readers["20261128"]["previous_reader"],previous["source"])
  self.assertEqual(readers["20261129"]["previous_reader"],item_reader["source"])
  self.assertEqual(readers["20261128"]["actual_parser_proof_run"],46246836477)
  self.assertEqual(readers["20261129"]["actual_parser_proof_run"],46246836477)
  pin="${{ env.TARGET_DAY == '20261129' && '"+readers["20261129"]["reader"]+"' || '"+readers["20261128"]["reader"]+"' }}"
  self.assertIn("ref: "+pin+"\n          path: trusted-reader",text)
  self.assertIn('test "$(git rev-parse HEAD)" = "'+pin+'"',text)
  self.assertEqual(rec["previous_reader_source"],previous["source"])
  self.assertEqual(rec["validated_daytime_source"],"bf0504b524291915627ab0998218ce2f5a9e2188")
  self.assertEqual(rec["preflight_run"],46219494209)
  self.assertNotEqual(rec["source"],producer["source"])
  producer_text=(wf/"kyoto-20261128-29-postrace-evidence.yml").read_text()
  from diagnostics.kyoto_impl30_collector_selection import POSTRACE_INPUT_INDEPENDENCE_RECEIPT as repair
  self.assertEqual(repair["previous_source"],producer["source"])
  self.assertEqual(repair["preflight_run"],46230543512)
  self.assertNotEqual(repair["source"],item_reader["source"])
  producer_ref="${{ inputs.race_day == '20261129' && '"+repair["source"]+"' || '"+producer["source"]+"' }}"
  self.assertIn("ref: "+producer_ref,producer_text)
  self.assertIn('test "$(git rev-parse HEAD)" = "'+producer_ref+'"',producer_text)
  self.assertNotIn(rec["source"],producer_text)
  self.assertNotIn(weight_reader["source"],producer_text)
  self.assertNotIn(item_reader["source"],producer_text)
 def test_exact_native_slots_not_inferred_from_dispatch_count(self):
  rs=[run()]+[run(i,"workflow_dispatch","workflow_dispatch") for i in (2,3,4)]
  v=slots(DAY,FILE,index(DAY,FILE,{"total_count":4,"workflow_runs":rs}),NOW)
  self.assertEqual([x["state"] for x in v],["NATIVE_RUN_COMPLETED"]+["NATIVE_SLOT_NOT_OBSERVED"]*3)
  self.assertEqual(v[0]["late_seconds"],120)
 def test_external_slot_observations_are_not_native_or_source_credit(self):
  from diagnostics.kyoto_weekend_closure_review import external_slots
  rs=[run(),run(2,"workflow_dispatch","workflow_dispatch")]
  v=external_slots(DAY,FILE,index(DAY,FILE,{"total_count":2,"workflow_runs":rs}),NOW)
  self.assertEqual([x["state"] for x in v],["DISPATCH_COMPLETED"]+["DISPATCH_NOT_OBSERVED"]*3)
  self.assertEqual(v[0]["run_ids"],[2]);self.assertFalse(v[0]["provider_proved"]);self.assertFalse(v[0]["source_success_certified"])
  rs.append(run(3,"workflow_dispatch","workflow_dispatch"))
  self.assertEqual(external_slots(DAY,FILE,index(DAY,FILE,{"total_count":3,"workflow_runs":rs}),NOW)[0]["state"],"DISPATCH_AMBIGUOUS")
 def test_overdue_dispatch_worklist_distinguishes_wait_and_running_without_root_cause_credit(self):
  from datetime import timedelta
  from diagnostics.kyoto_weekend_closure_review import external_slots
  from diagnostics.kyoto_fixed_risk_worklist import continuity_worklist
  from datetime import datetime
  registered=datetime(2026,11,29,0,17,tzinfo=timezone.utc)
  row={**run(2,"workflow_dispatch","workflow_dispatch"),"status":"queued","conclusion":None,"run_started_at":None}
  def view(row,minutes):
   entries=index(DAY,FILE,{"total_count":1,"workflow_runs":[row]})
   return external_slots(DAY,FILE,entries,registered+timedelta(minutes=minutes))[0]
  self.assertEqual(view(row,4)["state"],"DISPATCH_UNFINISHED")
  q=view(row,5);self.assertEqual(q["state"],"DISPATCH_QUEUE_STATUS_OVERDUE")
  self.assertEqual(q["timing_evidence"]["age_seconds"],300)
  self.assertFalse(q["timing_evidence"]["producer_job_started_proved"])
  running={**row,"status":"in_progress","run_started_at":"2026-11-29T00:18:00Z"}
  self.assertEqual(view(running,39)["state"],"DISPATCH_UNFINISHED")
  stuck=view(running,40);self.assertEqual(stuck["state"],"DISPATCH_UNFINISHED_OVERDUE")
  self.assertEqual(stuck["timing_evidence"]["run_started_at"],"2026-11-29T00:18:00+00:00")
  for v in (q,stuck):
   rows=continuity_worklist(DAY,{FILE:{"index_complete":True,"external_dispatch_slots":[v],"runs":[]}})["rows"]
   self.assertEqual(len(rows),1);self.assertEqual(rows[0]["candidate_run_ids"],[2])
   self.assertEqual(rows[0]["timing_evidence"],v["timing_evidence"])
   self.assertFalse(rows[0]["root_cause_proved"]);self.assertFalse(rows[0]["source_success_certified"])
  for status,conclusion,state in (("completed","success","DISPATCH_COMPLETED"),("completed","failure","DISPATCH_UNSUCCESSFUL"),("unknown",None,"DISPATCH_UNFINISHED"),("in_progress","success","DISPATCH_UNFINISHED")):
   self.assertEqual(view({**row,"status":status,"conclusion":conclusion},60)["state"],state)
  self.assertIsNone(view({**running,"run_started_at":"2026-11-29T00:16:00Z"},40)["timing_evidence"]["run_started_at"])
  self.assertEqual(view(row,-1)["state"],"DISPATCH_UNFINISHED")
 def test_sp_run_credit_is_market_only(self):
  d=data();r=d["races"]["1"]
  for m in MARKETS:r["markets"][m]["run_id"]="8"
  r["racecard"]["run_id"]="8"
  v=coverage_gaps(DAY,d,[1],workouts(d),[3],allowed_sp_market_run_ids=[8])
  self.assertEqual(v["counts"]["quinella"]["verified"],12)
  self.assertEqual(v["counts"]["paired_market_same_slot"]["verified"],12)
  self.assertEqual(v["counts"]["racecard"]["verified"],11)
 def test_sp_only_roster_credit_requires_exact_independent_card_not_market_id(self):
  d=data();r=d["races"]["1"];r["roster_source_channel"]="SP"
  r["racecard"].update(run_id="8",channel="SP",source_kind="INDEPENDENT_SP_PRESTART_ROSTER")
  p={k:r[k] for k in ("roster_digest","named_roster_digest","start_utc")}
  p["racecard"]={k:v for k,v in r["racecard"].items() if k not in ("state","run_id")}
  p["horses"]={"1":{},"2":{}}
  slots=[{"day":DAY,"run_id":"8","races":{"1":p}}]
  def check(doc,source=slots,allowed=(8,)):
   return coverage_gaps(DAY,doc,[1,8],workouts(doc),[3],allowed_sp_market_run_ids=allowed,verified_sp_roster_slots=source)
  good=check(d)
  self.assertEqual(good["counts"]["racecard"]["verified"],12)
  self.assertEqual(good["counts"]["profile"]["verified"],22)
  self.assertEqual(good["counts"]["prior_form"]["verified"],22)
  self.assertFalse(good["all_reviewed_cells_present"])
  self.assertEqual(check(d,[])["counts"]["racecard"]["verified"],11)
  self.assertEqual(check(d,slots,())["counts"]["racecard"]["verified"],11)
  for field,value in (("sha256","f"*64),("run_id","9"),("utc","2026-11-29T00:01:00Z"),("source_kind","OTHER")):
   bad=copy.deepcopy(d);bad["races"]["1"]["racecard"][field]=value
   result=check(bad);self.assertEqual(result["counts"]["racecard"]["verified"],11)
   self.assertEqual(result["counts"]["profile"]["unknown_denominator_races"],1)
  bad=copy.deepcopy(d);bad["races"]["1"]["named_roster_digest"]="f"*64
  self.assertEqual(check(bad)["counts"]["racecard"]["verified"],11)
 def test_sp_track_credit_requires_exact_independently_reopened_cell(self):
  d=data();r=d["races"]["1"]
  p={k:r[k] for k in ("roster_digest","named_roster_digest","start_utc")}
  q={**r["track"]["weather"],"channel":"SP","source_kind":"INDEPENDENT_SP_PRESTART_CARD","run_id":"8"}
  r["track"]["weather"]=q
  p["track"]={"weather":{k:v for k,v in q.items() if k not in ("state","run_id")}}
  source=[{"day":DAY,"run_id":"8","races":{"1":p}}]
  def evaluate(slots,allowed=(8,)):
   return coverage_gaps(DAY,d,[1],allowed_sp_market_run_ids=allowed,verified_sp_roster_slots=slots)
  self.assertEqual(evaluate(source)["counts"]["weather"]["verified"],12)
  self.assertEqual(evaluate([])["counts"]["weather"]["verified"],11)
  self.assertEqual(evaluate(source,())["counts"]["weather"]["verified"],11)
  bad=copy.deepcopy(source);bad[0]["races"]["1"]["track"]["weather"]["sha256"]="f"*64
  self.assertEqual(evaluate(bad)["counts"]["weather"]["verified"],11)
  bad=copy.deepcopy(source);bad[0]["races"]["1"]["named_roster_digest"]="f"*64
  self.assertEqual(evaluate(bad)["counts"]["weather"]["verified"],11)
 def test_conflict_retains_source_proofs_and_independent_track_not_horse_credit(self):
  d=data();r=d["races"]["1"]
  def stripped(v):return {k:x for k,x in v.items() if k not in ("state","run_id")}
  a={k:r[k] for k in ("roster_digest","named_roster_digest","start_utc")}
  a.update(run_id="1",origin="PC_OR_AUX",racecard=stripped(r["racecard"]),
    horses={"1":{"profile":stripped(r["horses"]["1"]["profile"])}},
    track={"weather":stripped(r["track"]["weather"])},markets={})
  b=copy.deepcopy(a);b.update(run_id="2",roster_digest="e"*64,start_utc="2026-11-29T04:00:00Z")
  b["horses"]={"1":{"prior_form":stripped(r["horses"]["1"]["prior_form"])}}
  d["races"]["1"]={"state":"ROSTER_OR_START_CONFLICT","retained_conflict_sources":[a,b],
    "independent_track_cutoff_utc":b["start_utc"],"track":{"weather":r["track"]["weather"]}}
  v=coverage_gaps(DAY,d,[1,2]);q=v["races"][0]
  self.assertEqual(v["counts"]["weather"]["verified"],12)
  self.assertEqual(v["counts"]["racecard"]["verified"],11)
  self.assertEqual(v["counts"]["profile"]["unknown_denominator_races"],1)
  self.assertEqual(v["counts"]["profile"]["verified"],22)
  self.assertEqual(len(q["retained_conflict_sources"]),2)
  self.assertFalse(q["merged_conflict_certified"])
  self.assertIn("prior_form",[x["family"] for x in q["retained_conflict_sources"][1]["source_bound_cells"]])
  d["races"]["1"]["track"]["weather"]={**r["track"]["weather"],"sha256":"f"*64}
  self.assertEqual(coverage_gaps(DAY,d,[1,2])["counts"]["weather"]["verified"],11)
  self.assertEqual(coverage_gaps(DAY,d,[1])["counts"]["weather"]["verified"],11)
 def test_duplicate_native_and_index(self):
  rs=[run(),run(2)]
  self.assertEqual(slots(DAY,FILE,index(DAY,FILE,{"total_count":2,"workflow_runs":rs}),NOW)[0]["state"],"NATIVE_SLOT_AMBIGUOUS")
  for bad in ({"total_count":3,"workflow_runs":rs},{"total_count":2,"workflow_runs":[run(),run()]},{"total_count":1,"workflow_runs":[{**run(),"head_branch":"other"}]}):
   with self.assertRaises(ValueError):index(DAY,FILE,bad)
 def test_every_required_family_mutation(self):
  d=data();v=assess(DAY,d,[1,2]);self.assertTrue(v["all_reviewed_cells_present"]);self.assertFalse(v["full_acquisition_certified"])
  for f in FAMILIES:
   d=data();r=d["races"]["1"]
   if f=="racecard":r[f]={}
   elif f in HORSE:r["horses"]["1"][f]={}
   elif f in TRACK:r["track"][f]={}
   elif f in MARKETS:r["markets"][f]={}
   elif f in EXTRA:r["supplementary_track_observations"][f]={}
   elif f=="paired_market_same_slot":r["paired_same_slot"]=False
   else:r["postrace"]["result" if f=="official_result" else "payout"]={}
   v=assess(DAY,d,[1,2]);self.assertFalse(v["all_reviewed_cells_present"],f);self.assertLess(v["counts"][f]["verified"],v["counts"][f]["expected"],f)
 def test_green_summary_not_accepted_unknown_denominator_and_conflict(self):
  d=data();d["full_data_acquisition_certified"]=True;d["races"]["1"]={"state":"ROSTER_OR_START_CONFLICT"}
  v=assess(DAY,d,[1,2]);self.assertEqual(v["counts"]["profile"]["unknown_denominator_races"],1);self.assertFalse(v["all_reviewed_cells_present"])
 def test_wrong_day_and_poststart_source(self):
  for utc in ("2026-11-28T00:00:00Z","2026-11-29T05:00:00Z","2026-11-29T05:01:00Z"):
   d=data();d["races"]["1"]["racecard"]["utc"]=utc
   self.assertFalse(assess(DAY,d,[1,2])["all_reviewed_cells_present"])
 def test_pair_different_run(self):
  d=data();d["races"]["1"]["markets"]["quinella"]["run_id"]="2"
  self.assertEqual(assess(DAY,d,[1,2])["counts"]["paired_market_same_slot"]["verified"],11)
 def test_missing_origin_and_cancellation_proof(self):
  for bad in ("99",None):
   d=data();d["races"]["1"]["racecard"]["run_id"]=bad
   self.assertEqual(assess(DAY,d,[1,2])["counts"]["racecard"]["verified"],11)
  d=data();del d["races"]["1"]["markets"]["quinella"]["cancelled_horses"];del d["races"]["1"]["markets"]["bracket_quinella"]["cancelled_horses"]
  self.assertEqual(assess(DAY,d,[1,2])["counts"]["paired_market_same_slot"]["verified"],11)
  d=data();d["postrace_history_index_complete"]=False
  self.assertEqual(assess(DAY,d,[1,2])["counts"]["official_payout"]["verified"],0)
 def test_workout_two_previous_utc_date_slots_and_failed_run(self):
  v=slots(DAY,"workout-source.yml",[],NOW)
  old={**run(),"path":PREFIX+"workout-source.yml","created_at":"2026-11-27T11:32:00Z","name":"kyoto-native:30 11 27 11 *"}
  self.assertEqual(len(index("20261127","workout-source.yml",{"total_count":1,"workflow_runs":[old]})),1)
  with self.assertRaises(ValueError):index("20261127",FILE,{"total_count":0,"workflow_runs":[]})
  self.assertEqual([x["due_utc"] for x in v],["2026-11-28T11:30:00+00:00","2026-11-28T22:30:00+00:00"])
  r=run();r["conclusion"]="failure"
  v=slots(DAY,FILE,index(DAY,FILE,{"total_count":1,"workflow_runs":[r]}),NOW)
  self.assertEqual(v[0]["state"],"NATIVE_RUN_UNSUCCESSFUL")
 def test_incomplete_race_inventory_isolated(self):
  d=data();del d["races"]["12"]
  got=assess(DAY,d,[1,2])
  self.assertEqual(got["counts"]["racecard"]["verified"],11)
  self.assertEqual(got["counts"]["profile"]["unknown_denominator_races"],1)
  self.assertEqual(len(got["inventory_errors"]),1)
  self.assertFalse(got["all_reviewed_cells_present"])
  d["day"]="20261128"
  with self.assertRaises(ValueError):assess(DAY,d,[1,2])
 def test_invalid_individual_market_never_erases_other_families(self):
  d=data();base=assess(DAY,d,[1,2])
  d["races"]["1"]["markets"]["bracket_quinella"]=None
  result=assess(DAY,d,[1,2])
  self.assertEqual(result["counts"]["bracket_quinella"]["verified"],11)
  self.assertEqual(result["counts"]["paired_market_same_slot"]["verified"],11)
  self.assertEqual(result["counts"]["quinella"],base["counts"]["quinella"])
  for f in FAMILIES:
   if f not in ("bracket_quinella","paired_market_same_slot"):self.assertEqual(result["counts"][f],base["counts"][f],f)
 def test_wrong_type_in_one_horse_or_track_keeps_other_families(self):
  d=data();d["races"]["1"]["horses"]["1"]["profile"]=None
  d["races"]["1"]["track"]["dirt_going"]=None
  d["races"]["1"]["postrace"]["payout"]=None
  result=assess(DAY,d,[1,2])
  self.assertEqual(result["counts"]["profile"]["verified"],23)
  self.assertEqual(result["counts"]["prior_form"]["verified"],24)
  self.assertEqual(result["counts"]["turf_going"]["verified"],12)
  self.assertEqual(result["counts"]["dirt_going"]["verified"],11)
  self.assertEqual(result["counts"]["official_result"]["verified"],12)
  self.assertEqual(result["counts"]["official_payout"]["verified"],11)
 def test_producer_job_artifact_classification_counterexamples(self):
  from diagnostics.kyoto_job_artifact_state import JOB,classify_artifact,SKIPPED
  for (filename,lane),name in JOB.items():
   j={"id":7,"run_id":1,"name":name,"status":"completed","conclusion":"skipped","steps":None}
   def state(rows,matches=None,total=None):
    return classify_artifact(filename,lane,1,matches or [],{"jobs":rows,"total_count":len(rows) if total is None else total})
   self.assertEqual(state([j])["state"],SKIPPED)
   self.assertFalse(state([j])["skip_reason_verified"])
   for mutated in ({**j,"run_id":2},{**j,"name":"other"},{**j,"status":"in_progress"}):
    self.assertEqual(state([mutated])["state"],"MISSING_JOB_STATE_UNVERIFIED")
   self.assertEqual(state([j],total=2)["state"],"MISSING_JOB_STATE_UNVERIFIED")
   self.assertEqual(state([j,{**j,"id":8}])["state"],"MISSING_JOB_STATE_UNVERIFIED")
   self.assertEqual(state([j],[{"id":9,"expired":True}])["state"],"MISSING_EXPIRED_OR_AMBIGUOUS")
   self.assertEqual(state([j],[{"id":9,"expired":False},{"id":10,"expired":False}])["state"],"MISSING_EXPIRED_OR_AMBIGUOUS")
   self.assertEqual(state([j],[{"id":9,"expired":False}])["state"],"PRESENT")
   self.assertEqual(state([{**j,"conclusion":"success"}])["state"],"MISSING_AFTER_JOB_SUCCESS")
   self.assertEqual(state([{**j,"conclusion":"failure"}])["state"],"MISSING_AFTER_JOB_UNSUCCESSFUL")
 def test_collect_metadata_uses_job_index_for_missing_artifact(self):
  from unittest.mock import patch
  from diagnostics.kyoto_weekend_closure_review import collect_metadata
  file="cushion-source.yml";rid=46108030052;jid=140865067475
  row={**run(rid,"workflow_run","workflow_run"),"path":PREFIX+file}
  job={"id":jid,"run_id":rid,"name":"cushion-source-only","status":"completed","conclusion":"skipped"}
  def api(path,trace):
   if "/runs?created=" in path:
    rows=[row] if file in path else []
    return {"total_count":len(rows),"workflow_runs":rows}
   if "/artifacts?" in path:return {"total_count":0,"artifacts":[]}
   if "/jobs?" in path:return {"total_count":1,"jobs":[job]}
   raise AssertionError(path)
  with patch("diagnostics.kyoto_weekend_closure_review.gh",side_effect=api):
   metadata,errors=collect_metadata(DAY,NOW)
   self.assertFalse(errors)
   self.assertEqual(metadata[file]["runs"][0]["artifacts"]["cushion"],{"state":"JOB_SKIPPED_NO_ARTIFACT","ids":[],"job_id":jid,"job_conclusion":"skipped","skip_reason_verified":False})
   self.assertTrue(any(x["scope"]=="job_index" and x["run_id"]==rid for x in metadata[file]["metadata_recovery"]))
  def failed_api(path,trace):
   if "/jobs?" in path:raise TimeoutError()
   return api(path,trace)
  with patch("diagnostics.kyoto_weekend_closure_review.gh",side_effect=failed_api):
   metadata,errors=collect_metadata(DAY,NOW)
   self.assertFalse(errors)
   result=metadata[file]["runs"][0]
   self.assertEqual(result["job_index_error"],"TimeoutError")
   self.assertEqual(result["artifacts"]["cushion"]["state"],"MISSING_JOB_STATE_UNVERIFIED")
 def test_closure_reuses_exact_archive_recovery_under_shared_deadline(self):
  import hashlib,io,subprocess,tempfile,zipfile
  from diagnostics.kyoto_day_supplemental_replay import download_closure_archive
  for lane in ("workout","cushion","postrace"):
   required=("receipt.json",) if lane=="workout" else ("manifest.json","originals.tar.gz.aesgcm")
   b=io.BytesIO()
   with zipfile.ZipFile(b,"w") as z:
    for n in required:z.writestr(n,b"fixture")
   raw=b.getvalue();aid=77
   identity={"id":aid,"name":f"kyoto-{lane}-42-{DAY}","expired":False,"size_in_bytes":len(raw),"digest":"sha256:"+hashlib.sha256(raw).hexdigest()}
   row={"id":42,"artifacts":{lane:{"state":"PRESENT","ids":[aid],"archive_identity":identity}}}
   for broken in (True,False):
    with self.subTest(lane=lane,broken=broken),tempfile.TemporaryDirectory() as d:
     calls=[];elapsed=[0]
     def download(rid,name,target,repo,timeout):
      self.assertEqual((rid,name,repo),(42,identity["name"],REPO));self.assertLessEqual(timeout,20);calls.append("primary")
      elapsed[0]+=4
      if broken:raise subprocess.CalledProcessError(1,"gh")
      for n in required:(target/n).write_bytes(b"fixture")
     def read(a,fp,timeout):
      self.assertEqual(a,aid);self.assertLessEqual(timeout,7);calls.append("alternate");fp.write(raw)
     path,proof=download_closure_archive(row,DAY,lane,d,deadline=11,primary_cap=20,download=download,read_zip=read,clock=lambda:elapsed[0])
     self.assertEqual(calls,["primary","alternate"] if broken else ["primary"])
     self.assertEqual(proof["state"],"EXACT_ID_ZIP_RECOVERED" if broken else "PRIMARY_DOWNLOAD")
     self.assertEqual(proof["source_http_requests"],0)
     self.assertTrue(all((path/n).read_bytes()==b"fixture" for n in required))
   with tempfile.TemporaryDirectory() as d,self.assertRaisesRegex(ValueError,"closure_archive_metadata_binding"):
    bad=copy.deepcopy(row);bad["artifacts"][lane]["archive_identity"]["id"]=78
    download_closure_archive(bad,DAY,lane,d,deadline=11,primary_cap=20,download=lambda *a:self.fail("identity mismatch"),clock=lambda:0)
  with tempfile.TemporaryDirectory() as d,self.assertRaises(TimeoutError):
   download_closure_archive(row,DAY,"postrace",d,deadline=0,primary_cap=20,download=lambda *a:self.fail("deadline exceeded"),clock=lambda:0)
 def test_workout_wrong_source_run_roster_and_poststart_are_not_credited(self):
  d=data();w=workouts(d)
  self.assertEqual(coverage_gaps(DAY,d,[1,2],w,[3])["counts"]["workout"]["verified"],24)
  self.assertEqual(coverage_gaps(DAY,d,[1,2],w,[4])["counts"]["workout"]["verified"],0)
  self.assertEqual(coverage_gaps(DAY,d,[1,2])["counts"]["workout"]["verified"],0)
  for mutate in ("roster","future","secondary","source"):
   x=copy.deepcopy(w);r=x["races"]["1"];p=r["horses"]["1"]
   if mutate=="roster":r["named_roster_digest"]="f"*64
   elif mutate=="future":p["source_proofs"][0]["utc"]="2026-11-29T05:00:00+00:00"
   elif mutate=="secondary":p["mode"]="SECONDARY_CORROBORATED"
   else:p["source_proofs"][0]["provider"]="unknown.example"
   self.assertLess(coverage_gaps(DAY,d,[1,2],x,[3])["counts"]["workout"]["verified"],24)
 def test_cancelled_weight_only_with_exact_card_proof(self):
  d=data();r=d["races"]["1"]
  for f in ("body_weight_kg","body_weight_change_kg"):r["horses"]["1"][f]={}
  card=r["racecard"]
  e={"state":"CANCELLATION_STATUS_FROM_REPLAYED_CARD","day":DAY,"run_id":card["run_id"],"sha256":card["sha256"],"utc":card["utc"],"roster_digest":r["roster_digest"],"named_roster_digest":r["named_roster_digest"],"start_utc":r["start_utc"],"registered_horse_count":2,"cancelled_horses":[1]}
  cr={"schema":"kyoto_independent_cancellation_review.v1","day":DAY,"races":{"1":e}}
  v=coverage_gaps(DAY,d,[1,2],workouts(d),[3],cr)
  for f in ("body_weight_kg","body_weight_change_kg"):
   self.assertEqual(v["counts"][f],{"expected":23,"verified":23,"unknown_denominator_races":0})
   self.assertEqual(v["weight_not_applicable_counts"][f],1)
  self.assertEqual(v["counts"]["profile"]["expected"],24)
  self.assertEqual(v["counts"]["workout"]["verified"],24)
  self.assertEqual(v["races"][0]["registered_horses"],2)
  self.assertTrue(v["all_reviewed_cells_present"])
  for k,val in (("sha256","f"*64),("run_id","2"),("utc","2026-11-29T05:01:00Z"),("named_roster_digest","f"*64),("roster_digest","f"*64),("day","20261128"),("registered_horse_count",3),("cancelled_horses",[1,1]),("cancelled_horses",[3]),("cancelled_horses",[1,2])):
   bad=copy.deepcopy(cr);bad["races"]["1"][k]=val
   q=coverage_gaps(DAY,d,[1,2],workouts(d),[3],bad)
   self.assertEqual(q["counts"]["body_weight_kg"]["expected"],24,k)
   self.assertEqual(q["counts"]["body_weight_kg"]["verified"],23,k)
   self.assertFalse(q["all_reviewed_cells_present"],k)
  self.assertEqual(assess(DAY,d,[1,2])["counts"]["body_weight_kg"]["expected"],24)
 def test_supplemental_sp_reuses_only_present_originals_without_pc_credit(self):
  from diagnostics.kyoto_day_supplemental_replay import review_sp
  m={"index_complete":True,"runs":[{"id":i,"event":"workflow_dispatch","status":"completed","artifacts":{"sp":{"state":s}}} for i,s in ((1,"PRESENT"),(2,"JOB_SKIPPED_NO_ARTIFACT"),(3,"MISSING_AFTER_JOB_SUCCESS"),(4,"PRESENT"))]}
  def invoke(task,end):
   self.assertEqual(task[:3],("lane",DAY,REPO))
   self.assertEqual(task[-1],"SP")
   if task[3]==4:return {"error_class":"TIMEOUT"}
   self.assertEqual(task[3],1)
   return {"source_original_sha_utc_checked":True}
  def aggregate(day,entries):
   self.assertEqual(day,DAY)
   self.assertEqual([e["run"]["id"] for e in entries],[1,2,3,4])
   self.assertEqual(entries[1]["source_assessment"]["SP"],{})
   self.assertEqual(entries[2]["source_assessment"]["SP"],{})
   self.assertEqual(entries[3]["source_assessment"]["SP"],{"error_class":"TIMEOUT"})
   return {"schema":"kyoto_impl32_sp_handoff.v1","day":day,"race_denominator":12,"pc_denominator_modified":False,"prestart_certified":False,"market_verified":False,"live_acquisition_certified":False}
  v=review_sp(DAY,m,invoke=invoke,aggregate=aggregate)
  self.assertEqual(v["source_http_requests"],0)
  self.assertEqual(v["replay_errors"],[{"run_id":4,"error_class":"TIMEOUT"}])
  self.assertFalse(v["pc_denominator_modified"])
  self.assertEqual(v["source_inventory"][1]["artifact_state"],"JOB_SKIPPED_NO_ARTIFACT")
  with self.assertRaises(ValueError):review_sp(DAY,{**m,"runs":m["runs"]+[m["runs"][0]]},invoke=invoke,aggregate=aggregate)
  def bad(day,entries):return {**aggregate(day,entries),"market_verified":True}
  with self.assertRaises(ValueError):review_sp(DAY,m,invoke=invoke,aggregate=bad)
 def test_sp_market_replay_uses_exact_context_and_rejects_unbound_receipts(self):
  from diagnostics.kyoto_day_supplemental_replay import review_sp
  m={"index_complete":True,"runs":[{"id":i,"event":"workflow_dispatch","status":"completed","artifacts":{"sp":{"state":"PRESENT"}}} for i in (1,2,3)]}
  calls=[];context={"1":{"start_utc":"2026-11-29T05:00:00Z"}}
  def invoke(task,end):
   calls.append(task)
   return {"ciphertext_authenticated":task[3]!=3,"source_original_sha_utc_checked":True,"sp_market_slot":{"day":DAY,"run_id":str(99 if task[3]==2 else task[3]),"races":{"1":{}}}}
  def aggregate(day,entries):
   return {"schema":"kyoto_impl32_sp_handoff.v1","day":day,"race_denominator":12,"pc_denominator_modified":False,"prestart_certified":False,"market_verified":False,"live_acquisition_certified":False}
  v=review_sp(DAY,m,invoke=invoke,aggregate=aggregate,sp_context=context)
  self.assertEqual(sorted(t[3] for t in calls),[1,2,3]);self.assertTrue(all(t[5]==context for t in calls))
  self.assertEqual([s["run_id"] for s in v["verified_market_slots"]],["1"])
  self.assertFalse(v["market_verified"])
 def test_supplemental_cushion_delegates_authenticated_observations_only(self):
  from diagnostics.kyoto_day_supplemental_replay import replay_cushions
  d=data();before=copy.deepcopy(d)
  def read(rid,path):
   if rid==2:raise ValueError("bad_cipher")
   if rid==3:return {"day":"20261128"}
   return {"day":DAY,"captured_at_utc":"2026-11-29T00:00:00Z","source_sha256":"a"*64}
  def combine(day,c,obs):
   self.assertEqual(c,before)
   self.assertEqual([x[0] for x in obs],[1])
   return {"schema":"kyoto_impl36_cushion_day.v1","day":day,"race_denominator":12,"races":{str(n):{} for n in range(1,13)},"prediction_ready":False,"full_data_acquisition_certified":False}
  v=replay_cushions(DAY,d,[(1,"a"),(2,"b"),(3,"c")],read,combine)
  self.assertEqual(d,before)
  self.assertEqual([x["run_id"] for x in v["authenticated_observations"]],["1"])
  self.assertEqual([x["run_id"] for x in v["replay_errors"]],[2,3])
  self.assertEqual(v["source_http_requests"],0)
  with self.assertRaises(ValueError):replay_cushions(DAY,d,[(1,"a"),(1,"b")],read,combine)
  def bad(day,c,obs):return {**combine(day,c,obs),"prediction_ready":True}
  with self.assertRaises(ValueError):replay_cushions(DAY,d,[(1,"a")],read,bad)
class PostraceIsolationTests(unittest.TestCase):
 def candidates(self):
  return {"index_complete":True,"runs":[{"id":i,"head_sha":"a"*40,"event":"workflow_dispatch","status":"completed","artifacts":{"postrace":{"state":"PRESENT","ids":[100+i]}}} for i in (1,2)]}
 def history(self,complete=True):
  return {"schema":"kyoto_impl30_postrace_replay.v1","day":DAY,"prior_artifact_index_complete":complete,"run_evidence":[{"run_id":1,"recomputed_races":12},{"run_id":2,"error_class":"TimeoutError"}],"races":{}}
 def invoke(self,history=None,*,fail_decrypt=False,fail_replay=False,fail_include=False):
  from diagnostics.kyoto_weekend_closure_review import replay_postrace_isolated
  before=data();orig=copy.deepcopy(before);calls=[]
  def download(rid,name,path,repo,timeout):
   self.assertEqual(repo,REPO);self.assertLessEqual(timeout,25)
   calls.append(("download",rid))
   if rid==2:raise TimeoutError()
  def decrypt(src,raw,**kw):
   calls.append(("decrypt",int(kw["run_id"])))
   if fail_decrypt:raise ValueError()
   raw.mkdir()
  def replay(raw,**kw):
   calls.append(("replay",int(kw["current_run"])))
   if fail_replay:raise ValueError()
   return self.history() if history is None else history
  def include(c,h,**kw):
   calls.append(("include",h["prior_artifact_index_complete"]))
   if fail_include:
    c["races"]["1"].clear();raise ValueError()
   c["postrace_history_index_complete"]=h["prior_artifact_index_complete"]
   return c
  result,state=replay_postrace_isolated(DAY,self.candidates(),before,{},{},"key",download=download,decrypt=decrypt,replay=replay,include=include,clock=lambda:0)
  self.assertEqual(before,orig)
  self.assertEqual(result["races"]["1"]["racecard"],orig["races"]["1"]["racecard"])
  self.assertEqual(result["races"]["1"]["markets"],orig["races"]["1"]["markets"])
  self.assertEqual(coverage_gaps(DAY,result,[1,2])["counts"]["racecard"]["verified"],12)
  self.assertEqual(coverage_gaps(DAY,result,[1,2])["counts"]["official_result"]["verified"],0)
  return result,state,calls
 def test_latest_archive_loss_falls_back_without_false_complete_history(self):
  v,s,c=self.invoke()
  self.assertEqual(s["state"],"HISTORY_REPLAYED_INCOMPLETE")
  self.assertEqual(c,[("download",2),("download",1),("decrypt",1),("replay",1),("include",False)])
  self.assertFalse(v["postrace_history_index_complete"])
  self.assertEqual(s["attempts"][0]["error_class"],"TimeoutError")
 def test_transient_latest_archive_loss_can_be_proved_recovered(self):
  h=self.history();h["run_evidence"][1]={"run_id":2,"recomputed_races":12}
  v,s,c=self.invoke(h)
  self.assertEqual(s["state"],"HISTORY_REPLAYED");self.assertEqual(s["recovered_prior_failed_runs"],[2]);self.assertTrue(v["postrace_history_index_complete"])
  self.assertEqual(c.count(("replay",1)),1)
 def test_all_original_failures_do_not_erase_daytime(self):
  v,s,c=self.invoke(fail_decrypt=True)
  self.assertEqual(s["state"],"ALL_POSTRACE_ORIGINAL_REOPENS_FAILED_DAYTIME_RETAINED")
  self.assertEqual(c,[("download",2),("download",1),("decrypt",1)])
  self.assertFalse(v["postrace_history_index_complete"])
 def test_replay_or_include_error_cannot_erase_verified_cells(self):
  for args in ({"fail_replay":True},{"fail_include":True}):
   v,s,c=self.invoke(**args)
   self.assertEqual(s["state"],"POSTRACE_REPLAY_FAILED_DAYTIME_RETAINED")
   self.assertFalse(v["postrace_history_index_complete"])
 def test_newest_authenticated_replay_failure_falls_back_to_older_original(self):
  from diagnostics.kyoto_weekend_closure_review import replay_postrace_isolated
  calls=[]
  def download(rid,name,path,repo,timeout):calls.append(("download",rid))
  def decrypt(src,raw,**kw):raw.mkdir()
  def replay(raw,**kw):
   rid=int(kw["current_run"]);calls.append(("replay",rid))
   if rid==2:raise ValueError("injected")
   return self.history()
  def include(c,h,**kw):
   c["postrace_history_index_complete"]=h["prior_artifact_index_complete"]
   return c
  v,s=replay_postrace_isolated(DAY,self.candidates(),data(),{},{}, "key",
   download=download,decrypt=decrypt,replay=replay,include=include,clock=lambda:0)
  self.assertEqual(calls,[("download",2),("replay",2),("download",1),("replay",1)])
  self.assertEqual(s["attempts"][0]["state"],"AUTHENTICATED_REPLAY_FAILED")
  self.assertEqual(s["state"],"HISTORY_REPLAYED_INCOMPLETE")
  self.assertFalse(v["postrace_history_index_complete"])
  self.assertEqual(coverage_gaps(DAY,v,[1,2])["counts"]["racecard"]["verified"],12)
 def test_daytime_checkpoint_has_independent_counts_and_digest(self):
  import tempfile,json,hashlib,os
  from pathlib import Path
  from unittest.mock import patch
  from diagnostics.kyoto_weekend_closure_review import write_daytime_checkpoint
  d=data();d["postrace_history_index_complete"]=False
  with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,{"GITHUB_RUN_ID":"42"}):
   out=Path(tmp);v=write_daytime_checkpoint(DAY,out,d,[1,2],[],[])
   raw=(out/"daytime_coverage_checkpoint.json").read_bytes().rstrip(b"\n")
   p=json.loads(raw)
   self.assertEqual(p["review_run_id"],"42")
   self.assertEqual(p["coverage"],v)
   self.assertEqual(p["coverage"]["counts"]["racecard"]["verified"],12)
   self.assertEqual(p["coverage"]["counts"]["official_result"]["verified"],0)
   self.assertEqual(hashlib.sha256(raw).hexdigest(),(out/"daytime_coverage_checkpoint.sha256").read_text().strip())
   self.assertFalse(p["full_acquisition_certified"])

class SPNamedBridgeTests(unittest.TestCase):
 def fixture(self):
  from diagnostics.kyoto_weekend_closure_review import named_roster_digest
  names=((1,1,"馬A"),(2,2,"馬B"))
  card={"sha256":"a"*64,"utc":"2026-11-29T01:00:00+00:00","channel":"SP","source_kind":"INDEPENDENT_SP_PRESTART_ROSTER","value_digest":"c"*64}
  p={"roster_digest":"d"*64,"named_roster_digest":named_roster_digest(names),"start_utc":"2026-11-29T02:45:00+00:00","racecard":card,"horses":{"1":{},"2":{}},"numbers":[1,2],"track":{}}
  d=data();d["races"]["1"]={**p,"state":"ROSTER_VERIFIED","roster_source_channel":"SP","racecard":{"state":"SOURCE_VERIFIED","run_id":"8",**card}}
  return d,[{"day":DAY,"run_id":"8","races":{"1":p}}],names,p
 def test_selected_sp_card_names_link_both_readers(self):
  from diagnostics.kyoto_weekend_closure_review import bridge_sp_named_rosters
  d,slots,names,p=self.fixture();orig=copy.deepcopy(d);calls=[]
  def read(day,rid,key,targets,timeout):
   calls.append((day,rid,targets,timeout))
   return {1:{"named":names,"proof":p}}
  r,st,v=bridge_sp_named_rosters(DAY,d,slots,{1:None},{}, "key",read=read,clock=lambda:0)
  self.assertEqual(r[1],names);self.assertEqual(st[1],p["start_utc"])
  self.assertEqual(calls,[(DAY,8,[1],15)])
  self.assertEqual(v["verified_races"],[1]);self.assertNotIn("馬A",str(v));self.assertEqual(d,orig)
  self.assertFalse(v["raw_names_published"])
 def test_conflicts_existing_and_wrong_slot_never_overwritten(self):
  from diagnostics.kyoto_weekend_closure_review import bridge_sp_named_rosters
  for conflict,existing,wrong in (([1],{},False),([],{1:((1,1,"other"),)},False),([],{},True)):
   d,slots,names,p=self.fixture()
   if wrong:slots[0]["run_id"]="9"
   def denied(*a):raise AssertionError("no archive reopen")
   r,st,v=bridge_sp_named_rosters(DAY,d,slots,existing,{},"key",conflict,read=denied)
   self.assertEqual(r,existing);self.assertEqual(v["verified_races"],[])
 def test_name_digest_and_source_mutations_rejected(self):
  from diagnostics.kyoto_weekend_closure_review import bridge_sp_named_rosters
  for change in ("names","card","start","numbers"):
   d,slots,names,p=self.fixture();q=copy.deepcopy(p)
   if change=="names":names=((1,1,"other"),names[1])
   if change=="card":q["racecard"]["sha256"]="b"*64
   if change=="start":q["start_utc"]="2026-11-29T03:00:00+00:00"
   if change=="numbers":q["numbers"]=[1,3]
   r,st,v=bridge_sp_named_rosters(DAY,d,slots,{},{},"key",read=lambda *a:{1:{"named":names,"proof":q}})
   self.assertFalse(r);self.assertFalse(st);self.assertFalse(v["verified_races"])
 def test_archive_failure_preserves_daytime_and_no_saturday_extra_read(self):
  from diagnostics.kyoto_weekend_closure_review import bridge_sp_named_rosters
  d,slots,names,p=self.fixture();before=copy.deepcopy(d);calls=[]
  def bad(*a):calls.append(a);raise TimeoutError()
  r,st,v=bridge_sp_named_rosters(DAY,d,slots,{},{},"key",read=bad)
  self.assertFalse(r);self.assertEqual(v["archive_attempts"][0]["error_class"],"TimeoutError");self.assertEqual(d,before)
  bridge_sp_named_rosters("20261128",d,slots,{},{},"key",read=bad)
  self.assertEqual(len(calls),1)

if __name__=="__main__":unittest.main()


class DayItemRepairTests(unittest.TestCase):
 def report(self,coverage):
  return {"schema":"kyoto_weekend_closure_review.v1","day":DAY,"observed_utc":"2026-11-29T03:40:00+00:00",
          "coverage":coverage,"workflows":{"two-source-production-observer.yml":{"index_complete":True,"runs":[{"id":1,"head_sha":"e"*40,"status":"completed","artifacts":{"pc":{"state":"PRESENT","ids":[9]},"sp":{"state":"PRESENT","ids":[10]}}}]},
               "postrace-evidence.yml":{"index_complete":True,"runs":[],"native_slots":[{"state":"NOT_DUE"}],"external_dispatch_slots":[{"state":"NOT_DUE"}]}}}
 def test_missing_market_not_other_market_and_exact_source_routes(self):
  from diagnostics.kyoto_day_item_repair_worklist import build,compare_slot
  d=data();d["races"]["1"]["markets"].pop("bracket_quinella")
  result=build(self.report(assess(DAY,d,[1])))
  rows=result["repair_rows"]
  self.assertTrue(any(r["race"]==1 and r["family"]=="bracket_quinella" for r in rows))
  self.assertFalse(any(r["race"]==1 and r["family"]=="quinella" for r in rows))
  self.assertEqual(result["route_evidence"]["bracket_quinella"][0]["runs"][0]["artifact_ids"],[9])
  self.assertEqual(result["route_evidence"]["bracket_quinella"][1]["runs"][0]["artifact_ids"],[10])
  self.assertEqual(result["route_evidence"]["bracket_quinella"][2]["workflow"],"auxiliary-refresh.yml")
  self.assertEqual(result,build(self.report(assess(DAY,d,[1]))))
  slot={"day":DAY,"schema":"kyoto_incident_item_replay.v1","run_id":7,"cells":[{"race":1,"family":f,"state":"NOT_INDEPENDENTLY_ESTABLISHED_IN_THIS_ARCHIVE"} for f in MARKETS]}
  comparison=compare_slot(result,slot)
  self.assertEqual(comparison["compensated"],1)
  self.assertEqual(comparison["remaining"],1)
  self.assertFalse(comparison["full_acquisition_certified"])
 def test_cancellation_and_market_exemptions_share_slot_semantics(self):
  from diagnostics.kyoto_day_item_repair_worklist import build,compare_slot
  d=data();r=d["races"]["1"];card=r["racecard"]
  for f in ("body_weight_kg","body_weight_change_kg"):r["horses"]["1"][f]={}
  e={"state":"CANCELLATION_STATUS_FROM_REPLAYED_CARD","day":DAY,"run_id":card["run_id"],"sha256":card["sha256"],"utc":card["utc"],"roster_digest":r["roster_digest"],"named_roster_digest":r["named_roster_digest"],"start_utc":r["start_utc"],"registered_horse_count":2,"cancelled_horses":[1]}
  cr={"schema":"kyoto_independent_cancellation_review.v1","day":DAY,"races":{"1":e}}
  r["markets"].pop("bracket_quinella")
  c=coverage_gaps(DAY,d,[1,2],workouts(d),[3],cr)
  # Existing official non-sale adapter supplies authenticated PDF observations.
  row=c["races"][0];fields=("bracket_quinella","paired_market_same_slot")
  for f in fields:
   self.assertTrue(any(m["family"]==f for m in row["missing"]))
   c["counts"][f]["expected"]-=1
  row["missing"]=[m for m in row["missing"] if m["family"] not in fields]
  from diagnostics.kyoto_market_applicability import NEG
  row["market_not_applicable"]=[{"family":f,"reason":"OFFICIAL_NONSALE_EXPLICIT_BOTH_SECTIONS","evidence":[{"state":NEG,"run_id":19,"artifact_id":20,"archive_sha256":"b"*64,"pdf_sha256":"c"*64}]} for f in fields]
  report=self.report(c);before=copy.deepcopy(report)
  result=build(report)
  self.assertEqual(report,before)
  self.assertEqual(len(result["applicability_rows"]),4)
  self.assertTrue(all(x["numeric_credit"] is False and x["value"] is None for x in result["applicability_rows"]))
  def cell(f,h=None):
   return {"race":1,"family":f,**({"horse":h} if h else {}),"state":"NOT_INDEPENDENTLY_ESTABLISHED_IN_THIS_ARCHIVE"}
  slot={"day":DAY,"schema":"kyoto_incident_item_replay.v1","run_id":7,"cells":[cell("body_weight_kg","1"),cell("body_weight_change_kg","1"),cell("bracket_quinella"),cell("paired_market_same_slot"),cell("quinella"),cell("profile","1")]}
  comparison=compare_slot(result,slot)
  self.assertEqual((comparison["not_applicable"],comparison["compensated"],comparison["remaining"]),(4,2,0))
  self.assertEqual(result,build(report))
  bad=copy.deepcopy(report);bad["coverage"]["races"][0]["weight_not_applicable"][0]["evidence"]["sha256"]="f"*64
  bad_result=build(bad)
  self.assertEqual(len(bad_result["rejected_applicability_rows"]),1)
  self.assertEqual(bad_result["rejected_applicability_rows"][0]["error"],"cancellation_applicability_card_binding")
  self.assertEqual(len(bad_result["applicability_rows"]),3)
  self.assertEqual(bad_result["verified_bound_cells"],result["verified_bound_cells"])
  self.assertTrue(any(x["race"]==1 and x["family"]=="body_weight_kg" and x["state"]=="APPLICABILITY_EVIDENCE_UNESTABLISHED" for x in bad_result["repair_rows"]))
  self.assertEqual(compare_slot(bad_result,slot)["remaining"],1)
  wrong=copy.deepcopy(report);wrong["coverage"]["races"][0]["market_not_applicable"][0]["evidence"][0]["state"]="SOURCE_UNAVAILABLE"
  wrong_result=build(wrong)
  self.assertEqual(len(wrong_result["rejected_applicability_rows"]),1)
  self.assertEqual(wrong_result["verified_bound_cells"],result["verified_bound_cells"])
  self.assertEqual(compare_slot(wrong_result,slot)["remaining"],1)
 def test_unknown_denominator_and_not_due_postrace_not_failure(self):
  from diagnostics.kyoto_day_item_repair_worklist import build
  d=data();d["races"]["1"]={"state":"ROSTER_OR_START_UNPROVED"}
  d["postrace_history_index_complete"]=False
  result=build(self.report(assess(DAY,d,[1])))
  self.assertEqual(len([r for r in result["unknown_denominator_rows"] if r["race"]==1]),len(HORSE))
  self.assertFalse(any(r["race"]==1 and r["family"] in HORSE for r in result["repair_rows"]))
  self.assertEqual(len(result["not_due_rows"]),24)
  self.assertFalse(any(r["family"] in ("official_result","official_payout") for r in result["repair_rows"]))
  self.assertFalse(result["full_acquisition_certified"])
 def test_missing_cushion_not_certified_and_replay_unavailable(self):
  from diagnostics.kyoto_day_item_repair_worklist import build
  r=self.report(assess(DAY,data(),[1]))
  r["independent_cushion_day_replay"]={"schema":"kyoto_impl36_cushion_day.v1","day":DAY,"full_data_acquisition_certified":False,
   "races":{str(n):{"state":"SOURCE_VERIFIED_PRESTART","run_id":"8"} if n==1 else {"state":"NO_PRESTART_ORIGINAL"} for n in range(1,13)}}
  result=build(r)
  self.assertEqual(len([x for x in result["repair_rows"] if x["family"]=="cushion"]),11)
  r["independent_cushion_day_replay"]["races"].pop("12")
  partial=build(r)
  self.assertTrue(any(x["race"]==1 and x["family"]=="cushion" for x in partial["verified_bound_cells"]))
  self.assertTrue(any(x["race"]==12 and x["family"]=="cushion" and x["state"]=="REPLAY_UNAVAILABLE" for x in partial["repair_rows"]))
  self.assertTrue(any(x["race"]==1 and x["family"]=="cushion" for x in result["verified_bound_cells"]))
  r.pop("independent_cushion_day_replay")
  result=build(r)
  self.assertEqual(len([x for x in result["repair_rows"] if x["family"]=="cushion" and x["state"]=="REPLAY_UNAVAILABLE"]),12)
 def test_missing_and_verified_overlap_isolated_to_exact_cell(self):
  from diagnostics.kyoto_day_item_repair_worklist import build
  r=self.report(assess(DAY,data(),[1]));base=build(r)
  r["coverage"]["races"][0]["missing"].append({"family":"racecard"})
  got=build(r)
  self.assertEqual(len(got["cell_conflicts"]),1)
  self.assertEqual(got["verified_bound_cells"],[x for x in base["verified_bound_cells"] if not (x["race"]==1 and x["family"]=="racecard")])
  self.assertTrue(any(x["race"]==1 and x["family"]=="racecard" and x["state"]=="CONFLICTING_CELL_CLAIMS" for x in got["repair_rows"]))
  self.assertEqual(got["coverage_counts"],base["coverage_counts"])
 def test_every_bound_family_conflict_is_local(self):
  from diagnostics.kyoto_day_item_repair_worklist import build
  report=self.report(assess(DAY,data(),[1]));baseline=build(report)
  for b in report["coverage"]["races"][0]["bound_evidence"]:
   r=copy.deepcopy(report);row=r["coverage"]["races"][0];f=b["family"];h=b.get("horse")
   row["missing"].append({"family":f,**({"horse":h} if h else {})})
   result=build(r)
   self.assertEqual(len(result["cell_conflicts"]),1,(f,h))
   self.assertEqual(result["verified_bound_cells"],[x for x in baseline["verified_bound_cells"] if not (x["race"]==1 and x["family"]==f and x.get("horse")==h)],(f,h))
   self.assertEqual(result["coverage_counts"],baseline["coverage_counts"])
 def test_malformed_and_duplicate_claims_do_not_abort_other_races(self):
  from diagnostics.kyoto_day_item_repair_worklist import build
  r=self.report(assess(DAY,data(),[1]));baseline=build(r)
  row=r["coverage"]["races"][0]
  row["bound_evidence"].append(copy.deepcopy(row["bound_evidence"][0]))
  row["missing"].append({"family":"INVALID"})
  row["bound_evidence"].append(None)
  got=build(r)
  self.assertEqual(got["verified_bound_cells"],baseline["verified_bound_cells"])
  self.assertEqual(len(got["invalid_cell_claims"]),2)
  self.assertEqual(got["cell_conflicts"],[])
  row2=copy.deepcopy(row);row2["state"]="CONFLICT"
  r["coverage"]["races"].append(row2)
  result=build(r)
  self.assertEqual(len(result["invalid_race_rows"]),1)
  self.assertEqual([x for x in result["verified_bound_cells"] if x["race"]!=1],[x for x in baseline["verified_bound_cells"] if x["race"]!=1])
  self.assertTrue(any(x["race"]==1 and x["family"]=="day_coverage_unavailable" for x in result["repair_rows"]))

class MeetingTrackUnionTests(unittest.TestCase):
 def fixture(self):
  from diagnostics.kyoto_semantic_data import digest
  d=data()
  for race in range(1,13):
   row=d["races"][str(race)]
   row["start_utc"]="2026-11-29T05:00:00+00:00"
   row["racecard"]["utc"]="2026-11-29T00:30:00+00:00"
  for race in (1,2):
   d["races"][str(race)]["track"]["dirt_going"]={"state":"MISSING"}
  d["races"]["3"]["track"]["dirt_going"]={"state":"SAME_TIMESTAMP_CONFLICT"}
  d["races"]["4"]["start_utc"]="2026-11-29T01:00:00+00:00"
  d["races"]["4"]["track"]["dirt_going"]={"state":"MISSING"}
  def slot(rid,race,when,value):
   proof={"sha256":str(race)*64 if race<10 else "c"*64,"utc":when,"value_digest":digest(value)}
   return {"day":DAY,"run_id":str(rid),"races":{str(race):{"roster_digest":"a"*64,"named_roster_digest":"b"*64,
       "start_utc":"2026-11-29T05:00:00+00:00","racecard":{**proof,"value_digest":"a"*64},"track":{"dirt_going":proof}}}}
  slots=[slot(1,5,"2026-11-29T01:00:00+00:00","良"),slot(2,6,"2026-11-29T02:00:00+00:00","重")]
  return d,assess(DAY,d,[1,2]),slots
 def test_compensate_only_missing_and_preserve_asof_provenance(self):
  from diagnostics.kyoto_meeting_track_union import apply,SCOPE
  d,checked,slots=self.fixture();before=copy.deepcopy(checked)
  got,ledger=apply(DAY,checked,d,slots,allowed=[1,2])
  self.assertEqual(checked,before)
  self.assertEqual(ledger["added_by_field"],{"weather":0,"turf_going":0,"dirt_going":2})
  self.assertEqual(got["counts"]["dirt_going"]["verified"],before["counts"]["dirt_going"]["verified"]+2)
  self.assertEqual(got["counts_before_meeting_track_union"],before["counts"])
  self.assertEqual({(x["race"],x["family"]) for x in ledger["added"]},{(1,"dirt_going"),(2,"dirt_going")})
  for x in ledger["added"]:
   self.assertEqual(x["source_race"],6);self.assertEqual(x["run_id"],"2")
   self.assertEqual(x["source_scope"],SCOPE);self.assertEqual(x["observation_age_seconds"],10800)
   self.assertFalse(x["race_time_value_verified"]);self.assertFalse(x["publication_time_independently_verified"])
  self.assertTrue(any(x["race"]==3 and x["reason"]=="TARGET_EVIDENCE_OR_CONFLICT_PROTECTED" for x in ledger["unresolved"]))
  self.assertTrue(any(x["race"]==4 and x["reason"]=="NO_AUTHENTICATED_PEER_OBSERVATION_BEFORE_START" for x in ledger["unresolved"]))
  self.assertEqual(got,apply(DAY,got,d,slots,allowed=[1,2])[0])
  self.assertEqual((got,ledger),apply(DAY,checked,d,list(reversed(slots)),allowed=[2,1]))
 def test_wrong_date_run_card_and_conflicts_are_not_credited(self):
  from diagnostics.kyoto_meeting_track_union import apply
  from diagnostics.kyoto_semantic_data import digest
  d,checked,slots=self.fixture()
  self.assertEqual(apply(DAY,checked,d,slots,allowed=[])[1]["added"],[])
  for change in ("date","digest","time","value","source_start"):
   bad=copy.deepcopy(slots[0])
   row=bad["races"]["5"]
   if change=="date":bad["day"]="20261128"
   elif change=="digest":row["track"]["dirt_going"]["sha256"]="c"*64
   elif change=="time":row["track"]["dirt_going"]["utc"]="2026-11-29T01:00:01+00:00"
   elif change=="value":row["track"]["dirt_going"]["value_digest"]="a"*64
   else:row["start_utc"]=row["racecard"]["utc"]
   self.assertEqual(apply(DAY,checked,d,[bad],allowed=[1])[1]["added"],[],change)
  conflict=copy.deepcopy(slots[1]);conflict["run_id"]="3"
  conflict["races"]["6"]["track"]["dirt_going"]["value_digest"]=digest("良")
  self.assertEqual(apply(DAY,checked,d,slots+[conflict],allowed=[1,2,3])[1]["added"],[])
  # Conflicting duplicate run must not be accepted; older evidence remains.
  conflict["run_id"]="2"
  got,ledger=apply(DAY,checked,d,slots+[conflict],allowed=[1,2])
  self.assertTrue(all(x["run_id"]=="1" for x in ledger["added"]))
  self.assertEqual(len(ledger["errors"]),1)
 def test_sp_requires_independently_verified_card_and_worklist_preserves_scope(self):
  from diagnostics.kyoto_meeting_track_union import apply,SCOPE
  from diagnostics.kyoto_day_item_repair_worklist import build
  d,checked,slots=self.fixture()
  sp=copy.deepcopy(slots[1]);row=sp["races"]["6"]
  row["racecard"].update(channel="SP",source_kind="INDEPENDENT_SP_PRESTART_ROSTER")
  row["track"]["dirt_going"].update(channel="SP",source_kind="INDEPENDENT_SP_PRESTART_CARD")
  got,ledger=apply(DAY,checked,d,[],[sp],allowed=[1],allowed_sp=[2])
  self.assertEqual(len(ledger["added"]),2)
  self.assertTrue(all(x["source_channel"]=="SP" for x in ledger["added"]))
  report={"schema":"kyoto_weekend_closure_review.v1","day":DAY,"observed_utc":"2026-11-29T07:00:00Z","coverage":got,"workflows":{}}
  work=build(report)
  rows=[x for x in work["verified_bound_cells"] if x["race"] in (1,2) and x["family"]=="dirt_going"]
  self.assertEqual(len(rows),2)
  self.assertTrue(all(x["proof"]["source_scope"]==SCOPE and x["proof"]["race_time_value_verified"] is False for x in rows))
  row["racecard"].pop("source_kind")
  self.assertEqual(apply(DAY,checked,d,[],[sp],allowed=[1],allowed_sp=[2])[1]["added"],[])

 def test_pc_matched_mobile_card_is_independent_of_redundant_roster_weight_market(self):
  from diagnostics.kyoto_meeting_track_union import apply
  d,checked,slots=self.fixture()
  pc=copy.deepcopy(slots[1]);sp=copy.deepcopy(pc)
  mobile=sp["races"]["6"];mobile.pop("racecard")
  mobile["track"]["dirt_going"].update(channel="SP",source_kind="INDEPENDENT_SP_PRESTART_CARD")
  # No weight observations, market observations, or standalone SP card.
  pc["races"]["6"]["track"]={}
  got,ledger=apply(DAY,checked,d,[pc],[sp],allowed=[2],allowed_sp=[2])
  self.assertEqual(ledger["added_by_field"]["dirt_going"],2)
  self.assertTrue(all(x["source_binding"]=="INDEPENDENT_SP_CARD_MATCHED_PC_CONTEXT" for x in ledger["added"]))
  for k in ("roster_digest","named_roster_digest","start_utc"):
   bad=copy.deepcopy(sp)
   bad["races"]["6"][k]="2026-11-29T04:30:00+00:00" if k=="start_utc" else "f"*64
   self.assertEqual(apply(DAY,checked,d,[pc],[bad],allowed=[2],allowed_sp=[2])[1]["added"],[],k)
  for k,value in (("source_kind","UNVERIFIED"),("sha256","invalid"),("utc","2026-11-29T05:00:00+00:00")):
   bad=copy.deepcopy(sp)
   bad["races"]["6"]["track"]["dirt_going"][k]=value
   self.assertEqual(apply(DAY,checked,d,[pc],[bad],allowed=[2],allowed_sp=[2])[1]["added"],[],k)
  other=copy.deepcopy(pc);other["run_id"]="3";other["races"]["6"]["named_roster_digest"]="c"*64
  self.assertEqual(apply(DAY,checked,d,[pc,other],[sp],allowed=[2,3],allowed_sp=[2])[1]["added"],[])
  self.assertEqual(apply(DAY,checked,d,[],[sp],allowed=[],allowed_sp=[2])[1]["added"],[])
