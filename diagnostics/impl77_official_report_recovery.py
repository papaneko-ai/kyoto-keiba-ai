"""Reopen the newly captured official report without another source request.
The fixed historical obligation is official evidence of non-offer, not odds
or full settlement. Retain all prior coverage and the fixed gross denominator.
"""
import hashlib,json,io,os,socket,subprocess,zipfile
from datetime import datetime,timezone
from pathlib import Path
from diagnostics.kyoto_market_applicability import replay_reports,NEG

REPO="papaneko-ai/kyoto-keiba-ai"
DAY="20261129"
RUN=46394664868
ARTIFACT=15364724168
ARCHIVE="5ce7f183818978e25b0574c95ad636d4c1e4bc5e82a2a864da7bfacf6b3eb34b"
PDF="63ae27e87bab696dd9ea7e57c0f369c0dd6eda1e0efa8ea7c9c6312ce6b3bc7e"
PRIOR_RUN=46363697046
PRIOR_ARTIFACT=15351990389
PRIOR_DIGEST="27a75657983bef56ff0ec5dc39584eeabc2b5e7f53d1e8dbcfa0c77f83165091"

def gh(p):
    return subprocess.check_output(["gh","api",f"repos/{REPO}/{p}"],timeout=35,stderr=subprocess.DEVNULL)
def get(p):return json.loads(gh(p))
def download(a):return gh(f"actions/artifacts/{a}/zip")
def digest(raw):return hashlib.sha256(raw).hexdigest()
def denied(*args,**kw):raise RuntimeError("source_network_forbidden")
def main():
    assert os.environ["GITHUB_REPOSITORY"]==REPO
    # Disable Python network; authenticated gh subprocess reads only GitHub.
    socket.socket.connect=denied;socket.create_connection=denied
    source=get(f"actions/runs/{RUN}")
    assert source["id"]==RUN and source["head_branch"]=="main"
    assert source["head_repository"]["full_name"]==REPO and source["event"]=="schedule"
    assert source["path"].split("@",1)[0]==".github/workflows/kyoto-official-market-sale-report.yml"
    assert source["status"]=="completed" and source["conclusion"]=="success"
    prior=get(f"actions/artifacts/{PRIOR_ARTIFACT}")
    assert prior["workflow_run"]["id"]==PRIOR_RUN and prior["digest"]=="sha256:"+PRIOR_DIGEST
    raw=download(PRIOR_ARTIFACT)
    assert len(raw)==prior["size_in_bytes"] and digest(raw)==PRIOR_DIGEST
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names=[n for n in z.namelist() if Path(n).name=="review.json"]
        assert len(names)==1
        baseline=json.loads(z.read(names[0]))
    assert baseline["day"]==DAY
    row=next(r for r in baseline["coverage"]["races"] if r["race"]==9)
    assert not any(x.get("family")=="bracket_quinella" for x in row.get("bound_evidence",[]))
    assert not any(x.get("family")=="bracket_quinella" for s in row.get("retained_conflict_sources",[]) for x in s.get("source_bound_cells",[]))
    chain=baseline.get("postrace_isolated_replay",{}).get("item_chains",{}).get("races",{}).get("9",{}).get("bracket_quinella_payout",{})
    assert not any(p.get("state") in ("EXPLICIT_FINAL","OFFICIAL_PUBLISHED") and p.get("value",{}).get("payout_per_100") for p in chain.get("observations",[]))
    replay=replay_reports(DAY,datetime.now(timezone.utc),os.environ["ARCHIVE_KEY"],get=get,download=download)
    # The independently reopened exact original establishes the official
    # evidence obligation. No credit based on the capture log or summary.
    matches=[s for s in replay["reports"] if s["run_id"]==RUN and s["artifact_id"]==ARTIFACT]
    assert len(matches)==1,{"state":replay["state"],"errors":replay["errors"]}
    s=matches[0];v=s["replayed"];p=v["races"]["9"]
    assert s["archive_sha256"]==ARCHIVE and v["original_sha256"]["report.pdf"]==PDF
    assert v["capture_state"]=="ORIGINAL_CAPTURED" and v["prestart_odds_credit"] is False
    assert set(v["races"])==set(map(str,range(1,13)))
    assert p["state"]==NEG
    assert replay["index_complete"] is True and not replay["errors"],replay["errors"]
    assert all(x["replayed"].get("races",{}).get("9",{}).get("state")==NEG for x in replay["reports"])
    receipt={"schema":"kyoto_fixed_official_evidence_closure.v1","day":DAY,"race":9,
        "obligation":"R9_BRACKET_QUINELLA_OFFICIAL_NONSALE_EVIDENCE",
        "state":"OFFICIAL_EVIDENCE_INDEPENDENTLY_REOPENED","closed_evidence_obligations":1,
        "source_run":RUN,"artifact_id":ARTIFACT,"archive_sha256":ARCHIVE,"pdf_sha256":PDF,
        "baseline_run":PRIOR_RUN,"baseline_artifact":PRIOR_ARTIFACT,"baseline_digest":PRIOR_DIGEST,
        "proof":p,"fixed_denominator":89,"source_http_requests":0,
        "prestart_odds_credit":False,"denominator_changed":False,"full_acquisition_certified":False,
        "formal_coverage_reintegration_proved":False}
    out=Path("official-evidence-recovery");out.mkdir(exist_ok=True)
    (out/"receipt.json").write_text(json.dumps(receipt,sort_keys=True,ensure_ascii=False)+"\n",encoding="utf8")
    print("OFFICIAL_EVIDENCE_RECOVERY "+json.dumps(receipt,sort_keys=True))
if __name__=="__main__":main()
