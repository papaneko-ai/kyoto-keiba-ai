"""E100 independently verify encrypted candidate packet and external upload time.
No acquisition, result lookup or model selection.
"""
import json,os,socket
from pathlib import Path
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from diagnostics.impl90_actual_p3_replay import archive,read,sha,canonical,gh
from diagnostics.kyoto_future_source_bridge import load_bank,api,REPO,cached_cards
from diagnostics.kyoto_future_research_bank import packet,verify_freeze
from diagnostics.kyoto_pair_research_fit import require,utc
def decode(raw,key,rid):
    m=json.loads(read(raw,"manifest.json"));cipher=read(raw,"research_packet.aesgcm")
    aad=f"{REPO}|P3_FUTURE_PACKET|{rid}"
    require(m["schema"]=="kyoto_future_packet_aesgcm.v1" and m["aad"]==aad and m["run_id"]==str(rid) and m["plaintext_uploaded"] is False,"manifest")
    require(sha(cipher)==m["ciphertext_sha256"],"ciphertext")
    plain=AESGCM(bytes.fromhex(key)).decrypt(bytes.fromhex(m["nonce_hex"]),cipher,aad.encode())
    require(sha(plain)==m["plaintext_sha256"],"plaintext")
    return json.loads(plain)
def key(v):
    d,n=v.split(":");return d,int(n)
def audit(body,bank,available,*,created,completed,zip_digest):
    p=body["packet"];cards={key(k):v for k,v in body["inputs"].items()}
    require(p["bank_available_utc"]==utc(available).isoformat(),"actual bank time")
    if "slot_cache" in body:
        cached,_=cached_cards(body["slot_cache"],body["slot_cache"]["day"])
        require(cached==cards and body["slot_cache"]["archive_refs"]==body["archive_refs"],"source cache recomputation")
    # Recompute every probability from the authenticated encrypted packet,
    # rather than trusting success or the packet's own freeze field.
    recomputed=packet(cards,bank,decision_utc=p["decision_utc"],mode="PROSPECTIVE_CANDIDATE",bank_available_utc=available)
    require(recomputed==p,"packet recomputation")
    states=verify_freeze(p,artifact_created_utc=created,workflow_completed_utc=completed,artifact_sha256=zip_digest)
    return {"schema":"kyoto_future_packet_audit.v1","packet_sha256":p["packet_sha256"],"bank_sha256":p["bank_sha256"],
        "source_run":body["source_run"],"artifact_created_utc":utc(created).isoformat(),"races":states,
        "prestart_artifact_races":sum(v["state"]=="PRESTART_ARTIFACT_TIME_VERIFIED" for v in states.values()),
        "late_artifact_races":sum(v["state"]=="ARTIFACT_TOO_LATE" for v in states.values()),
        "packet_recomputed":True,"slot_cache_recomputed":"slot_cache" in body,"source_originals_reopened":False,"source_http_requests":0,
        "independent_future_results_scored":0,"production_eligible":False}
def denied(*a,**k):raise RuntimeError("source network forbidden")
def main():
    require(os.environ["GITHUB_REPOSITORY"]==REPO,"repo")
    socket.socket.connect=denied;socket.create_connection=denied
    rid=int(os.environ["PACKET_RUN_ID"])
    run=api(f"repos/{REPO}/actions/runs/{rid}")
    require(run["id"]==rid and run["head_repository"]["full_name"]==REPO and run["head_branch"]=="main" and run["event"]=="workflow_run" and run["status"]=="completed" and run["conclusion"]=="success" and run["path"].split("@",1)[0]==".github/workflows/impl99-future-source-bridge.yml","packet workflow")
    # Verify exact recorded workflow bytes, not a guessed source name.
    import base64,hashlib
    w=api(f"repos/{REPO}/contents/.github/workflows/impl99-future-source-bridge.yml?ref={run['head_sha']}")
    raw_workflow=base64.b64decode(w["content"],validate=False)
    require(hashlib.sha1(b"blob "+str(len(raw_workflow)).encode()+b"\0"+raw_workflow).hexdigest()==w["sha"],"workflow blob")
    local=Path(os.environ["GITHUB_WORKSPACE"])/".github/workflows/impl99-future-source-bridge.yml"
    require(raw_workflow==local.read_bytes(),"approved workflow changed")
    listing=api(f"repos/{REPO}/actions/runs/{rid}/artifacts?per_page=100")
    require(listing["total_count"]==len(listing["artifacts"]),"packet inventory")
    matches=[a for a in listing["artifacts"] if a["name"].startswith("kyoto-future-packet-") and a["expired"] is False]
    require(len(matches)==1,"packet artifact")
    a=matches[0];z=a["digest"];require(z.startswith("sha256:"),"zip digest")
    blob=archive((rid,a["id"],run["head_sha"],z[7:]))
    body=decode(blob,os.environ["ARCHIVE_KEY"],rid)
    source=body["source_run"];require(a["name"]==f"kyoto-future-packet-{source}","source identity")
    src=api(f"repos/{REPO}/actions/runs/{source}")
    from diagnostics.kyoto_generic_source_recovery import identity,exact_inventory
    day,lanes=identity(src,source)
    require(src["path"].split("@",1)[0]==".github/workflows/kyoto-meeting-source.yml","source workflow")
    require(utc(src["updated_at"])<=utc(body["packet"]["decision_utc"]),"source run after computation")
    require(body["slot_cache"]["day"]==day,"source cache day")
    source_runs={source:src}
    for ref in body["archive_refs"]:
        sr,aid,lane,head,digest=ref
        if sr not in source_runs:source_runs[sr]=api(f"repos/{REPO}/actions/runs/{sr}")
        rr=source_runs[sr];rd,rl=identity(rr,sr)
        require(rd==day and rr["path"].split("@",1)[0]==".github/workflows/kyoto-meeting-source.yml" and head==rr["head_sha"] and lane in rl and utc(rr["updated_at"])<=utc(body["packet"]["decision_utc"]),"source ref")
        meta=api(f"repos/{REPO}/actions/artifacts/{aid}")
        require(meta["id"]==aid and meta["workflow_run"]["id"]==sr and meta["digest"]=="sha256:"+digest and meta["name"]==f"kyoto-{lane}-{sr}-{day}" and utc(meta["created_at"])<=utc(body["packet"]["decision_utc"]),"original archive metadata")
    bank,available=load_bank()
    report=audit(body,bank,available,created=a["created_at"],completed=run["updated_at"],zip_digest=z[7:])
    require(all(k.startswith(day+":") for k in report["races"]),"day binding")
    report.update(packet_run=rid,packet_artifact=a["id"],packet_archive_sha256=z[7:])
    out=Path(os.environ["GITHUB_WORKSPACE"])/"p3-future-packet-audit";out.mkdir(exist_ok=False)
    (out/"summary.json").write_bytes(canonical(report)+b"\n")
    print("E100_PACKET_AUDIT "+json.dumps(report,sort_keys=True))
if __name__=="__main__":main()
