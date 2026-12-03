"""Bounded postrace complementary source replay. Never create a synthetic revision."""
from hashlib import sha256
from diagnostics.kyoto_impl43_postrace_items import inspect_items,_utc
from diagnostics.kyoto_impl30_day_coverage import digest

class LatestOriginals:
    """Keep at most 13 independently navigated raw pages, with exact UTC/run.
    A same-time conflict cannot select either page; a later observation can
    supersede the conflict. No older fallback after a content mismatch.
    """
    def __init__(self):self.pages={}
    def add(self,rid,pages):
        if not str(rid).isdigit() or int(rid)<=0:return
        for name,item in pages.items():
            if name!="payout_meeting.html" and name not in {f"r{n:02d}_result.html" for n in range(1,13)}:continue
            try:
                raw,m=item
                if not isinstance(raw,bytes) or m["sha256"]!=sha256(raw).hexdigest() or m["bytes"]!=len(raw):continue
                stamp=_utc(m["captured_at_utc"])
                record={"run_id":str(rid),"raw":raw,"meta":m,"stamp":stamp,"conflict":False}
                old=self.pages.get(name)
                if old is None or stamp>old["stamp"]:self.pages[name]=record
                elif stamp==old["stamp"]:
                    if old["conflict"] or old["raw"]!=raw:self.pages[name]={"stamp":stamp,"conflict":True}
                    elif int(rid)>int(old["run_id"]):self.pages[name]=record
            except (ValueError,TypeError,KeyError,AttributeError):continue
    def match(self,day,roster,starts,chains):
        out={}
        payout=self.pages.get("payout_meeting.html")
        for race in range(1,13):
            result=self.pages.get(f"r{race:02d}_result.html")
            row={"state":"INDEPENDENT_ORIGINAL_MISSING","fields":{},"strict_finality_credit":False,"settlement_authorized":False}
            out[str(race)]=row
            if not result or not payout or not roster.get(race) or not starts.get(race):continue
            if result["conflict"] or payout["conflict"]:
                row["state"]="LATEST_TIMESTAMP_CONFLICT";continue
            if result["run_id"]==payout["run_id"]:
                row["state"]="SAME_RUN_EXISTING_REPLAY";continue
            a,b=result["meta"],payout["meta"]
            row.update(result_run_id=result["run_id"],payout_run_id=payout["run_id"],result_sha256=a["sha256"],payout_sha256=b["sha256"],
                result_utc=a["captured_at_utc"],payout_utc=b["captured_at_utc"],named_roster_digest=digest(roster[race]),start_utc=starts[race])
            try:
                checked=inspect_items(result_raw=result["raw"],payout_raw=payout["raw"],day=day,race=race,registered=roster[race],
                    result_url=a["source_url"],result_utc=a["captured_at_utc"],payout_utc=b["captured_at_utc"],start_utc=starts[race])
                for field in ("quinella_payout","bracket_quinella_payout"):
                    proof=checked["fields"].get(field)
                    if proof is None:continue
                    old=chains.get("races",{}).get(str(race),{}).get(field,{})
                    last=old.get("latest")
                    # Do not treat cross-run content agreement as a correction
                    # or a replacement of a same-run version.
                    conflict=old.get("state")=="CONFLICT" or bool(last and last["value_digest"]!=proof["value_digest"])
                    row["fields"][field]={"source":proof,"state":"CONFLICT_WITH_EXISTING_CHAIN" if conflict else "CROSS_RUN_CONTENT_MATCH",
                        "result_run_id":result["run_id"],"payout_run_id":payout["run_id"],"strict_finality_credit":False,"settlement_authorized":False}
                row["errors"]=checked["errors"]
                row["state"]="CROSS_RUN_SUPPORT_AVAILABLE" if any(v["state"]=="CROSS_RUN_CONTENT_MATCH" for v in row["fields"].values()) else "CROSS_RUN_UNRESOLVED"
            except (ValueError,TypeError,KeyError,AttributeError) as e:
                row["state"]="CROSS_RUN_UNRESOLVED";row["error_class"]=type(e).__name__
        return {"schema":"kyoto_postrace_crossrun_support.v1","day":day,"races":out,"source_http_requests":0,"strict_finality_credit":False,"settlement_authorized":False}
