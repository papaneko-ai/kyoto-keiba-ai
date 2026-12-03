"""Candidate durable original storage using the existing Turso transport.

New isolated table; preparation is explicit, never called by capture at
import or by construction. No production schema or network activation in
this candidate. Per-original bounds limit SQL payload size. A checkpoint
only exists after manifest publication and authenticated independent restore.
"""
import base64
import hashlib
import json
import os
import re
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

TABLE="__kyoto_ai_original_checkpoint_v1"
CHUNK=256*1024
MAX_ORIGINAL=2*1024*1024
CREATE=f"""CREATE TABLE IF NOT EXISTS {TABLE} (
    checkpoint_id TEXT NOT NULL, object_id TEXT NOT NULL, part_no INTEGER NOT NULL,
    payload TEXT NOT NULL, PRIMARY KEY(checkpoint_id,object_id,part_no))"""
READ=f"SELECT payload FROM {TABLE} WHERE checkpoint_id=? AND object_id=? AND part_no=?"
WRITE=(f"INSERT INTO {TABLE}(checkpoint_id,object_id,part_no,payload) VALUES(?,?,?,?) "
       "ON CONFLICT(checkpoint_id,object_id,part_no) DO NOTHING RETURNING part_no")

def _sha(data):
    return hashlib.sha256(data).hexdigest()

class CheckpointError(ValueError):
    pass

class DurableOriginalCheckpoint:
    def __init__(self, client, key_hex):
        if not isinstance(key_hex,str) or not re.fullmatch(r"[a-fA-F0-9]{64}",key_hex):
            raise CheckpointError("checkpoint_key_invalid")
        self.client=client
        self.cipher=AESGCM(bytes.fromhex(key_hex))

    def prepare_schema(self):
        self.client._single(CREATE)

    @staticmethod
    def _identity(identity):
        if not isinstance(identity,str) or not re.fullmatch(r"[A-Za-z0-9_.:/-]{8,512}",identity):
            raise CheckpointError("checkpoint_identity_invalid")
        aad=b"kyoto-original-checkpoint-v1:"+identity.encode("ascii")
        return _sha(aad),aad

    def _read(self,cid,oid,part):
        rows=self.client._single(READ,cid,oid,part)
        if not rows:return None
        if len(rows)!=1 or len(rows[0])!=1 or not isinstance(rows[0][0],str):
            raise CheckpointError("checkpoint_read_shape")
        return rows[0][0]

    def _write(self,cid,oid,part,payload):
        self.client._single(WRITE,cid,oid,part,payload)

    def restore(self,identity):
        cid,aad=self._identity(identity)
        raw_manifest=self._read(cid,"manifest",-1)
        if raw_manifest is None:return None
        try:
            m=json.loads(raw_manifest)
            if set(m)!={"cipher_sha256","size","parts"}:raise ValueError()
            oid=m["cipher_sha256"]
            size=m["size"];parts=m["parts"]
            if not isinstance(oid,str) or not re.fullmatch(r"[a-f0-9]{64}",oid):raise ValueError()
            if type(size) is not int or not 28<=size<=MAX_ORIGINAL+28:raise ValueError()
            if type(parts) is not int or parts!=(size+CHUNK-1)//CHUNK:raise ValueError()
        except (ValueError,TypeError,KeyError):
            raise CheckpointError("checkpoint_manifest_invalid") from None
        chunks=[]
        for part in range(parts):
            p=self._read(cid,oid,part)
            if p is None:raise CheckpointError("checkpoint_part_missing")
            try:data=base64.b64decode(p,validate=True)
            except (ValueError,TypeError):raise CheckpointError("checkpoint_part_invalid") from None
            if len(data)!=min(CHUNK,size-part*CHUNK):raise CheckpointError("checkpoint_part_size")
            chunks.append(data)
        envelope=b"".join(chunks)
        if len(envelope)!=size or _sha(envelope)!=oid:raise CheckpointError("checkpoint_cipher_digest_mismatch")
        try:return self.cipher.decrypt(envelope[:12],envelope[12:],aad)
        except Exception:raise CheckpointError("checkpoint_authentication_failed") from None

    def put(self,identity,original):
        if type(original) is not bytes or not 0<len(original)<=MAX_ORIGINAL:
            raise CheckpointError("checkpoint_original_size")
        cid,aad=self._identity(identity)
        existing=self.restore(identity)
        if existing is not None:
            if existing!=original:raise CheckpointError("checkpoint_identity_conflict")
            return {"checkpoint_id":cid,"sha256":_sha(original),"restored":True,"reused":True}
        nonce=os.urandom(12)
        envelope=nonce+self.cipher.encrypt(nonce,original,aad)
        oid=_sha(envelope)
        chunks=[envelope[i:i+CHUNK] for i in range(0,len(envelope),CHUNK)]
        for i,part in enumerate(chunks):
            self._write(cid,oid,i,base64.b64encode(part).decode("ascii"))
        # Publish only after the exact ciphertext is independently visible.
        for i,part in enumerate(chunks):
            if self._read(cid,oid,i)!=base64.b64encode(part).decode("ascii"):
                raise CheckpointError("checkpoint_part_readback_mismatch")
        manifest=json.dumps({"cipher_sha256":oid,"size":len(envelope),"parts":len(chunks)},sort_keys=True,separators=(",",":"))
        self._write(cid,"manifest",-1,manifest)
        if self.restore(identity)!=original:
            raise CheckpointError("checkpoint_identity_conflict_or_restore_mismatch")
        return {"checkpoint_id":cid,"sha256":_sha(original),"restored":True,"reused":False}
