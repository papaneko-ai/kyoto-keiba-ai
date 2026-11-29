"""Evidence-only November 29 PC replay. No source HTTP, no promotion.
The trusted reader extracts independent cells from already authenticated originals.
A missing cell means not independently established by this archive, not an
absent original or a failed daily union.
"""
import json,re,sys
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import patch

SCHEMA="kyoto_incident_item_replay.v1"
FAMILIES=("racecard","profile","prior_form","quinella","bracket_quinella")
STAGES={"racecard":"G03","profile":"G04","prior_form":"G04","quinella":"G06","bracket_quinella":"G06"}
def stamp(value):
    t=datetime.fromisoformat(value.replace("Z","+00:00"))
    if t.utcoffset()!=timezone.utc.utcoffset(None):raise ValueError("not_utc")
    return t
def valid(p,cutoff,day):
    try:
        return (isinstance(p,dict) and all(isinstance(p.get(k),str) and re.fullmatch(r"[0-9a-f]{64}",p[k]) for k in ("sha256","value_digest"))
                and stamp(p["utc"]).strftime("%Y%m%d")==day and stamp(p["utc"])<cutoff)
    except (AttributeError,ValueError,TypeError,KeyError):return False

def summarize_slot(slot,day,run_id):
    if day!="20261129" or type(run_id) is not int or run_id<=0 or slot.get("day")!=day or slot.get("run_id")!=str(run_id):
        raise ValueError("slot_identity")
    races=slot.get("races")
    if not isinstance(races,dict) or not set(races)<={str(n) for n in range(1,13)}:raise ValueError("slot_races")
    counts={f:{"verified":0,"known_expected":0,"unknown_denominator_races":0} for f in FAMILIES}
    cells=[]; unknown=[]; paired=[]
    def add(race,f,p,cutoff,horse=None):
        ok=cutoff is not None and valid(p,cutoff,day)
        counts[f]["known_expected"]+=1;counts[f]["verified"]+=int(ok)
        row={"race":race,"family":f,"stage":STAGES[f],"state":"REPLAY_VERIFIED" if ok else "NOT_INDEPENDENTLY_ESTABLISHED_IN_THIS_ARCHIVE"}
        if horse is not None:row["horse"]=horse
        if ok:row["proof"]={k:p[k] for k in ("sha256","utc","value_digest")}
        cells.append(row)
        return ok
    for n in range(1,13):
        row=races.get(str(n),{})
        try:
            cutoff=stamp(row["start_utc"])
            horses=row["horses"]
            if cutoff.strftime("%Y%m%d")!=day or not isinstance(horses,dict) or not 2<=len(horses)<=18 or set(horses)!={str(h) for h in range(1,len(horses)+1)} or not valid(row["racecard"],cutoff,day):
                raise ValueError("unproved_roster")
        except (KeyError,TypeError,ValueError,AttributeError):
            add(n,"racecard",{},None)
            unknown.append(n)
            for f in ("profile","prior_form"):counts[f]["unknown_denominator_races"]+=1
            for f in ("quinella","bracket_quinella"):add(n,f,{},None)
            continue
        add(n,"racecard",row["racecard"],cutoff)
        for h in sorted(horses,key=int):
            fs=horses[h] if isinstance(horses[h],dict) else {}
            for f in ("profile","prior_form"):add(n,f,fs.get(f),cutoff,int(h))
        ms=row.get("markets",{})
        if not isinstance(ms,dict):ms={}
        oks=[add(n,f,ms.get(f),cutoff) for f in ("quinella","bracket_quinella")]
        if all(oks) and row.get("paired_same_slot") is True:paired.append(n)
    return {"schema":SCHEMA,"day":day,"run_id":run_id,"scope":"ONE_AUTHENTICATED_PC_ARCHIVE_ONLY",
            "counts":counts,"cells":cells,"unknown_roster_races":unknown,"paired_market_races":paired,
            "new_source_http_requests":0,"full_acquisition_certified":False,"automatic_code_promotion":False}

def main():
    if len(sys.argv)!=4:raise SystemExit(2)
    from diagnostics.kyoto_impl30_day_coverage import extract_slot
    root=Path(sys.argv[1]);day=sys.argv[2];rid=int(sys.argv[3])
    if root.is_symlink() or not root.is_dir():raise ValueError("replay_root")
    def denied(*a,**kw):raise AssertionError("source_network_forbidden")
    with patch("socket.socket.connect",side_effect=denied),patch("socket.create_connection",side_effect=denied):
        result=summarize_slot(extract_slot(root,day,rid),day,rid)
    print(json.dumps(result,sort_keys=True,separators=(",",":"),allow_nan=False))
if __name__=="__main__":main()
