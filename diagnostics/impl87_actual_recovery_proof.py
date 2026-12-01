"""Actual-source proof for the newly affected cutoffs and exact-name recovery.
Reuse earlier authenticated source identities; no new JRA request or historic
prestart/strict finality credit. Missing roster and failed index are injected.
"""
import hashlib,io,json,os,socket,subprocess,tempfile,zipfile
from pathlib import Path
from diagnostics.kyoto_nov15_encrypted_evidence import decrypt_evidence
from diagnostics.kyoto_condition_cutoff_replay import attach_cutoffs,proofs
from diagnostics.kyoto_meeting_condition_union import read,combine
from diagnostics.kyoto_final_odds_runtime import open_archive,PARENT
from diagnostics.kyoto_impl30_postrace_replay import reopen_navigation
from diagnostics.kyoto_final_odds_route import seed_from_result
DAY="20261129";REPO="papaneko-ai/kyoto-keiba-ai"
SOURCES={
"aux":(46233921159,15299436164,"3cd78e1ae2cc43869c78a59186c4f41541c3828f","fd18ed9b3a9acbd37d5bff60336f484158b59b67d3664878eb870acacc742652"),
"moisture":(46231227851,15298355971,"fd75749dd1dab0331570c36184265294ed65792f","d56418405594ff9ca771b26b61abdbfbbeab6b25441929f377bd4913bbf8cf3d"),
"postrace":(46250366576,15306080815,"4efa4ae16d11c79c6300f100501a1d1e288cea9c","647accb928afa18890b86cf1933b73cf4d337f589a12dc80aab5691163fbe247")}
def sha(b):return hashlib.sha256(b).hexdigest()
def gh(path,binary=False):
    raw=subprocess.check_output(["gh","api",f"repos/{REPO}/{path}"],stderr=subprocess.DEVNULL,timeout=40)
    return raw if binary else json.loads(raw)
def deny(*a,**kw):raise RuntimeError("source_network_forbidden")
def verify_source(lane):
    rid,aid,head,digest=SOURCES[lane]
    run=gh(f"actions/runs/{rid}")
    assert run["id"]==rid and run["head_sha"]==head and run["status"]=="completed" and run["conclusion"]=="success"
    a=gh(f"actions/artifacts/{aid}")
    assert a["id"]==aid and a["workflow_run"]["id"]==rid and a["digest"]=="sha256:"+digest and a["expired"] is False
    return a
def open_source(root,lane,key):
    rid,aid,head,digest=SOURCES[lane]
    a=verify_source(lane);blob=gh(f"actions/artifacts/{aid}/zip",True)
    assert sha(blob)==digest and len(blob)==a["size_in_bytes"]
    cipher=root/(lane+"-cipher");cipher.mkdir()
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        for n in ("manifest.json","originals.tar.gz.aesgcm"):
            names=[v for v in z.namelist() if Path(v).name==n];assert len(names)==1
            (cipher/n).write_bytes(z.read(names[0]))
    out=root/lane;decrypt_evidence(cipher,out,key_hex=key,repo=REPO,run_id=str(rid),day=DAY)
    return out
