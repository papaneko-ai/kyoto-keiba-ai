"""AES-GCM encrypted JRA originals, safe for public GitHub Actions artifacts.

Secret is provided only at runtime. Neither key nor plaintext gets committed.
This is not source authenticity; original claims remain separately audited.
"""
from __future__ import annotations
import hashlib,io,json,re,secrets,tarfile,os,tempfile,shutil
from pathlib import Path
from diagnostics.kyoto_acquisition_context import valid_meeting_day
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

DAY=os.environ.get("KYOTO_TARGET_DAY","20261115")
if not valid_meeting_day(DAY):
    raise ValueError("race_day_invalid")

FILES={"observer_partial_receipt.json","source_verification.json","sp_discovery_receipt.json","official_sp_discovery_1.html","official_sp_discovery_2.html","official_sp_discovery_3.html","official_sp_discovery_4.html","official_sp_discovery_5.html","official_sp_discovery_6.html","official_selection.html","official_meeting.html","official_racecard.html","official_odds_menu.html","official_odds_navigation_1.html","official_odds_navigation_2.html","official_quinella_odds.html","official_bracket_quinella_odds.html","observed_race_links.json","official_sp_navigation.html","official_sp_racecard.html","official_sp_odds_menu.html","official_sp_odds_navigation_1.html","official_sp_odds_navigation_2.html","official_sp_quinella_odds.html","official_sp_bracket_quinella_odds.html","sp_receipt.json","pc_sp_comparison.json","receipt.json"}
FILES.add("official_pc_navigation_home.html")
FILES.add("archive_pre_salvage_receipt.json")
# Explicit G03 1R-12R archive allowlist; arbitrary source filenames stay forbidden.
FILES |= {"g03_official_meeting.html","g03_g03_receipt.json","g03_receipt.json"}
FILES |= {f"g03_official_racecard_{n:02d}.html" for n in range(1,13)}
# Isolated official SP originals from all independently observed Kyoto races.
# Keep the fixed allowlist: an unknown or nested filename is still rejected.
SP_RACE_FILES = {
    "official_sp_racecard.html", "sp_receipt.json", "official_sp_odds_menu.html",
    "official_sp_odds_navigation_1.html", "official_sp_odds_navigation_2.html",
    "official_sp_quinella_odds.html", "official_sp_bracket_quinella_odds.html",
}
FILES.add("sp_all12_receipt.json")
FILES |= {f"r{race:02d}_{filename}" for race in range(1, 13)
          for filename in SP_RACE_FILES}
# G04 allowlisted 12R x 18H original and parsed prior-form evidence.
FILES.add("g04_receipt.json")
# G05 archived race conditions and per-horse body weight/unknown workout evidence.
FILES.add("g05_receipt.json")
# Previously verified exact flat final-market archive members.
FILES |= {f"r{race:02d}_final_{name}" for race in range(1,13) for name in (
    "result_seed.html","odds_menu.html","odds_navigation_1.html","odds_navigation_2.html",
    "quinella.html","bracket_quinella.html","receipt.json")}
# Previously verified official condition fragments; preserve exact names.
FILES |= {"g05_official_cushion_fragment.html","g05_official_moisture_fragment.html"}
# C10 structured auxiliary availability proof; no arbitrary new filenames.
FILES.add("c10_auxiliary_coverage_receipt.json")
# C11 fixed-name per-race/horse/market source digest/UTC evidence receipt.
FILES.add("c11_per_family_source_proof.json")
# Exact applied Sunday policy evidence; never store key or raw exception.
FILES.add("nextday_applied_policy.json")
FILES.add("g06_source_bundle.tar.gz")
# Exact postrace source-only collection members; never permit arbitrary filenames.
FILES |= {"results_menu.html","results_meeting.html","payout_menu.html","payout_meeting.html",
          "postrace_input_proof.json","postrace_seed.html","postrace_revision_history.json",
          "postrace_results_seed.html","postrace_payout_seed.html"}
FILES |= {f"r{race:02d}_result.html" for race in range(1,13)}
FILES |= {"g05_official_kyoto_track.html","g05_track_receipt.json"}
FILES |= {f"g04_profile_r{race:02d}_h{horse:02d}.html"
          for race in range(1,13) for horse in range(1,19)}
FILES |= {f"g04_profile_r{race:02d}_h{horse:02d}_parsed.json"
          for race in range(1,13) for horse in range(1,19)}
class EvidenceCryptoRejected(ValueError):pass

def _file_cap(name):
    return 75_000_000 if name=="g06_source_bundle.tar.gz" else 1_500_000

def _key(s):
    if type(s) is not str or not re.fullmatch(r"[0-9a-fA-F]{64}",s):
        raise EvidenceCryptoRejected("AES256_SECRET_REQUIRED")
    return bytes.fromhex(s)

def _context_day(day):
    chosen=DAY if day is None else day
    if not valid_meeting_day(chosen):raise EvidenceCryptoRejected("race_day_invalid")
    return chosen

def _aad(repo,run_id,day=None):
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+",repo) or not str(run_id).isdigit():
        raise EvidenceCryptoRejected("repo_or_run_invalid")
    return (repo+"|"+str(run_id)+"|"+_context_day(day)).encode("ascii")

