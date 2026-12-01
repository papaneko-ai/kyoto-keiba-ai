"""Reuse verified E96 receipt; verify only handoff pin changed. No source HTTP."""
import subprocess,hashlib,base64,json,os,sys
from pathlib import Path
from diagnostics.impl78_fixed_evidence_integration import archive,member
from diagnostics.impl89_fixed_progress import good_run
BASE="75353f8baf4253190bbb7cdf6f71bb0a910d9daf"
OLD="e3a71dbee061fab57ec489aeaddddf7ea81bd410"
NEW="aead605246ef5df22754cb9d2a198a97e8fae0e9"
P=".github/workflows/kyoto-meeting-handoff.yml"
def show(path):return subprocess.check_output(["git","show",BASE+":"+path])
def main():
    b=show(P);current=Path(P).read_bytes()
    assert b.count(OLD.encode())==1 and current==b.replace(OLD.encode(),NEW.encode())
    paths=subprocess.check_output(["git","ls-tree","-r","--name-only",BASE,".github/workflows"],text=True).splitlines()
    for p in paths:
        if p!=P:assert Path(p).read_bytes()==show(p),p
    assert subprocess.check_output(["git","rev-parse","HEAD"],cwd="handoff-collector",text=True).strip()==NEW
    assert subprocess.check_output(["git","rev-parse","HEAD"],cwd="old-collector",text=True).strip()==OLD
    good_run(46570215485,"6ef2b9ddf26daf0f51d28e9e36a6f8f655e52394")
    raw=archive(15450031322,46570215485,"1aff00496dd0551ef32595e6360fc28f0b978c9c4820461b88a942aef02abeed")
    assert raw
    # Run the unchanged historical signer verifier against the actual new workflow bytes.
    sys.path.insert(0,str(Path("old-collector").resolve()))
    for key in list(sys.modules):
        if key=="diagnostics" or key.startswith("diagnostics."):del sys.modules[key]
    from diagnostics.kyoto_impl30_nextday_adaptation import approved_handoff_signer
    head=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()
    run={"path":P,"head_sha":head,"event":"workflow_dispatch"}
    sha=hashlib.sha1(b"blob "+str(len(current)).encode()+b"\0"+current).hexdigest()
    def api(path):
        assert P in path and head in path,path
        return {"encoding":"base64","content":base64.b64encode(current).decode(),"sha":sha,"path":P}
    assert approved_handoff_signer(run,NEW,OLD,os.environ["GITHUB_REPOSITORY"],api)
    assert not approved_handoff_signer(run,"f"*40,OLD,os.environ["GITHUB_REPOSITORY"],api)
    print("E97_HANDOFF_PIN_ONLY verified; protected workflows unchanged; old reader accepts new exact signer; E96 artifact reused; source HTTP 0")
if __name__=="__main__":main()
