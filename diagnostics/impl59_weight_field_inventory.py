"""Scoped offline field inventory: actual archived Nov29 slots, not new source capture."""
import copy,json,re,tempfile,subprocess
from pathlib import Path
from collections import Counter
from unittest.mock import patch
from bs4 import BeautifulSoup
from impl46_common_runtime_proof import original_archive,REPO,KEY,DAY,PIN,ROOT,deny,gh,sha
from diagnostics.kyoto_nov15_encrypted_evidence import decrypt_evidence
from diagnostics.kyoto_impl30_day_coverage import extract_slot,combine
from diagnostics.kyoto_weekend_postflight import check_originals
from diagnostics.kyoto_impl31_sp_saved_roster_audit import assess_checked
from diagnostics.kyoto_impl39_sp_market_union import assess,context
from diagnostics.kyoto_sp_body_weight import decode,norm
FIELDS=("body_weight_kg","body_weight_change_kg")
REFS={
46205662799:{"pc":(15288175085,"43b70abc77543b28eeecfb67758b314db92dd123930e744783647afb6997954f"),"sp":(15288085488,"df34b15f1272f0b1ab5fd37daabab2c01fc73919fe4be87ec67d6912fc7ef3d7")},
46210472820:{"pc":(15289746344,"732f0e641fccf6e7ecbe2a82639f1ee090f793177aaaa0220c36c51eb6d3e68e"),"sp":(15290036042,"a146cf3faa6da8e19648f4cda974e464673c2aadf721362a27dbf25a7864576f")},
46214697481:{"pc":(15291810468,"1b70ef59db7de90258ae4636dcfbf3feeac71eb9a5425b5a66f25f5c949ad04d"),"sp":(15291820664,"557ab0d494da8d3a88a8ee804cd804b4294f81483d59cfed8bf6845ff1a26763")},
46218138450:{"pc":(15293191028,"43639b09126e5b41dbd5dc570960d549719bc71c7324a48b87808e6fae0691b6"),"sp":(15292758159,"49de026887b88b582665f80f8b2c3c0729a7a343ace78c8a8831d4d1471dac0b")}}
def counts(slot):
    return {f:sum(f in v for row in slot["races"].values() for v in row.get("horse_weights",{}).values()) for f in FIELDS}
def compare(pcs,sps):
    control=copy.deepcopy(sps)
    for slot in control:
        for row in slot["races"].values():row.pop("horse_weights",None);row.pop("sp_weight_card",None)
    before=combine(DAY,pcs,sp_slots=control);after=combine(DAY,pcs,sp_slots=sps)
    assert all(before["totals"][f]==after["totals"][f] for f in before["totals"] if f not in FIELDS)
    assert after==combine(DAY,pcs,sp_slots=sps)
    return {"before":{f:before["totals"][f] for f in FIELDS},"after":{f:after["totals"][f] for f in FIELDS},
            "selected_sp":{f:sum(v[f].get("channel")=="SP" and v[f]["state"]=="SOURCE_VERIFIED" for row in after["races"].values() for v in row["horses"].values()) for f in FIELDS}}
def main():
    assert subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()==PIN
    meta=json.loads(gh("actions/artifacts/15334437001"));data=gh("actions/artifacts/15334437001/zip")
    assert meta["workflow_run"]["id"]==46322005864 and meta["digest"]=="sha256:5510d9c1c5bf57c298a08fdec028f90ca3c98ca88995ca13654b2476fea977f3" and sha(data)=="5510d9c1c5bf57c298a08fdec028f90ca3c98ca88995ca13654b2476fea977f3"
    results=[];errors=[];pcs=[];sps=[]
    with tempfile.TemporaryDirectory() as td:
        root=Path(td)
        for rid,lanes in REFS.items():
            paths={}
            for lane,(aid,digest) in lanes.items():
                try:
                    cipher=root/f"{rid}-{lane}-cipher";cipher.mkdir()
                    original_archive(cipher,rid,aid,digest,lane)
                    raw=root/f"{rid}-{lane}"
                    decrypt_evidence(cipher,raw,key_hex=KEY,repo=REPO,run_id=str(rid),day=DAY)
                    paths[lane]=raw
                except Exception as exc:errors.append({"run_id":rid,"lane":lane,"stage":"archive","error_class":type(exc).__name__})
            with patch("socket.socket.connect",side_effect=deny),patch("socket.create_connection",side_effect=deny):
                pc=None
                if "pc" in paths:
                    try:
                        pc=extract_slot(paths["pc"],DAY,rid);pcs.append(pc)
                    except Exception as exc:errors.append({"run_id":rid,"lane":"pc","stage":"replay","error_class":type(exc).__name__})
                if "sp" not in paths:continue
                try:
                    raw=paths["sp"];post=check_originals(raw,day=DAY,channel="SP")
                    rosters=assess_checked(raw,DAY,post)
                    sp=assess(raw,DAY,rid,post,rosters,context([pc],DAY) if pc else {})
                    sps.append(sp);shapes=Counter();delta_patterns=0;nodes=0
                    for row in post["source_rows"]:
                        name=row["filename"]
                        if not re.fullmatch(r"r[0-9]{2}_official_sp_racecard\.html",name):continue
                        soup=BeautifulSoup(decode((raw/name).read_bytes()),"html.parser")
                        for node in soup.select("td.uma .batai"):
                            value=norm(node.get_text(" ",strip=True));nodes+=1
                            delta_patterns+=int(bool(re.search(r"[3-6][0-9]{2}\s*(?:kg)?\s*\(\s*[+-]?[0-9]{1,2}\s*\)",value)))
                            shape=re.sub(r"[0-9]","D",value)
                            shape=re.sub(r"[^DkgKG牡牝せんセン騸セ鹿黒青栗栃芦白毛初出走未発表増減不明取消除外/()+\- :：.]","?",shape)
                            shapes[shape[:100]]+=1
                    results.append({"run_id":rid,"sp_artifact_id":lanes["sp"][0],"verified_current_weight_role_nodes":nodes,
                       "explicit_numeric_delta_pattern_nodes":delta_patterns,"role_format_shapes":shapes.most_common(12),
                       "observed":counts(sp),"per_slot":compare([pc] if pc else [],[sp])})
                except Exception as exc:errors.append({"run_id":rid,"lane":"sp","stage":"replay","error_class":type(exc).__name__})
    assert results and sps
    result={"collector":PIN,"prior_verified_proof_artifact":15334437001,"per_slot":results,"union":compare(pcs,sps),
        "errors":errors,"source_network_requests":0,"full_data_acquisition_certified":False}
    out=ROOT/"sp-weight-field-evidence";out.mkdir()
    (out/"summary.json").write_text(json.dumps(result,sort_keys=True,ensure_ascii=True)+"\n")
    print("E59_FIELD_INVENTORY",json.dumps(result,sort_keys=True,ensure_ascii=False))
if __name__=="__main__":main()
