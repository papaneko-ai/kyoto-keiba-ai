"""Isolated research-only extension of the already verified workout replay.
Use its existing selection, independent source binding and corroboration;
capture accepted records and conflict groups privately, never stdout.
"""
import json,os,sys,copy,socket
from pathlib import Path
from unittest.mock import patch
from diagnostics import kyoto_day_workout_replay as replay_module
from diagnostics import kyoto_impl33_workout_runtime as runtime
from diagnostics import kyoto_impl33_hybrid_workout as hybrid
def denied(*a,**k):raise RuntimeError("source network forbidden")
def main():
    cfg=json.loads(Path(sys.argv[1]).read_text());out=Path(sys.argv[2])
    capture={};conflicts={}
    original_recover=hybrid.recover;original_primary=runtime.combine_primary
    def primary(day,n,items,official,**kwargs):
        variants={};result=original_primary(day,n,items,official,clock_observations=variants)
        conflicts[str(n)]=[list(k) for k,v in variants.items() if len(v)>1]
        return result
    def recover(primary,names,obs):
        result=original_recover(primary,names,obs)
        candidates=[n for n,r in cfg["rosters"].items() if {int(k):v for k,v in r["roster"].items()}==names]
        if len(candidates)!=1:raise ValueError("workout roster identity")
        capture[candidates[0]]=copy.deepcopy(result[0])
        return result
    with patch.object(hybrid,"recover",recover),patch.object(runtime,"combine_primary",primary),patch("socket.socket.connect",side_effect=denied),patch("socket.create_connection",side_effect=denied):
        proof=replay_module.replay(cfg["day"],cfg["rosters"],cfg["archives"],bytes.fromhex(os.environ["ARCHIVE_KEY"]))
    # Expose only records the original independent replay actually accepted.
    records={}
    for n,r in proof["races"].items():
        for h,v in r["horses"].items():
            xs=capture[n][int(h)]
            if replay_module.digest(xs)!=v["value_digest"]:raise ValueError("record digest")
            records.setdefault(n,{})[h]={"records":xs,"proof":v}
    out.write_text(json.dumps({"proof":proof,"records":records,"conflict_keys":conflicts},sort_keys=True,ensure_ascii=False,allow_nan=False))
if __name__=="__main__":main()
