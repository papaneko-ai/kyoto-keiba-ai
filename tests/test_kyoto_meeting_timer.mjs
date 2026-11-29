import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {SLOTS,reservation,dispatchScheduled} from "../external/kyoto-meeting-timer.mjs";
test("external and native schedules have exact matching slot/phase coverage",()=>{
  const py=readFileSync(new URL("../diagnostics/kyoto_meeting_reservation.py",import.meta.url),"utf8");
  const body=py.slice(py.indexOf("SLOTS = {"),py.indexOf("VENUES = "));
  const pairs=Object.fromEntries([...body.matchAll(/"([0-9]+ [0-9]+ \* \* \*)": "([a-z-]+)"/g)].map(x=>[x[1],x[2]]));
  assert.deepEqual(SLOTS,pairs);
});
test("explicit nominal schedule survives delivery delay and year boundary",()=>{
  assert.deepEqual(reservation("30 23 * * *",Date.parse("2026-12-31T23:30:00Z")),{race_day:"20270101",phase:"condition",slot_id:"utc-2330"});
  assert.equal(reservation("30 11 * * *",Date.parse("2026-12-31T11:30:00Z")).race_day,"20270101");
  assert.equal(reservation("15 0 * * *",Date.parse("2027-01-05T00:15:00Z")).race_day,"20270105");
  assert.throws(()=>reservation("15 0 * * *",Date.parse("2027-01-05T01:15:00Z")));
});
test("one dispatch with exact date and no false acquisition proof",async()=>{
  const c={cron:"30 23 * * *",scheduledTime:Date.parse("2027-01-04T23:30:00Z")};
  const calls=[];const r=await dispatchScheduled(c,{GITHUB_TOKEN:"fixture"},async(url,opt)=>{
    calls.push({url,opt});return {status:204};
  });
  assert.equal(calls.length,1);
  assert.equal(calls[0].url,"https://api.github.com/repos/papaneko-ai/kyoto-keiba-ai/actions/workflows/kyoto-meeting-reservation.yml/dispatches");
  assert.deepEqual(JSON.parse(calls[0].opt.body),{ref:"main",inputs:{race_day:"20270105",phase:"condition",slot_id:"utc-2330"}});
  assert.equal(r.state,"DISPATCH_ACCEPTED_NOT_RUN_PROOF");assert.equal(r.acquisition_proved,false);assert.equal(r.external_schedule_proved,false);
  assert.ok(!JSON.stringify(r).includes("fixture"));
});
test("rejected transport and missing credentials do not retry or leak",async()=>{
  const c={cron:"15 0 * * *",scheduledTime:Date.parse("2027-01-05T00:15:00Z")};
  let n=0;
  for(const code of [401,403,429,500]){
    const r=await dispatchScheduled(c,{GITHUB_TOKEN:"fixture"},async()=>{n++;return {status:code}});
    assert.equal(r.state,"DISPATCH_REJECTED");assert.equal(r.http_status,code);
  }
  assert.equal(n,4);
  const r=await dispatchScheduled(c,{},async()=>{throw Error("must not dispatch")});
  assert.equal(r.dispatch_attempted,false);
  assert.equal((await dispatchScheduled(c,{GITHUB_TOKEN:"fixture"},async()=>{throw Error("private error")})).state,"DISPATCH_TRANSPORT_ERROR");
});
