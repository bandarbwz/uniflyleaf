"""Private per-acceptance numerical features. Current source admission always runs first."""

from contextlib import closing
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import stat

import numpy as np


WIDTH = 384
MAX_ROWS = 4096


class PublishedSourceVectors:
    def __init__(self, state: Path, instance: str):
        info = state.lstat()
        if (state.resolve() != state or not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid()
                or stat.S_IMODE(info.st_mode) != 0o700 or len(instance) != 64
                or any(c not in "0123456789abcdef" for c in instance)):
            raise ValueError("A verified private acceptance instance is required.")
        self.instance = instance
        self.path = state / ("source-vectors-" + instance + ".sqlite")
        fd = os.open(self.path, os.O_CREAT | os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
        try:
            info = os.fstat(fd)
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_nlink != 1
                    or stat.S_IMODE(info.st_mode) != 0o600):
                raise ValueError("Unsafe numerical feature file.")
        finally:
            os.close(fd)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("create table if not exists features (key blob primary key, vector blob not null, checksum blob not null) without rowid")

    def vectors(self, tenant, passages, model_digest, encode):
        # Dynamic quantization can depend on the other inputs in a batch. Bind the
        # complete original batch and order so a cache hit is numerically identical.
        results = []
        with closing(sqlite3.connect(self.path)) as db:
            for start in range(0, len(passages), 8):
                group = passages[start:start + 8]
                binding = ["owner-batch-v2", self.instance, tenant, model_digest, group]
                key = sha256(json.dumps(binding, separators=(",", ":"), ensure_ascii=False).encode()).digest()
                row = db.execute("select vector,checksum from features where key=?", (key,)).fetchone()
                shape = (len(group), WIDTH)
                if row is not None:
                    raw, checksum = row
                    if len(raw) == shape[0] * WIDTH * 8 and sha256(key + raw).digest() == checksum:
                        batch = np.frombuffer(raw, dtype="<f8").reshape(shape)
                        if np.isfinite(batch).all():
                            results.append(batch)
                            continue
                batch = np.asarray(encode([text for _, text in group]), dtype="<f8")
                if batch.shape != shape or not np.isfinite(batch).all():
                    raise ValueError("Invalid source embeddings.")
                results.append(batch)
                raw = batch.tobytes()
                # Rendering a second request concurrently may compute the same immutable group.
                with db:
                    db.execute("begin immediate")
                    if db.execute("select count(*) from features").fetchone()[0] < MAX_ROWS:
                        db.execute("insert or replace into features values (?,?,?)",
                                   (key, raw, sha256(key + raw).digest()))
        return np.concatenate(results)


class HostedPublishedVectors:
    """Cross-restart numerical cache, scoped by current database authorization."""

    _MAX_PAYLOAD = 4_500_000
    _MAX_ROWS = 1280

    def __init__(self, store, scope_guard, worker):
        self.store, self.guard, self.worker = store, scope_guard, worker

    def vectors(self, tenant, passages, model_digest, encode):
        import base64
        import binascii
        import zlib
        from university_api.pilot_access import PilotError
        from university_api.private_chats import AccountError

        if tenant != self.store.university or not 1 <= len(passages) <= self._MAX_ROWS:
            return encode(passages)
        material = ["hosted-vectors-v1", tenant, self.guard, model_digest, passages]
        key = sha256(json.dumps(material, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
        expected = len(passages) * WIDTH * 8
        args = {"p_worker": self.worker, "p_guard": self.guard, "p_key": key}
        cached = None
        try:
            reply = self.store.rpc("pilot_hosted_source_cache", tenant, **args, p_payload=None)
            cached = reply.get("payload")
        except (PilotError, AccountError):
            # An absent/unavailable cache is never a source-authorization decision.
            return encode(passages)
        if isinstance(cached, str) and 80 <= len(cached) <= self._MAX_PAYLOAD:
            try:
                packed = base64.b64decode(cached, validate=True)
                inflater = zlib.decompressobj()
                raw = inflater.decompress(packed[32:], expected+1)
                if (len(raw) == expected and inflater.eof and not inflater.unused_data
                        and sha256(key.encode()+raw).digest() == packed[:32]):
                    matrix = np.frombuffer(raw, dtype="<f8").reshape(len(passages), WIDTH)
                    if np.isfinite(matrix).all():
                        return matrix
            except (ValueError, binascii.Error, zlib.error):
                pass
        matrix = np.asarray(encode(passages), dtype="<f8")
        if matrix.shape != (len(passages), WIDTH) or not np.isfinite(matrix).all():
            raise ValueError("Invalid hosted source vectors.")
        raw = matrix.tobytes()
        packed = base64.b64encode(sha256(key.encode()+raw).digest() + zlib.compress(raw, level=1)).decode("ascii")
        if len(packed) <= self._MAX_PAYLOAD:
            try:
                self.store.rpc("pilot_hosted_source_cache", tenant, **args, p_payload=packed)
            except (PilotError, AccountError):
                pass
        return matrix
