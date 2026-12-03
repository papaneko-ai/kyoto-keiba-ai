"""Same-slot reuse only after authenticated remote original replay.

The archive contains the exact race subtree, input identity and no new
market values. Candidate only: no schema preparation or opt-in mutation.
"""
from dataclasses import asdict
from datetime import datetime,timezone
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import tempfile
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED,BadZipFile
from zlib import error as CompressionError
from diagnostics.kyoto_durable_original_checkpoint import CheckpointError,MAX_ORIGINAL
from diagnostics.kyoto_shared_capture_reservation import valid_claim_key
from diagnostics.kyoto_g06_item_level_recovery import recover_saved_markets,_utc
from diagnostics.kyoto_g06_nested_bundle import _accepted

MAX_FILES=100
MAX_EXPANDED=20_000_000
MANIFEST="identity.json"

def _json(value):
    return json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode("utf8")

def _binding(item):
    return sha256(_json({"spec":asdict(item["race_spec"]),
        "start":item["verified_start_utc"],"active":item["active_runners"],
        "named":item["expected_named_runners"],"primary":item["primary_channel"]})).hexdigest()

def _identity(key,generation):
    if not valid_claim_key(key) or not key.startswith("v3:") or type(generation) is not int or generation<1:
        raise CheckpointError("invalid_durable_market_identity")
    return "market/"+key+"/"+str(generation)

def _safe(name):
    return name!=MANIFEST and _accepted("r01/"+name) and "." not in name.split("/")

def _zip_write(z,name,data):
    info=ZipInfo(name,date_time=(1980,1,1,0,0,0))
    info.compress_type=ZIP_DEFLATED
    z.writestr(info,data)

def _archive(root,item):
    root=Path(root)
    if root.is_symlink() or not root.is_dir():raise CheckpointError("market_source_missing")
    out=BytesIO()
    rows={}
    total=0
    with ZipFile(out,"w",compression=ZIP_DEFLATED) as z:
        for p in sorted(root.rglob("*")):
            if p.is_symlink() or not (p.is_dir() or p.is_file()):
                raise CheckpointError("market_source_unsafe")
            if p.is_dir():continue
            name=p.relative_to(root).as_posix()
            if not _safe(name) or len(rows)>=MAX_FILES or p.stat().st_size>1_500_000:
                raise CheckpointError("market_archive_member_invalid")
            data=p.read_bytes()
            total+=len(data)
            if total>MAX_EXPANDED:raise CheckpointError("market_archive_size")
            rows[name]={"sha256":sha256(data).hexdigest(),"size":len(data)}
            _zip_write(z,name,data)
        if not rows:raise CheckpointError("market_archive_empty")
        _zip_write(z,MANIFEST,_json({"binding":_binding(item),"files":rows}))
    data=out.getvalue()
    if len(data)>MAX_ORIGINAL:raise CheckpointError("market_checkpoint_size")
    return data

def _extract_unchecked(payload,root,item):
    with ZipFile(BytesIO(payload)) as z:
        infos=z.infolist()
        names=[x.filename for x in infos]
        if len(names)>MAX_FILES+1 or len(set(names))!=len(names) or MANIFEST not in names:
            raise CheckpointError("market_archive_inventory")
        if any(x.is_dir() or x.file_size>1_500_000 or
               (x.filename!=MANIFEST and not _safe(x.filename)) for x in infos):
            raise CheckpointError("market_archive_member_invalid")
        if sum(x.file_size for x in infos)>MAX_EXPANDED:raise CheckpointError("market_archive_size")
        manifest=json.loads(z.read(MANIFEST))
        if manifest.get("binding")!=_binding(item) or set(manifest.get("files",{}))!=set(names)-{MANIFEST}:
            raise CheckpointError("market_archive_binding")
        for name,proof in manifest["files"].items():
            data=z.read(name)
            if proof!={"sha256":sha256(data).hexdigest(),"size":len(data)}:
                raise CheckpointError("market_archive_digest")
            p=root/name
            p.parent.mkdir(parents=True,exist_ok=True)
            with p.open("xb") as f:f.write(data)

def _extract(payload,root,item):
    try:
        _extract_unchecked(payload,root,item)
    except CheckpointError:
        raise
    except (BadZipFile,CompressionError,UnicodeError,ValueError,TypeError,KeyError,AttributeError,RuntimeError,NotImplementedError):
        # Authenticated but structurally invalid archives are local to this
        # generation. Do not classify a local filesystem OSError or unknown
        # database result as corrupt remote data.
        raise CheckpointError("market_archive_structure_invalid") from None

def _verify(root,item,now):
    proof=recover_saved_markets(root,race_spec=item["race_spec"],
        active_runners=item["active_runners"],verified_start_utc=item["verified_start_utc"])
    if not proof.get("both_markets_verified") or proof.get("cancellation_conflict"):
        raise CheckpointError("market_archive_replay_incomplete")
    if any(_utc(row["selected"]["captured_at_utc"])>now for row in proof["markets"].values()):
        raise CheckpointError("market_archive_future_observation")
    return proof

class DurableMarketReuse:
    def __init__(self,checkpoint,*,now=lambda:datetime.now(timezone.utc)):
        self.checkpoint=checkpoint
        self.now=now

    def publish(self,root,*,item,key,generation):
        identity=_identity(key,generation)
        _verify(root,item,self.now())
        data=_archive(root,item)
        self.checkpoint.put(identity,data)
        remote=self.checkpoint.restore(identity)
        if remote!=data:raise CheckpointError("market_checkpoint_readback")
        with tempfile.TemporaryDirectory() as tmp:
            stage=Path(tmp)
            _extract(remote,stage,item)
            _verify(stage,item,self.now())
        return sha256(data).hexdigest()

    def restore(self,destination,*,item,key,generation,digest):
        destination=Path(destination)
        if destination.exists() or destination.is_symlink() or not destination.parent.is_dir():
            raise CheckpointError("market_restore_destination")
        if not isinstance(digest,str) or not re.fullmatch("[a-f0-9]{64}",digest):
            raise CheckpointError("market_checkpoint_digest_invalid")
        raw=self.checkpoint.restore(_identity(key,generation))
        if raw is None or sha256(raw).hexdigest()!=digest:
            raise CheckpointError("market_checkpoint_unavailable")
        with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
            stage=Path(tmp)/"verified"
            stage.mkdir()
            _extract(raw,stage,item)
            proof=_verify(stage,item,self.now())
            if destination.exists() or destination.is_symlink():raise CheckpointError("market_restore_collision")
            stage.rename(destination)
        return proof
