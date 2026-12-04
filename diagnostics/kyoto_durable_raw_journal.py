"""Optional original-by-original durability; never blocks source on failure.

Uses the existing checkpoint table. An index intent precedes each immutable
encrypted object, so a new runner can discover both complete and interrupted
records using only the original run/attempt/day identity. No production schema
creation, local deletion, success certification, or JRA requests here.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from hashlib import sha256
import json
from pathlib import Path
import re
import time
import zlib
from diagnostics.kyoto_durable_original_checkpoint import TABLE,CheckpointError,MAX_ORIGINAL
from diagnostics.kyoto_shared_transport_opener import _OperationTimer

_ACTIVE=ContextVar("kyoto_raw_journal",default=None)
MAX_ENTRIES=600
MAX_RAW=1_500_000
MAX_METADATA=64_000
INDEX=f"SELECT COALESCE(json_group_array(payload),'[]') FROM {TABLE} WHERE checkpoint_id=? AND part_no=-2"

def _canonical(value):
    return json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode("utf8")

def _name(value):
    if (not isinstance(value,str) or not re.fullmatch(r"[A-Za-z0-9_./-]{1,180}",value)
        or any(p in ("",".","..") for p in value.split("/"))
        or not value.endswith(".html")):
        raise CheckpointError("raw_journal_path_invalid")
    return value

@contextmanager
def journal_scope(journal):
    token=_ACTIVE.set(journal)
    try:yield
    finally:_ACTIVE.reset(token)

def preserve_saved_original(path,raw,receipt):
    journal=_ACTIVE.get()
    if journal is not None:journal.record(path,raw,receipt)

class RawOriginalJournal:
    def __init__(self,checkpoint,root,identity,*,deadline=None,clock=time.monotonic,operation_seconds=5,total_seconds=45):
        if not re.fullmatch(r"raw/[0-9]{8}/[0-9]+/[0-9]+/(pc|sp|auxiliary)",identity):
            raise CheckpointError("raw_journal_identity")
        self.checkpoint=checkpoint
        self.root=Path(root).absolute()
        self.identity=identity
        self.cid=sha256(("kyoto-raw-index-v1:"+identity).encode()).hexdigest()
        self.deadline=deadline
        self.clock=clock
        self.operation_seconds=operation_seconds
        self.total_seconds=total_seconds
        self.spent_seconds=0.0
        self.attempted=0
        self.confirmed=0
        self.errors={}
    def _object(self,name):
        return self.identity+"/"+sha256(name.encode()).hexdigest()
    def _error(self,exc):
        name=type(exc).__name__
        self.errors[name]=self.errors.get(name,0)+1
    def record(self,path,raw,receipt):
        # Best effort does not veto acquisition of the next independent item.
        self.attempted+=1
        began=self.clock()
        try:
            if self.attempted>MAX_ENTRIES:raise CheckpointError("raw_journal_entry_limit")
            name=_name(Path(path).absolute().relative_to(self.root).as_posix())
            if (type(raw) is not bytes or not 0<len(raw)<=MAX_RAW or
                receipt.get("sha256")!=sha256(raw).hexdigest() or receipt.get("bytes")!=len(raw)):
                raise CheckpointError("raw_journal_original_binding")
            meta=_canonical({"path":name,"receipt":{k:v for k,v in receipt.items() if k!="raw"}})
            if len(meta)>MAX_METADATA:raise CheckpointError("raw_journal_metadata_limit")
            payload=zlib.compress(len(meta).to_bytes(4,"big")+meta+raw,6)
            if len(payload)>MAX_ORIGINAL:raise CheckpointError("raw_journal_object_limit")
            timer=None
            try:
                if self.operation_seconds is not None:
                    seconds=self.operation_seconds
                    if self.total_seconds is not None:seconds=min(seconds,self.total_seconds-self.spent_seconds)
                    if self.deadline is not None:seconds=min(seconds,self.deadline()-self.clock())
                    if seconds<=0:raise TimeoutError("raw_journal_deadline")
                    timer=_OperationTimer(seconds);timer.start()
                self.checkpoint._write(self.cid,sha256(name.encode()).hexdigest(),-2,name)
                result=self.checkpoint.put(self._object(name),payload)
                if not result["restored"]:raise CheckpointError("raw_journal_unconfirmed")
                self.confirmed+=1
            finally:
                if timer is not None:timer.stop()
        except Exception as exc:self._error(exc)
        finally:self.spent_seconds+=max(0,self.clock()-began)
    def report(self):
        return {"schema":"kyoto_raw_journal.v1","identity":self.identity,"attempted":self.attempted,
            "confirmed":self.confirmed,"seconds":round(self.spent_seconds,3),"errors":dict(sorted(self.errors.items())),
            "full_batch_verified":False}
    def recover(self,destination):
        root=Path(destination)
        if root.exists() or root.is_symlink() or not root.parent.is_dir():
            raise CheckpointError("raw_journal_destination")
        rows=self.checkpoint.client._single(INDEX,self.cid)
        if len(rows)!=1 or len(rows[0])!=1:raise CheckpointError("raw_journal_index_shape")
        names=json.loads(rows[0][0])
        if not isinstance(names,list) or len(names)>MAX_ENTRIES:
            raise CheckpointError("raw_journal_index_invalid")
        # A malformed entry cannot suppress independent valid originals.
        # Invalid index values are never used as filesystem paths, object
        # identities, or output keys. Preserve their positions for diagnosis.
        valid=set();index_issues=[]
        for position,value in enumerate(names):
            try:name=_name(value)
            except (CheckpointError,TypeError,ValueError):
                index_issues.append({"position":position,"state":"INVALID_INDEX_ENTRY"})
                continue
            if name in valid:
                index_issues.append({"position":position,"state":"DUPLICATE_INDEX_ENTRY"})
                continue
            valid.add(name)
        names=sorted(valid)
        root.mkdir()
        outcomes={}
        for name in names:
            try:
                payload=self.checkpoint.restore(self._object(name))
                if payload is None:raise CheckpointError("raw_journal_incomplete")
                decoder=zlib.decompressobj()
                data=decoder.decompress(payload,MAX_RAW+MAX_METADATA+5)
                if (not decoder.eof or decoder.unused_data or decoder.unconsumed_tail
                    or len(data)<5 or len(data)>MAX_RAW+MAX_METADATA+4):
                    raise CheckpointError("raw_journal_compression_invalid")
                size=int.from_bytes(data[:4],"big")
                if not 0<size<=MAX_METADATA or 4+size>=len(data):raise CheckpointError("raw_journal_metadata_size")
                meta=json.loads(data[4:4+size]);raw=data[4+size:]
                receipt=meta["receipt"]
                if (meta["path"]!=name or not 0<len(raw)<=MAX_RAW or
                    receipt.get("sha256")!=sha256(raw).hexdigest() or receipt.get("bytes")!=len(raw)):
                    raise CheckpointError("raw_journal_restored_binding")
                path=root/name
                path.parent.mkdir(parents=True,exist_ok=True)
                with path.open("xb") as f:f.write(raw)
                with path.with_suffix(path.suffix+".source.json").open("xb") as f:f.write(_canonical(receipt))
                outcomes[name]="RESTORED_BYTES_ONLY"
            except Exception as exc:outcomes[name]="UNCONFIRMED:"+type(exc).__name__
        return {"identity":self.identity,"files":outcomes,"index_issues":index_issues,"restored":sum(v=="RESTORED_BYTES_ONLY" for v in outcomes.values()),
            "full_batch_verified":False,"prediction_ready":False}
