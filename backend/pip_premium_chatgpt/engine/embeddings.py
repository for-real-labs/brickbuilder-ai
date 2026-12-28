"""Batch and cache public reference embeddings. User queries live only inside the job."""

import hashlib
import sqlite3
import time
from contextlib import closing

import numpy as np
import requests

from . import provider
from .paths import CACHE

URL = "https://api.openai.com/v1/embeddings"
DIMENSIONS = 1536
# Populated for a CLI invocation or via the isolated worker's stdin.
api_key = None


def _post(key, texts):
    with requests.Session() as session:
        session.trust_env = False
        return session.post(
            URL,
            headers={"Authorization": "Bearer " + key},
            json={
                "model": provider.EMBED_MODEL,
                "dimensions": DIMENSIONS,
                "input": texts,
                "encoding_format": "float",
            },
            timeout=(4, 16),
            allow_redirects=False,
        )


def _vector(row):
    if row.shape != (DIMENSIONS,) or not np.all(np.isfinite(row)):
        raise ValueError("Invalid embedding vector")
    norm = np.linalg.norm(row)
    if not 0.9 < norm < 1.1:
        raise ValueError("Invalid embedding norm")
    return row / norm


def _fetch(run, phase, texts, cap, key):
    # A byte-level tokenizer cannot use more tokens than bytes of UTF-8 input.
    upper = sum(len(t.encode()) + 1 for t in texts)
    call = provider.reserve_embeddings(run, phase, upper, cap)
    started = time.monotonic()
    status, usage = "unknown", None
    try:
        response = _post(key, texts)
        if response.status_code != 200:
            status = str(response.status_code)
            raise provider.ProviderError("Embedding request rejected (" + status + ")")
        data = response.json()
        count = data["usage"]["prompt_tokens"]
        if type(count) is not int or not 0 < count <= upper:
            raise ValueError("Invalid embedding token count")
        usage = {"input_tokens": count, "output_tokens": 0}
        rows = data["data"]
        if data.get("model") != provider.EMBED_MODEL or len(rows) != len(texts):
            raise ValueError("Inconsistent embedding response")
        output = {}
        for item in rows:
            i = item["index"]
            if type(i) is not int or not 0 <= i < len(texts) or texts[i] in output:
                raise ValueError("Invalid embedding index")
            output[texts[i]] = _vector(np.asarray(item["embedding"], dtype="<f4"))
        status = "ok"
        return output
    except (
        requests.RequestException,
        ValueError,
        TypeError,
        KeyError,
        OverflowError,
        AttributeError,
    ):
        raise provider.ProviderError("Embedding request or response unavailable") from None
    finally:
        provider.settle(call, status, time.monotonic() - started, usage)


def _digest(text):
    material = f"{provider.EMBED_MODEL}/{DIMENSIONS}\n{text}"
    return hashlib.sha256(material.encode()).digest()


class Encoder:
    """One per generation. Only trusted, saveable library descriptions use the disk cache."""

    def __init__(self, run, cap, key, directory=CACHE):
        self.run, self.cap, self._key = run, cap, key
        self.path = directory / "reference-vectors.sqlite"
        self.memory = {}
        self.stats = {"indexed": 0, "cached": 0, "queries": 0, "calls": 0}

    def encode(self, texts, *, catalog=False):
        unique = list(dict.fromkeys(texts))
        missing = [s for s in unique if s not in self.memory]
        if any(not s.strip() or len(s.encode()) > 2048 for s in missing):
            raise ValueError("Invalid retrieval text")
        for i in range(0, len(missing), 120):
            batch = missing[i : i + 120]
            if catalog:
                self._catalog(batch)
            else:
                self.memory.update(self._request("queries", batch))
        return {s: self.memory[s] for s in unique}

    def _request(self, name, batch):
        if not self._key:
            raise provider.ProviderError("No embedding key")
        self.stats["calls"] += 1
        phase = f"embeddings-{name}-{self.stats['calls']}"
        result = _fetch(self.run, phase, batch, self.cap, self._key)
        self.stats[name] += len(result)
        return result

    def _catalog(self, batch):
        self.path.parent.mkdir(exist_ok=True, parents=True)
        with closing(sqlite3.connect(self.path, timeout=1)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS vectors (digest BLOB PRIMARY KEY, value BLOB)")
            # Prevent two cold workers paying for the same new entries. A busy
            # cache can fall back to keyword ranking without blocking generation.
            db.execute("BEGIN IMMEDIATE")
            missing = []
            for text in batch:
                found = db.execute(
                    "SELECT value FROM vectors WHERE digest=?", (_digest(text),)
                ).fetchone()
                if found:
                    try:
                        self.memory[text] = _vector(np.frombuffer(found[0], dtype="<f4"))
                        self.stats["cached"] += 1
                        continue
                    except (ValueError, TypeError):
                        pass
                missing.append(text)
            if missing:
                new = self._request("indexed", missing)
                db.executemany(
                    "INSERT OR REPLACE INTO vectors VALUES(?,?)",
                    [(_digest(t), v.tobytes()) for t, v in new.items()],
                )
                self.memory.update(new)
