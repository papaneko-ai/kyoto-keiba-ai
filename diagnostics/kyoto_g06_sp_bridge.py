"""Lazy bridge to already established independent SP discovery.
No URL generation, no parallel source requests and no extra discovery on a
healthy PC path. Original SP discovery pages stay in the PC lane AES archive.
"""
import json,re,time
from pathlib import Path
from hashlib import sha256
from datetime import datetime,timezone
from zoneinfo import ZoneInfo
from urllib.parse import urlsplit
from diagnostics.kyoto_weekend_sp_discovery import discover,observed_kyoto_race_candidates
from diagnostics.kyoto_impl31_sp_saved_roster_audit import exact_mobile_race,utc

def anchors(root,day,now):
    root=Path(root);path=root/"sp_discovery_receipt.json"
    if path.is_symlink() or not path.is_file() or not 0<path.stat().st_size<=1_500_000:
        raise ValueError("sp_discovery_receipt")
    doc=json.loads(path.read_text(encoding="utf8"))
    if (doc.get("schema")!="kyoto_weekend_sp_independent_discovery.v1" or
        doc.get("day")!=day or doc.get("not_pc_derived") is not True):
        raise ValueError("sp_discovery_identity")
    if doc.get("stop_followup_http") is True:
        return "SP_ACCESS_OR_TRANSPORT_STOPPED",{}
    if doc.get("stop_followup_http") is not False or not isinstance(doc.get("attempts"),list):
        raise ValueError("sp_discovery_scope")
    found={n:{} for n in range(1,13)}
    for item in doc["attempts"]:
        try:
            name=item.get("file")
            if not isinstance(name,str) or not re.fullmatch(r"official_sp_discovery_[1-6]\.html",name):continue
            p=root/name
            if p.is_symlink() or not p.is_file() or not 0<p.stat().st_size<=1_500_000:continue
            raw=p.read_bytes();digest=sha256(raw).hexdigest();stamp=utc(item["captured_at_utc"])
            if digest!=item.get("sha256") or len(raw)!=item.get("bytes") or stamp>now or stamp.astimezone(ZoneInfo("Asia/Tokyo")).strftime("%Y%m%d")!=day:continue
            url=item["url"];u=urlsplit(url)
            if u.scheme!="https" or u.netloc not in ("sp.jra.jp","app.jra.jp") or u.path not in ("/","/JRADB/accessD.html") or u.fragment:continue
            for n,urls in observed_kyoto_race_candidates(raw,url,day).items():
                for target in urls:
                    n=int(n)
                    if not exact_mobile_race(target,day,n):continue
                    candidate={"state":"VERIFIED_OBSERVED_SP_ANCHOR","url":target,"source_sha256":digest,
                        "filename":name,"captured_at_utc":stamp.isoformat()}
                    prev=found[n].get(target)
                    if prev is None or (stamp,name)<(utc(prev["captured_at_utc"]),prev["filename"]):
                        found[n][target]=candidate
        except (ValueError,KeyError,TypeError,AttributeError,OSError):continue
    # Never select among contradictory same-race navigation links.
    return "DISCOVERY_ORIGINALS_REPLAYED",{n:next(iter(v.values())) for n,v in found.items() if len(v)==1}

class ObservedSPFallback:
    def __init__(self,root,day,transport,pacer,*,deadline,clock=time.monotonic,wall=lambda:datetime.now(timezone.utc),discovery=discover):
        self.root=Path(root);self.day=day;self.transport=transport;self.pacer=pacer
        self.deadline=deadline;self.clock=clock;self.wall=wall;self.discovery=discovery
        self.state="NOT_YET_NEEDED";self.found={}
    def __call__(self,spec,verified_start_utc):
        if spec.race_day!=self.day or spec.venue!="京都":return {"state":"SP_ANCHOR_WRONG_MEETING"}
        if self.clock()>=self.deadline or self.wall()>=utc(verified_start_utc):return {"state":"SP_ANCHOR_NO_REMAINING_TIME"}
        if getattr(self.transport,"stop_reason",None) is not None:return {"state":"SP_ACCESS_OR_TRANSPORT_STOPPED"}
        if self.state=="NOT_YET_NEEDED":
            self.state="SP_DISCOVERY_ATTEMPTED"
            try:
                self.discovery(self.root,day=self.day,opener=self.transport,pacer=self.pacer)
                self.state,self.found=anchors(self.root,self.day,self.wall())
            except Exception:
                self.state="SP_ANCHOR_REPLAY_UNAVAILABLE"
        if getattr(self.transport,"stop_reason",None) is not None:return {"state":"SP_ACCESS_OR_TRANSPORT_STOPPED"}
        if self.state!="DISCOVERY_ORIGINALS_REPLAYED":return {"state":self.state}
        v=self.found.get(spec.race_number)
        if v is None:return {"state":"SP_ANCHOR_NOT_UNIQUELY_OBSERVED"}
        if self.clock()>=self.deadline or self.wall()>=utc(verified_start_utc):return {"state":"SP_ANCHOR_NO_REMAINING_TIME"}
        return dict(v)
