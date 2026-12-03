"""Shared transport arbitration on the existing capture-claim table.

The reserved key has its own millisecond clock domain; legacy acquisition
claims remain in seconds. This is a candidate transport primitive, not an
assertion that every production lane is wired to it.
"""
from contextlib import contextmanager
import re
import time
from diagnostics.kyoto_turso_capture_claims import TABLE, TursoClaimUnconfirmed

KEY="v3:official-source:transport"
NOW="CAST((julianday('now')-2440587.5)*86400000 AS INTEGER)"
# Use the database clock for all hosts. A cooldown starts at release.
ACQUIRE=(f"INSERT INTO {TABLE} (claim_key,owner,generation,expires_at,state,receipt_sha256) "
         f"VALUES (?, ?, 1, {NOW}+?, 'LEASED', NULL) "
         "ON CONFLICT(claim_key) DO UPDATE SET owner=excluded.owner, "
         "generation=generation+1, expires_at=excluded.expires_at "
         f"WHERE {TABLE}.state='LEASED' AND {TABLE}.expires_at<={NOW} "
         "RETURNING owner,generation")
RELEASE=(f"UPDATE {TABLE} SET expires_at={NOW}+3000 WHERE claim_key=? AND owner=? "
         f"AND generation=? AND state='LEASED' AND expires_at>{NOW} RETURNING generation")

class SharedTransportBusy(TimeoutError):
    pass

class SharedTransportLease:
    """One request/response operation per context, with a post-release gap.

    A lost runner recovers after the lease TTL. A caller must independently
    bound its entire operation below the TTL; a read timeout alone is not
    such a bound. An ambiguous mutation is never retried blindly.
    """
    def __init__(self, client, owner, *, clock=time.monotonic, sleep=time.sleep):
        if not isinstance(owner,str) or not re.fullmatch(r"[A-Za-z0-9_-]{5,100}",owner):
            raise ValueError("invalid_transport_owner")
        self.client=client
        self.owner=owner
        self.clock=clock
        self.sleep=sleep

    def acquire(self, *, wait_seconds=30, lease_seconds=180):
        if not 0<=wait_seconds<=120 or type(lease_seconds) is not int or not 60<=lease_seconds<=1800:
            raise ValueError("invalid_transport_budget")
        deadline=self.clock()+wait_seconds
        while True:
            started=self.clock()
            rows=self.client._single(ACQUIRE,KEY,self.owner,lease_seconds*1000)
            if rows:
                if len(rows)!=1 or len(rows[0])!=2 or rows[0][0]!=self.owner:
                    raise TursoClaimUnconfirmed("transport_owner_unconfirmed")
                generation=int(rows[0][1])
                if generation<1 or self.clock()-started>=lease_seconds-30:
                    raise TursoClaimUnconfirmed("transport_grant_stale")
                return generation
            remaining=deadline-self.clock()
            if remaining<=0:
                raise SharedTransportBusy("shared_transport_wait_exhausted")
            self.sleep(min(0.5,remaining))

    def release(self,generation):
        if type(generation) is not int or generation<1:
            raise ValueError("invalid_transport_generation")
        rows=self.client._single(RELEASE,KEY,self.owner,generation)
        if rows!=[[str(generation)]]:
            raise TursoClaimUnconfirmed("transport_release_fence_rejected")

    @contextmanager
    def request(self, **kwargs):
        generation=self.acquire(**kwargs)
        try:
            yield generation
        except BaseException as primary:
            try:
                self.release(generation)
            except Exception as release_error:
                # Preserve official refusal or original transport failure.
                primary.add_note("transport_release_unconfirmed:"+type(release_error).__name__)
            raise
        else:
            self.release(generation)
