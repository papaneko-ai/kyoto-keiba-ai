"""Reopen exact previously authenticated official condition artifacts.
No source site request; old proof identifiers retained independently.
"""
import hashlib,io,json,os,subprocess,tempfile,zipfile
from pathlib import Path
from unittest.mock import patch
from diagnostics.kyoto_nov15_encrypted_evidence import decrypt_evidence
from diagnostics.kyoto_meeting_condition_union import read,combine
from diagnostics.kyoto_meeting_handoff import gather
REPO="papaneko-ai/kyoto-keiba-ai"
SOURCES=[
 ("20261128","cushion",46122176181,15254316668,"ccd922a4843f3651246c1cd8c69c31a57217f7d65287427a83b0e7857b36d271"),
 ("20261129","moisture",46231227851,15298355971,"d56418405594ff9ca771b26b61abdbfbbeab6b25441929f377bd4913bbf8cf3d"),
]
def gh(path):
    return subprocess.check_output(["gh","api",f"repos/{REPO}/{path}"],stderr=subprocess.DEVNULL,timeout=40)
def deny(*a,**kw):raise RuntimeError("source_network_forbidden")
def main():
    key=os.environ["ARCHIVE_KEY"];results=[]
    for day,lane,rid,aid,digest in SOURCES:
        metadata=json.loads(gh(f"actions/artifacts/{aid}"))
        assert metadata["id"]==aid and metadata["workflow_run"]["id"]==rid and metadata["expired"] is False
        blob=gh(f"actions/artifacts/{aid}/zip")
        assert metadata["digest"]=="sha256:"+digest and hashlib.sha256(blob).hexdigest()==digest
        with tempfile.TemporaryDirectory() as tmp,zipfile.ZipFile(io.BytesIO(blob)) as z:
            base=Path(tmp);cipher=base/"cipher";cipher.mkdir();raw=base/"raw"
            files=[i for i in z.infolist() if not i.is_dir()]
            assert len(files)==2 and {Path(i.filename).name for i in files}=={"manifest.json","originals.tar.gz.aesgcm"}
            for i in files:
                assert ".." not in Path(i.filename).parts and 0<i.file_size<=3_500_000
                (cipher/Path(i.filename).name).write_bytes(z.read(i))
            with patch("socket.socket.connect",side_effect=deny),patch("socket.create_connection",side_effect=deny):
                decrypt_evidence(cipher,raw,key_hex=key,repo=REPO,run_id=str(rid),day=day)
                o=read(lane,raw,day)
                union=combine(day,{"day":day,"races":{}},[{"lane":lane,"run_id":rid,"artifact_id":aid,"observation":o,"source_kind":"HISTORICAL_RESEARCH"}])
            assert union["observations"] and all(v==0 for v in union["prestart_counts"].values())
            if lane=="moisture":assert o["source_sha256"]=="ad462a714b8602f1ff504ea8a3f01ff564385c9c2f2adaad06c7371c1eb99a7e" and len(union["observations"])==4
            # Exercise the full changed handoff on the same actual bytes.
            run=json.loads(gh(f"actions/runs/{rid}"))
            def scoped(path):
                if "/actions/artifacts?" in path:return {"total_count":1,"artifacts":[metadata]}
                if path.endswith("/actions/runs/"+str(rid)):return run
                raise ValueError("unexpected scoped endpoint")
            def download(run_id,name,dest):
                import shutil
                assert run_id==rid and name==metadata["name"]
                for member in cipher.iterdir():shutil.copyfile(member,dest/member.name)
            with patch("socket.socket.connect",side_effect=deny),patch("socket.create_connection",side_effect=deny):
                handoff=gather(day,repo=REPO,key=key,api=scoped,download=download)
            assert len(handoff["condition_sources"])==1 and not handoff["archive_errors"],handoff["archive_errors"]
            assert len(handoff["condition_union"]["observations"])==len(union["observations"])
            if lane=="moisture":assert handoff["condition_sources"][0]["source_kind"]=="HISTORICAL_RESEARCH"
            results.append({"day":day,"lane":lane,"run_id":rid,"artifact_id":aid,"archive_sha256":digest,"source_sha256":o["source_sha256"],"observation_count":len(union["observations"])})
    out=Path("generic-condition-proof");out.mkdir()
    (out/"summary.json").write_text(json.dumps({"sources":results,"source_network_requests":0,"full_data_acquisition_certified":False},sort_keys=True)+"\n")
    print("E47_CONDITION_ORIGINAL_PROOF",json.dumps(results,sort_keys=True))
if __name__=="__main__":main()
