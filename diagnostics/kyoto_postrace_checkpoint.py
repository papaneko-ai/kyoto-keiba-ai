"""Local encrypted checkpoints; never upload plaintext or claim missing observations."""
import argparse,os,re,tempfile
from pathlib import Path
from diagnostics.kyoto_nov15_encrypted_evidence import encrypt_evidence,decrypt_evidence
from diagnostics.kyoto_acquisition_context import require_meeting_day
def versions(root):
    root=Path(root)
    if not root.is_dir() or root.is_symlink():raise ValueError("checkpoint_directory")
    return sorted((p for p in root.iterdir() if re.fullmatch(r"[0-9]{6}",p.name) and p.is_dir() and not p.is_symlink()),key=lambda p:p.name)
def snapshot(raw,root,**identity):
    root=Path(root);rows=versions(root)
    n=int(rows[-1].name)+1 if rows else 1
    if n>64:raise ValueError("checkpoint_bound")
    return encrypt_evidence(raw,root/f"{n:06d}",**identity)
def restore_latest(root,out,**identity):
    root=Path(root);out=Path(out)
    if out.exists() or out.is_symlink():return {"state":"FINAL_ARCHIVE_PRESERVED"}
    for p in reversed(versions(root)):
        try:
            with tempfile.TemporaryDirectory() as tmp:
                decrypt_evidence(p,Path(tmp)/"raw",**identity)
        except (OSError,ValueError,TypeError,KeyError):
            continue
        # Same workflow filesystem. A complete authenticated checkpoint,
        # not a synthetic receipt or an inferred final observation.
        p.rename(out)
        return {"state":"AUTHENTICATED_CHECKPOINT_RESTORED","checkpoint":p.name}
    raise ValueError("no_authenticated_checkpoint")
def main():
    p=argparse.ArgumentParser();p.add_argument("--day",required=True,type=require_meeting_day);p.add_argument("--restore",required=True,type=Path);p.add_argument("--out",required=True,type=Path);a=p.parse_args()
    report=restore_latest(a.restore,a.out,key_hex=os.environ["ARCHIVE_KEY"],repo=os.environ["GITHUB_REPOSITORY"],run_id=os.environ["GITHUB_RUN_ID"],day=a.day)
    print(report["state"])
if __name__=="__main__":main()
