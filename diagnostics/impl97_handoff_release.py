"""Reuse E96 and verify exact P1 collection/handoff pin-only deployment. No source HTTP."""
import subprocess,hashlib,base64,json,os,sys
from pathlib import Path
from diagnostics.impl78_fixed_evidence_integration import archive,member
from diagnostics.impl89_fixed_progress import good_run
BASE="bf7295cc9a61ae14f330607a58ceb368bae73881"
RELEASE_BASE="29dabe969254ab28132351156f40a37556f093b3"
RECOVERY_SOURCE="4d5eb3d044e26c0c615b3417ad1d01255d45c39c"
PRIOR_CLAIM_BASE="da6192fd2fbcd5701ee644532e05fd967c84dcfd"
COMPLEMENT_BASE="c8ef1cca52f7a5c3445638a54cde8b4abe9b1122"
HYBRID_BASE="b863c6f5ccc771a08f7d99a5e140665b49685993"
PREVIOUS_BASE="bba2df84838b6f7c5cebe35fc0d3068b53da6427"
HISTORICAL_BASE="75353f8baf4253190bbb7cdf6f71bb0a910d9daf"
HISTORICAL_SOURCE="e3a71dbee061fab57ec489aeaddddf7ea81bd410"
PRIOR_SOURCE="02c80585434db08fb55c5d00678cebe6c019411b"
HISTORICAL_HANDOFF="aead605246ef5df22754cb9d2a198a97e8fae0e9"
PRIOR_HANDOFF="5be3941a6d418aa31bee134e1303c4f7e34ba9aa"
OLD="4b314be289051e9682bb8cdc88b9d67448fc4ab4"
CLAIM_SOURCE="c0c8a5a9935b5317835a170c2814b8ea76ef035a"
DURABLE_SOURCE="993dfc184fd0fe9a625cad4b214b97357acd8407"
CONNECTION_SOURCE="a2f765ce83c238558111bba94eea72e0fe232c46"
HYBRID_HANDOFF="015ab702b6e142bd14f95c31d4c9f79b7c128710"
OLD_POSTRACE="13c5eeb532b28e2c5f6a590d456196501e7b6720"
NEW_POSTRACE="4a1bbad63efa3b44a2736d73ea70d871e3c3a5ca"
NEW="3a769fb632ecfb6b2428bcfa30b56b3f506a142a"
P=".github/workflows/kyoto-meeting-handoff.yml"
def show(path,ref=BASE):return subprocess.check_output(["git","show",ref+":"+path])
def main():
    b=show(P);current=Path(P).read_bytes()
    old=show(P,HISTORICAL_BASE)
    previous=show(P,PREVIOUS_BASE)
    assert old.count(HISTORICAL_SOURCE.encode())==1 and previous==old.replace(HISTORICAL_SOURCE.encode(),HISTORICAL_HANDOFF.encode())
    hybrid=show(P,HYBRID_BASE)
    assert previous.count(HISTORICAL_HANDOFF.encode())==1 and hybrid==previous.replace(HISTORICAL_HANDOFF.encode(),PRIOR_HANDOFF.encode())
    assert hybrid.count(PRIOR_HANDOFF.encode())==1 and show(P,COMPLEMENT_BASE)==hybrid.replace(PRIOR_HANDOFF.encode(),HYBRID_HANDOFF.encode())
    complement=show(P,COMPLEMENT_BASE)
    assert complement.count(HYBRID_HANDOFF.encode())==1 and b==complement.replace(HYBRID_HANDOFF.encode(),NEW.encode())
    assert current==b==show(P,PRIOR_CLAIM_BASE)
    paths=subprocess.check_output(["git","ls-tree","-r","--name-only",BASE,".github/workflows"],text=True).splitlines()
    for p in paths:
        expected=show(p)
        if p in (".github/workflows/kyoto-meeting-source.yml",".github/workflows/impl47-meeting-reservation-proof.yml",".github/workflows/impl97-handoff-release.yml"):
            assert DURABLE_SOURCE.encode() in expected
            expected=expected.replace(DURABLE_SOURCE.encode(),CONNECTION_SOURCE.encode())
        if p==".github/workflows/kyoto-meeting-source.yml":
            for old,new in [["      - name: Capture independently observed PC sources\n        id: capture\n","      - name: Capture independently observed PC sources\n        id: capture\n        env:\n          KYOTO_SHARED_TRANSPORT_ACTIVATE: ${{ vars.KYOTO_SHARED_TRANSPORT_ACTIVATE || 'NO' }}\n          KYOTO_DURABLE_MARKET_ACTIVATE: ${{ vars.KYOTO_DURABLE_MARKET_ACTIVATE || 'NO' }}\n          KYOTO_DURABLE_ORIGINAL_ACTIVATE: ${{ vars.KYOTO_DURABLE_ORIGINAL_ACTIVATE || 'NO' }}\n"],["      - name: Capture independently observed SP sources\n        id: capture\n","      - name: Capture independently observed SP sources\n        id: capture\n        env:\n          KYOTO_SHARED_TRANSPORT_ACTIVATE: ${{ vars.KYOTO_SHARED_TRANSPORT_ACTIVATE || 'NO' }}\n          KYOTO_SHARED_CLAIM_TARGET: 'PRODUCTION'\n          KYOTO_SHARED_CLAIM_PRODUCTION_APPROVED: ${{ vars.KYOTO_SHARED_CLAIM_PRODUCTION_APPROVED || 'NO' }}\n          KYOTO_SHARED_CLAIM_APPROVED_PRODUCTION_HOST: ${{ vars.KYOTO_SHARED_CLAIM_APPROVED_PRODUCTION_HOST }}\n          KYOTO_SHARED_CLAIM_TURSO_URL: ${{ vars.KYOTO_SHARED_CLAIM_TURSO_URL }}\n          KYOTO_SHARED_CLAIM_TURSO_TOKEN: ${{ secrets.KYOTO_SHARED_CLAIM_TURSO_TOKEN }}\n"],["      - name: Capture auxiliary independently of other data families\n","      - name: Capture auxiliary independently of other data families\n        env:\n          KYOTO_SHARED_TRANSPORT_ACTIVATE: ${{ vars.KYOTO_SHARED_TRANSPORT_ACTIVATE || 'NO' }}\n          KYOTO_SHARED_CLAIM_TARGET: 'PRODUCTION'\n          KYOTO_SHARED_CLAIM_PRODUCTION_APPROVED: ${{ vars.KYOTO_SHARED_CLAIM_PRODUCTION_APPROVED || 'NO' }}\n          KYOTO_SHARED_CLAIM_APPROVED_PRODUCTION_HOST: ${{ vars.KYOTO_SHARED_CLAIM_APPROVED_PRODUCTION_HOST }}\n          KYOTO_SHARED_CLAIM_TURSO_URL: ${{ vars.KYOTO_SHARED_CLAIM_TURSO_URL }}\n          KYOTO_SHARED_CLAIM_TURSO_TOKEN: ${{ secrets.KYOTO_SHARED_CLAIM_TURSO_TOKEN }}\n"]]:
                assert expected.count(old.encode())==1
                expected=expected.replace(old.encode(),new.encode())
        if p==".github/workflows/impl97-handoff-release.yml":
            old="      - run: python -m diagnostics.impl97_handoff_release\n"
            new="      - run: python -m diagnostics.impl97_handoff_release\n      - name: Read-only readiness of the already approved production coordinator\n        if: github.event_name == 'push' && github.ref == 'refs/heads/main'\n        timeout-minutes: 2\n        working-directory: old-collector\n        env:\n          KYOTO_SHARED_CLAIM_ACTIVATE: ${{ vars.KYOTO_SHARED_CLAIM_ACTIVATE || 'NO' }}\n          KYOTO_SHARED_TRANSPORT_ACTIVATE: ${{ vars.KYOTO_SHARED_TRANSPORT_ACTIVATE || 'NO' }}\n          KYOTO_SHARED_CLAIM_TARGET: 'PRODUCTION'\n          KYOTO_SHARED_CLAIM_PRODUCTION_APPROVED: ${{ vars.KYOTO_SHARED_CLAIM_PRODUCTION_APPROVED || 'NO' }}\n          KYOTO_SHARED_CLAIM_APPROVED_PRODUCTION_HOST: ${{ vars.KYOTO_SHARED_CLAIM_APPROVED_PRODUCTION_HOST }}\n          KYOTO_SHARED_CLAIM_TURSO_URL: ${{ vars.KYOTO_SHARED_CLAIM_TURSO_URL }}\n          KYOTO_SHARED_CLAIM_TURSO_TOKEN: ${{ secrets.KYOTO_SHARED_CLAIM_TURSO_TOKEN }}\n          KYOTO_DURABLE_MARKET_ACTIVATE: ${{ vars.KYOTO_DURABLE_MARKET_ACTIVATE || 'NO' }}\n          KYOTO_DURABLE_ORIGINAL_ACTIVATE: ${{ vars.KYOTO_DURABLE_ORIGINAL_ACTIVATE || 'NO' }}\n        run: python -m diagnostics.kyoto_p1_coordinator_readiness\n"
            assert expected.count(old.encode())==1
            expected=expected.replace(old.encode(),new.encode())
        # Independently preserve the entire preceding approved release.
        assert expected==show(p,RELEASE_BASE),p
        if p in (".github/workflows/kyoto-meeting-source.yml",".github/workflows/impl47-meeting-reservation-proof.yml",".github/workflows/impl97-handoff-release.yml"):
            expected=expected.replace(CONNECTION_SOURCE.encode(),RECOVERY_SOURCE.encode())
        if p==".github/workflows/kyoto-meeting-source.yml":
            for title in ("Capture independently observed SP sources","Capture auxiliary independently of other data families"):
                start=expected.index(("      - name: "+title+"\n").encode())
                marker=b"          KYOTO_SHARED_TRANSPORT_ACTIVATE:"
                pos=expected.index(marker,start)
                end=expected.index(b"\n",pos)+1
                expected=expected[:end]+b"          KYOTO_DURABLE_ORIGINAL_ACTIVATE: \x24{{ vars.KYOTO_DURABLE_ORIGINAL_ACTIVATE || 'NO' }}\n"+expected[end:]
        assert Path(p).read_bytes()==expected,p
    assert sorted(paths)==sorted(subprocess.check_output(["git","ls-tree","-r","--name-only","HEAD",".github/workflows"],text=True).splitlines())
    good_run(47040929828,PRIOR_SOURCE)
    good_run(47041079132,PRIOR_HANDOFF)
    good_run(47044161564,OLD)
    good_run(47044209373,HYBRID_HANDOFF)
    good_run(47045258539,NEW_POSTRACE)
    good_run(47045358891,NEW)
    good_run(47046711785,CLAIM_SOURCE)
    good_run(47051175278,DURABLE_SOURCE)
    good_run(47061301696,CONNECTION_SOURCE)
    good_run(47244351714,RECOVERY_SOURCE)
    assert subprocess.check_output(["git","rev-parse","HEAD"],cwd="handoff-collector",text=True).strip()==NEW
    assert subprocess.check_output(["git","rev-parse","HEAD"],cwd="old-collector",text=True).strip()==RECOVERY_SOURCE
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
    assert approved_handoff_signer(run,NEW,RECOVERY_SOURCE,os.environ["GITHUB_REPOSITORY"],api)
    assert not approved_handoff_signer(run,"f"*40,RECOVERY_SOURCE,os.environ["GITHUB_REPOSITORY"],api)
    print("P1_CONNECTION_SCOPE verified; protected workflow bytes unchanged outside exact pins, capture opt-ins and main read-only proof; collector accepts exact signer; E96 artifact reused; source HTTP 0")
if __name__=="__main__":main()
