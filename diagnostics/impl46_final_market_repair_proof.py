"""Independent exact-source replay of the actual historical final markets.

Reuse the authenticated earlier diagnosis to measure the changed stage, while
reopening the original encrypted request chain. No source network or production
write, no conversion of historical final values to prestart values.
"""
import copy,hashlib,io,json,os,subprocess,tempfile,zipfile
from pathlib import Path
from unittest.mock import patch
from bs4 import BeautifulSoup
from diagnostics.kyoto_final_odds_runtime import open_archive,read_member,flat,parent_results,replay_race,WORKFLOW,MARKETS
from diagnostics.kyoto_final_odds_route import structured_final
DAY="20261129"
RUN=46250567518
ART=15305334277
DIG="5fe0d358c010ceb6f4e3d927cc4222330ad7ec5a631389a896bea74114e62a6b"
CANDIDATE="f4de53c54bfb2fe58dc66a094e6c444e7eb1a09d"
DIAG_ART=15306021377
DIAG_DIG="b4fb4e0c86153d9b566e3fb40780d39366f77d01ce0d2d6a3895e8fb9ae47da8"
REPO=os.environ["GITHUB_REPOSITORY"]
def sha(b):return hashlib.sha256(b).hexdigest()
def deny(*a,**k):raise RuntimeError("source_network_forbidden")
def gh(path):return subprocess.check_output(["gh","api",f"repos/{REPO}/{path}"],timeout=40,stderr=subprocess.DEVNULL)
def diagnosis():
    meta=json.loads(gh(f"actions/artifacts/{DIAG_ART}"));raw=gh(f"actions/artifacts/{DIAG_ART}/zip")
    assert meta["id"]==DIAG_ART and meta["workflow_run"]["id"]==46250845186 and meta["expired"] is False
    assert meta["digest"]=="sha256:"+DIAG_DIG and sha(raw)==DIAG_DIG and meta["size_in_bytes"]==len(raw)
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names=[n for n in z.namelist() if Path(n).name=="diagnosis.json"]
        assert len(names)==1
        d=json.loads(z.read(names[0]))
    assert d["archive_id"]==ART and d["archive_sha256"]==DIG and d["new_source_http_requests"]==0
    return d
def main():
    assert subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()==CANDIDATE
    assert os.environ["KYOTO_TARGET_DAY"]==DAY
    old=diagnosis()
    expected={(r["race"],m):v for r in old["races"] for m,v in r["markets"].items() if v["file_present"]}
    assert len(expected)==23 and set(expected)=={(n,m) for n in range(1,13) for m in MARKETS}-{(9,"bracket_quinella")}
    result={}
    mutations=0
    with tempfile.TemporaryDirectory() as t,patch("socket.socket.connect",side_effect=deny),patch("socket.create_connection",side_effect=deny):
        root=Path(t)
        path,p=open_archive(root/"capture",DAY,RUN,WORKFLOW,os.environ["ARCHIVE_KEY"])
        assert p["artifact_id"]==ART and p["archive_sha256"]==DIG
        report=json.loads((path/"receipt.json").read_bytes())
        assert report["day"]==DAY and report["trigger_run_id"]==46250366576
        _,seeds,errors=parent_results(root,DAY,report["trigger_run_id"],os.environ["ARCHIVE_KEY"])
        for race in range(1,13):
            row=report["races"][str(race)]
            source=row["parent"];seed=seeds[(source["run_id"],race)]
            assert seed["source"]==source
            replayed=replay_race(path,DAY,race,seed,out=root/f"race_{race}")
            assert set(replayed)=={m for n,m in expected if n==race},(race,set(replayed))
            for m,obs in replayed.items():
                prev=expected[(race,m)]
                assert prev["structured_final"]["value"] is False and prev["race_identity"]["value"] is True
                assert prev["matrix"]["ok"] and prev["phase"]["value"]=="FINAL"
                assert obs["source_sha256"]==prev["source_sha256"] and obs["pair_count"]==prev["matrix"]["pair_count"]
                raw=read_member(path,race,m+".html")
                assert sha(raw)==obs["source_sha256"] and structured_final(raw)
                # Independently identify the one semantic final node. The
                # surrounding count/shape is not itself a finality criterion.
                soup=BeautifulSoup(raw.decode("cp932",errors="strict"),"html.parser")
                nodes=[n for n in soup.select("#contentsBody div.cell.time strong") if n.get_text(" ",strip=True)=="最終オッズ"]
                assert len(nodes)==1 and len(soup.select("#contentsBody div.cell.time strong"))==2
                # Mutations are fixtures, not original data. Reject a removed
                # final claim and contradictory or duplicated recognized claims.
                node=nodes[0]
                original=str(node)
                for txt in ("最終オッズ","12時00分現在オッズ","オッズは未発表"):
                    n=soup.new_tag("strong");n.string=txt;node.insert_after(n)
                    assert not structured_final(str(soup).encode("cp932",errors="xmlcharrefreplace")),(race,m,txt)
                    n.decompose();mutations+=1
                node.string="参考情報"
                assert not structured_final(str(soup).encode("cp932",errors="xmlcharrefreplace"))
                mutations+=1
                result[(race,m)]=obs
    assert set(result)==set(expected)
    counts={m:sum((n,m) in result for n in range(1,13)) for m in MARKETS}
    summary={"candidate":CANDIDATE,"day":DAY,"source_run":RUN,"source_artifact":ART,"archive_sha256":DIG,"prior_diagnosis_artifact":DIAG_ART,
             "before":{"quinella":0,"bracket_quinella":0},"after":counts,"verified_final_originals":len(result),"counterexamples_rejected":mutations,
             "missing":[{"race":9,"market":"bracket_quinella","state":"NONSALE_OR_OTHER_SOURCE_EVIDENCE_PENDING"}],
             "new_source_http_requests":0,"prestart_credit":0,"production_write":False,"full_day_certified":False,"parent_replay_errors":len(errors)}
    out=Path(os.environ["GITHUB_WORKSPACE"])/"final-repair-proof";out.mkdir(exist_ok=True)
    (out/"summary.json").write_text(json.dumps(summary,sort_keys=True)+"\n")
    (out/"observations.json").write_text(json.dumps([{"race":n,"market":m,**v} for (n,m),v in sorted(result.items())],sort_keys=True)+"\n")
    print("E46_FINAL_REPAIR_PROOF",json.dumps(summary,sort_keys=True))
if __name__=="__main__":main()