def main():
    assert os.environ["GITHUB_REPOSITORY"]==REPO
    key=os.environ["ARCHIVE_KEY"];socket.socket.connect=deny;socket.create_connection=deny
    with tempfile.TemporaryDirectory() as d:
        root=Path(d);pc=open_source(root,"aux",key);moisture=open_source(root,"moisture",key)
        rid,aid,_,_=SOURCES["aux"]
        doc=json.loads((pc/"g03_receipt.json").read_text())
        p=proofs(pc,DAY,rid,aid)
        if "12" not in p:
            from diagnostics.kyoto_condition_cutoff_replay import header_start
            from bs4 import BeautifulSoup
            raw=(pc/"g03_official_racecard_12.html").read_bytes()
            soup=BeautifulSoup(raw.decode("cp932",errors="replace"),"html.parser")
            print("E87_HEADER_LAYOUT",[(x.name,x.get("class",[]),x.get_text(" ",strip=True)[:160],[i.get("alt") for i in x.find_parent("caption").select("img[alt]")]) for x in soup.select("caption .race_header")],flush=True)
            header_start(raw,DAY,12)
            raise AssertionError("authenticated_header_unavailable")
        assert p["12"]["source_sha256"]==doc["races"]["12"]["original_sha256"]
        assert p["12"]["captured_at_utc"]==doc["races"]["12"]["captured_at_utc"]
        from datetime import datetime,timezone,timedelta
        stamp=datetime.fromisoformat(DAY[:4]+"-"+DAY[4:6]+"-"+DAY[6:]+"T"+doc["races"]["12"]["start_time_jst"]+":00").replace(tzinfo=timezone(timedelta(hours=9))).astimezone(timezone.utc).isoformat()
        assert p["12"]["start_utc"]==stamp
        cov={"day":DAY,"races":{str(n):{"state":"NO_VERIFIED_ROSTER","horses":{},"markets":{}} for n in range(1,13)}}
        with_cutoff=attach_cutoffs(DAY,cov,{(rid,"auxiliary"):(pc,{"authenticated_originals":True,"artifact_id":aid})})
        assert with_cutoff["races"]["12"]["condition_start_evidence"]==p["12"] and with_cutoff["races"]["12"]["state"]=="NO_VERIFIED_ROSTER"
        m_rid,m_aid,_,_=SOURCES["moisture"];obs=read("moisture",moisture,DAY)
        condition={"run_id":m_rid,"artifact_id":m_aid,"lane":"moisture","observation":obs,"source_kind":"HISTORICAL_RESEARCH"}
        got=combine(DAY,with_cutoff,[condition])
        assert len(got["observations"])==4 and not any(got["prestart_counts"].values())
        # Separate simulated late-capture test. Do not relabel the actual
        # historical research acquisition as authenticated live capture.
        simulated={**obs,"captured_at_utc":max(v["start_utc"] for v in p.values())}
        late=combine(DAY,with_cutoff,[{**condition,"observation":simulated,"source_kind":"AUTHENTICATED_CAPTURE"}])
        assert not any(late["prestart_counts"].values())
        # Original bytes not changed; a wrong declared digest in a
        # simulated receipt must invalidate the affected header.
        receipt=pc/"g03_receipt.json";old=receipt.read_bytes()
        doc["races"]["12"]["original_sha256"]="0"*64
        receipt.write_text(json.dumps(doc));assert "12" not in proofs(pc,DAY,rid,aid)
        receipt.write_bytes(old);assert proofs(pc,DAY,rid,aid)==p
        # Real encrypted result archive reopened via exact-name fallback,
        # using one injected listing failure. Check actual result originals.
        post_rid,post_aid,_,post_sha=SOURCES["postrace"]
        a=verify_source("postrace");blob=gh(f"actions/artifacts/{post_aid}/zip",True)
        assert sha(blob)==post_sha and len(blob)==a["size_in_bytes"]
        calls=[]
        def api(path):
            if "/artifacts?" in path:
                calls.append(path)
                if "&name=" not in path:raise TimeoutError("injected full index failure")
                assert path.endswith("&name="+a["name"]);return {"total_count":1,"artifacts":[a]}
            return gh(path)
        opened,proof=open_archive(root/"postrace",DAY,post_rid,PARENT,key,get=api,fetch_zip=lambda aid:blob if aid==post_aid else deny())
        assert proof["artifact_id"]==post_aid and proof["archive_sha256"]==post_sha and len(calls)==2
        pages,_,_=reopen_navigation(opened,DAY,only_results=True)
        valid=[]
        for n in range(1,13):
            item=pages.get(f"r{n:02d}_result.html")
            if item:
                raw,meta=item
                seed=seed_from_result(raw,meta,DAY,n)
                assert seed["seed_sha256"]==sha(raw);valid.append(n)
        assert valid==list(range(1,13)),valid
        report={"schema":"kyoto_e87_actual_condition_and_final_recovery.v1","day":DAY,
            "source_refs":SOURCES,"header_proofs":len(p),"race12_start":p["12"]["start_utc"],
            "race12_original_sha256":p["12"]["source_sha256"],"roster_not_certified":True,
            "historical_moisture_fields":len(got["observations"]),"historical_prestart_credit":0,
            "late_source_prestart_credit":0,"header_digest_negative_rejected":True,
            "postrace_exact_name_recovery_races":valid,"injected_full_index_failure":True,
            "source_http_requests":0,"strict_finality_credit":0,"new_historical_credit":0}
        out=Path("e87-original-proof");out.mkdir(exist_ok=True)
        (out/"report.json").write_text(json.dumps(report,sort_keys=True)+"\n")
        print("E87_ACTUAL_RECOVERY "+json.dumps(report,sort_keys=True))
if __name__=="__main__":main()
