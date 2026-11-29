// Portable external timer adapter. No date whitelist and no source-site HTTP.
const REPO = "papaneko-ai/kyoto-keiba-ai";
const WORKFLOW = "kyoto-meeting-reservation.yml";
export const SLOTS = Object.freeze({
  "15 0 * * *": "daytime", "15 1 * * *": "daytime",
  "10 2 * * *": "daytime", "55 2 * * *": "daytime",
  "30 3 * * *": "auxiliary", "30 4 * * *": "auxiliary",
  "30 5 * * *": "auxiliary", "30 6 * * *": "auxiliary",
  "0 10 * * *": "postrace", "0 12 * * *": "handoff",
  "0 13 * * *": "postrace",
  "30 11 * * *": "workout", "30 22 * * *": "workout",
  "30 23 * * *": "condition",
});
export function reservation(cron, scheduledTime) {
  if (!Object.hasOwn(SLOTS,cron) || !Number.isFinite(scheduledTime)) throw Error("unrecognized reservation");
  const t = new Date(scheduledTime);
  const [m,h] = cron.split(" ").map(Number);
  if (t.getUTCHours() !== h || t.getUTCMinutes() !== m) throw Error("nominal cron mismatch");
  // Derive race_day from the provider's nominal instant, not actual start.
  // JST has a constant +09:00 offset. The preceding evening workout
  // targets the following meeting day, as in the native router.
  const target = new Date(scheduledTime + (9 + (cron === "30 11 * * *" ? 24 : 0))*3600000);
  const race_day = target.toISOString().slice(0,10).replaceAll("-","");
  return {race_day, phase:SLOTS[cron], slot_id:"utc-"+String(h).padStart(2,"0")+String(m).padStart(2,"0")};
}
export async function dispatchScheduled(controller,env,request=fetch) {
  const input=reservation(controller.cron,controller.scheduledTime);
  const receipt={schema:"kyoto_generic_external_timer.v1",scheduled_utc:new Date(controller.scheduledTime).toISOString(),input,
    dispatch_attempted:false,external_schedule_proved:false,acquisition_proved:false};
  if (typeof env.GITHUB_TOKEN !== "string" || !env.GITHUB_TOKEN.trim()) {
    return {...receipt,state:"MISSING_PROVIDER_TOKEN"};
  }
  const url="https://api.github.com/repos/"+REPO+"/actions/workflows/"+WORKFLOW+"/dispatches";
  try {
    receipt.dispatch_attempted=true;
    const res=await request(url,{method:"POST",redirect:"error",
      headers:{"Authorization":"Bearer "+env.GITHUB_TOKEN,"Accept":"application/vnd.github+json","Content-Type":"application/json","X-GitHub-Api-Version":"2022-11-28"},
      body:JSON.stringify({ref:"main",inputs:input})});
    return {...receipt,http_status:res.status,state:res.status===204?"DISPATCH_ACCEPTED_NOT_RUN_PROOF":"DISPATCH_REJECTED"};
  } catch {
    return {...receipt,state:"DISPATCH_TRANSPORT_ERROR"};
  }
}
export default {
  async scheduled(controller,env,ctx) {
    const task=dispatchScheduled(controller,env).then(receipt=>{
      console.log(JSON.stringify(receipt));
      if(receipt.state!=="DISPATCH_ACCEPTED_NOT_RUN_PROOF") throw Error(receipt.state);
    });
    ctx.waitUntil(task);
  }
};
