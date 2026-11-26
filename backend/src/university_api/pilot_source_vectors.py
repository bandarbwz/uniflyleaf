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
