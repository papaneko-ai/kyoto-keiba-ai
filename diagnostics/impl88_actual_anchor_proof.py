"""Exact SP anchor repair: use authentic archived link bytes; injected
label absence is a separate simulated failure, not a new real observation."""
import hashlib,io,json,os,socket,subprocess,tempfile,zipfile
from pathlib import Path
from datetime import datetime,timezone
from bs4 import BeautifulSoup
from diagnostics.kyoto_nov15_encrypted_evidence import decrypt_evidence
from diagnostics.kyoto_g06_sp_bridge import anchors
from diagnostics.kyoto_weekend_sp_discovery import observed_kyoto_race_candidates,official_sp_anchors
from diagnostics.kyoto_impl31_sp_saved_roster_audit import exact_mobile_race
REPO="papaneko-ai/kyoto-keiba-ai";DAY="20261129";RID=46218138450;AID=15292758159
SHA="49de026887b88b582665f80f8b2c3c0729a7a343ace78c8a8831d4d1471dac0b";HEAD="0f2f5d38ca020f7a2b7942abb2860515ce9f08a0"
def gh(p,binary=False):
    raw=subprocess.check_output(["gh","api",f"repos/{REPO}/{p}"],timeout=40,stderr=subprocess.DEVNULL)
    return raw if binary else json.loads(raw)
def deny(*a,**kw):raise RuntimeError("source_network_forbidden")
def main():
    assert os.environ["GITHUB_REPOSITORY"]==REPO
    socket.socket.connect=deny;socket.create_connection=deny
    run=gh(f"actions/runs/{RID}");a=gh(f"actions/artifacts/{AID}")
    assert run["head_sha"]==HEAD and run["head_branch"]=="main" and run["conclusion"]=="success"
    assert a["workflow_run"]["id"]==RID and a["digest"]=="sha256:"+SHA and a["expired"] is False
    blob=gh(f"actions/artifacts/{AID}/zip",True);assert hashlib.sha256(blob).hexdigest()==SHA and len(blob)==a["size_in_bytes"]
    with tempfile.TemporaryDirectory() as d:
        p=Path(d);enc=p/"enc";enc.mkdir()
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            for n in ("manifest.json","originals.tar.gz.aesgcm"):
                f=[x for x in z.namelist() if Path(x).name==n];assert len(f)==1
                (enc/n).write_bytes(z.read(f[0]))
        raw=p/"raw";decrypt_evidence(enc,raw,key_hex=os.environ["ARCHIVE_KEY"],repo=REPO,run_id=str(RID),day=DAY)
        state,found=anchors(raw,DAY,datetime(2026,11,29,23,tzinfo=timezone.utc))
        assert state=="DISCOVERY_ORIGINALS_REPLAYED" and set(found)==set(range(1,13)),sorted(found)
        rows=[]
        from urllib.parse import urljoin
        for n,record in sorted(found.items()):
            source=(raw/record["filename"]).read_bytes()
            assert hashlib.sha256(source).hexdigest()==record["source_sha256"]
            receipt=json.loads((raw/"sp_discovery_receipt.json").read_text())
            item=next(x for x in receipt["attempts"] if x.get("file")==record["filename"])
            parent=item["url"];target=record["url"]
            assert exact_mobile_race(target,DAY,n)
            assert target in [u for u,l,t in official_sp_anchors(source,parent,DAY)]
            soup=BeautifulSoup(source,"html.parser")
            nodes=[x for x in soup.select("a[href]") if urljoin(parent,x["href"])==target]
            assert nodes
            # Isolate the actual anchor, remove its visible label only.
            # Use exact observed href; never construct a live source URL.
            original=nodes[0];original.clear()
            assert observed_kyoto_race_candidates(str(original).encode(),parent,DAY)[str(n)]==[target]
            original.string=f"京都 {n%12+1}R"
            assert not any(observed_kyoto_race_candidates(str(original).encode(),parent,DAY).values())
            original.string=f"東京 {n}R"
            assert not any(observed_kyoto_race_candidates(str(original).encode(),parent,DAY).values())
            rows.append({"race":n,"source_sha256":record["source_sha256"],"original_utc":record["captured_at_utc"],"exact_token_verified":True,"missing_label_recovered":True,"wrong_race_and_venue_rejected":True})
        report={"schema":"kyoto_e88_actual_sp_anchor_resolution.v1","source_run":RID,"source_artifact":AID,"source_head":HEAD,"archive_sha256":SHA,
            "actual_anchors":rows,"source_http_requests":0,"live_new_coverage_credit":0,"simulated_label_failure":True}
        out=Path("e88-anchor-proof");out.mkdir(exist_ok=True)
        (out/"report.json").write_text(json.dumps(report,sort_keys=True)+"\n")
        print("E88_ANCHOR_PROOF "+json.dumps(report,sort_keys=True))
if __name__=="__main__":main()
