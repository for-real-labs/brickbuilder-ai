"""One short-lived process per generation. Only the trusted engine gets the service key."""

import json
import os
import sys
from pathlib import Path


def preflight():
    from .engine import contact, render, sandbox
    from .engine.catalog import db
    from .engine.ldraw import geometry, lookup
    from .engine.parts import APPROVED, MODULES
    from .engine.portfolio import catalog

    reviewed = any(row["kind"] == "model" for row in catalog().values())
    if not (db("available") and reviewed and len(geometry("3001").faces)):
        raise RuntimeError("Missing construction data")
    if not APPROVED:
        raise RuntimeError("No supported Brickwith parts")
    for part in APPROVED | MODULES.keys():
        lookup(part + ".dat")
    contact._checker()
    render.raster()
    if sandbox.interpret("brick(0,0,0,2,4,4)") != [["brick", 0, 0, 0, 2, 4, 4]]:
        raise RuntimeError("Construction sandbox unavailable")


def main():
    os.umask(0o077)
    os.nice(8)
    job = json.load(sys.stdin)
    try:
        Path("/proc/self/oom_score_adj").write_text("600")
    except OSError:
        pass
    try:
        preflight()
    except Exception:
        return 2
    from .engine import embeddings, pipeline, provider
    from .engine.designer import Options

    provider.api_key = job.pop("key")
    embeddings.api_key = job.pop("embedding_key", None)
    if "approved_assemblies" in job:
        from .engine.assembly_library import prepare
        prepare(job["approved_assemblies"])
    options = Options(run="build", prompt=job["prompt"], photos=tuple(job["photos"]),
                      review_references=job.get("review_references") is True,
                      workshop=True, cache=True, revisions=2, cap=2.0,
                      persistent=job.get("persistent", True) is True,
                      retrieval=job.get("retrieval", "auto"))
    return 0 if pipeline.run(options)["finished"] else 1


if __name__ == "__main__":
    sys.exit(main())