def encrypt_evidence(source,out,*,key_hex,repo,run_id,day=None):
    day=_context_day(day)
    key=_key(key_hex);aad=_aad(repo,run_id,day)
    src=Path(source);out=Path(out)
    if not src.is_dir() or src.is_symlink() or out.exists() or not out.parent.is_dir():
        raise EvidenceCryptoRejected("unsafe_source_or_destination")
    files=list(src.iterdir())
    if (not files or "receipt.json" not in {p.name for p in files}
        or any(p.is_symlink() or not p.is_file() or p.name not in FILES
               or p.stat().st_size>_file_cap(p.name) for p in files)):
        raise EvidenceCryptoRejected("unexpected_original_file")
    payload=io.BytesIO()
    with tarfile.open(fileobj=payload,mode="w:gz") as archive:
        for p in sorted(files):
            data=p.read_bytes()
            item=tarfile.TarInfo(p.name)
            item.size=len(data)
            archive.addfile(item,io.BytesIO(data))
    nonce=secrets.token_bytes(12)
    sealed=AESGCM(key).encrypt(nonce,payload.getvalue(),aad)
    manifest={"schema":"kyoto_nov15_encrypted_artifact.v1",
              "repo":repo,"run_id":str(run_id),"day":day,
              "nonce_hex":nonce.hex(),"ciphertext_sha256":hashlib.sha256(sealed).hexdigest(),
              "file_names":sorted(p.name for p in files),
              "encryption":"AES-256-GCM","plaintext_uploaded":False}
    # Publish both ciphertext and manifest atomically: an interruption must
    # not expose a half-formed final artifact directory.
    staging=Path(tempfile.mkdtemp(prefix=".encrypted_staging_",dir=out.parent))
    try:
        (staging/"originals.tar.gz.aesgcm").write_bytes(sealed)
        (staging/"manifest.json").write_text(
            json.dumps(manifest,sort_keys=True,indent=2)+"\n",encoding="utf8")
        staging.rename(out)
    finally:
        if staging.exists():
            shutil.rmtree(staging)
    return {"manifest":manifest,"encrypted_only":True}

def decrypt_evidence(source,out,*,key_hex,repo,run_id,day=None):
    day=_context_day(day)
    key=_key(key_hex);aad=_aad(repo,run_id,day)
    src=Path(source);out=Path(out)
    if not src.is_dir() or src.is_symlink() or out.exists() or not out.parent.is_dir():
        raise EvidenceCryptoRejected("unsafe_encrypted_source_or_destination")
    try:
        m=json.loads((src/"manifest.json").read_text(encoding="utf8"))
        sealed=(src/"originals.tar.gz.aesgcm").read_bytes()
    except (OSError,ValueError,UnicodeError) as exc:
        raise EvidenceCryptoRejected("encrypted_artifact_missing") from exc
    if (m.get("schema")!="kyoto_nov15_encrypted_artifact.v1"
        or m.get("repo")!=repo or m.get("run_id")!=str(run_id)
        or m.get("day")!=day or m.get("encryption")!="AES-256-GCM"
        or m.get("plaintext_uploaded") is not False
        or not isinstance(m.get("file_names"),list)
        or not set(m["file_names"])<=FILES
        or "receipt.json" not in m["file_names"]
        or not re.fullmatch(r"[0-9a-f]{24}",str(m.get("nonce_hex")))
        or hashlib.sha256(sealed).hexdigest()!=m.get("ciphertext_sha256")):
        raise EvidenceCryptoRejected("manifest_inconsistent_or_tampered")
    try: plaintext=AESGCM(key).decrypt(bytes.fromhex(m["nonce_hex"]),sealed,aad)
    except Exception as exc: raise EvidenceCryptoRejected("authentication_tag_failed") from exc
    contents={}
    try:
        with tarfile.open(fileobj=io.BytesIO(plaintext),mode="r:gz") as archive:
            members=archive.getmembers()
            if (len(members)!=len(m["file_names"]) or
                sorted(x.name for x in members)!=sorted(m["file_names"])):
                raise EvidenceCryptoRejected("archive_member_mismatch")
            for x in members:
                if not x.isfile() or x.name not in FILES or x.size>_file_cap(x.name):
                    raise EvidenceCryptoRejected("unsafe_archive_member")
                contents[x.name]=archive.extractfile(x).read()
    except (tarfile.TarError,OSError) as exc:
        raise EvidenceCryptoRejected("archive_invalid") from exc
    out.mkdir()
    for name,data in contents.items():
        (out/name).write_bytes(data)
    return {"files":sorted(contents),"source_run_id":str(run_id),
            "authentication_tag_verified":True,"independent_JRA_provenance_verified":False}

def main(argv=None):
    import argparse,os
    p=argparse.ArgumentParser()
    p.add_argument("--decrypt",action="store_true",required=True)
    p.add_argument("--source",required=True)
    p.add_argument("--destination",required=True)
    p.add_argument("--source-run-id",required=True)
    args=p.parse_args(argv)
    report=decrypt_evidence(
        args.source,args.destination,
        key_hex=os.environ.get("ARCHIVE_KEY",""),
        repo=os.environ.get("GITHUB_REPOSITORY",""),
        run_id=args.source_run_id)
    # Never print source bytes, secret or URL query.
    print("NOV15_OBSERVED_ORIGINALS_AUTHENTICATED_ENCRYPTION=TRUE")
    print("NOV15_OFFICIAL_PROVENANCE_STILL_UNVERIFIED=TRUE")
    return report

if __name__=="__main__":
    main()
