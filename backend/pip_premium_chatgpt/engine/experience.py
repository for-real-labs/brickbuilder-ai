"""Record only successful, attributable uses. Keep user data out of the shared index."""

import hashlib
import sqlite3
from contextlib import closing

from .paths import CACHE
from .refinement import observed


def verified(notes, final, winner, target, refs):
    if (
        not notes.get("finished")
        or not final.get("valid")
        or final.get("weak_links")
        or not final.get("assembly", {}).get("replay_verified")
        or winner.get("error")
    ):
        return []
    goals = {f["id"] for f in target.get("features", []) if observed(f)}
    matched = goals & {c["id"] for c in winner.get("checks", []) if c.get("status") == "match"}
    if not matched:
        return []
    # Techniques are emitted by the executed construction program, never inferred
    # from text mentions, and must have been offered for a matching requirement.
    used = {
        "technique:" + row["id"]
        for row in notes.get("techniques", [])
        if matched.intersection(row.get("suggested_for", []))
    }
    if refs.get("method") == "opus":
        for row in refs.get("sections", []):
            if matched.intersection(row["ids"]):
                used.add(f"section:{row['file']}/{row['region']}")
        # Coupes report the measured projection without a separate preservation
        # flag. Require the built axle and glass measurements and the same
        # overlap tolerance as a preserved body. Never override a failed flag.
        study = final.get("body_study", {})
        accepted = study.get("preserved") is True or (
            "preserved" not in study
            and study.get("built")
            and study.get("actual_iou", 0) >= 0.70
            and study.get("change_points", -100) >= -1.5
        )
        if (
            refs.get("source", "").startswith("examples/")
            and refs.get("assembly_replayed")
            and accepted
            and len(matched) >= max(2, 0.75 * len(goals))
        ):
            used.add("body:" + refs["source"].removeprefix("examples/"))
    return sorted(used)


def remember(scope, documents, request, directory=CACHE):
    if not scope or not documents or not request.get("started"):
        return
    identity = f"{request.get('run', '')}\n{request['started']}"
    job = hashlib.sha256(identity.encode()).digest()
    try:
        directory.mkdir(exist_ok=True, parents=True)
        with closing(sqlite3.connect(directory / "usage.sqlite", timeout=1)) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS uses (scope TEXT, doc TEXT, job BLOB, PRIMARY KEY(scope, doc, job))"
            )
            db.executemany(
                "INSERT OR IGNORE INTO uses VALUES(?,?,?)", [(scope, doc, job) for doc in documents]
            )
    except (OSError, sqlite3.Error):
        # A cache failure must never prevent exporting a validated model.
        return


def load(scope, directory=CACHE):
    path = directory / "usage.sqlite"
    if not scope or not path.is_file():
        return {}
    try:
        with closing(sqlite3.connect(path, timeout=1)) as db:
            return dict(
                db.execute("SELECT doc, count(*) FROM uses WHERE scope=? GROUP BY doc", (scope,))
            )
    except sqlite3.Error:
        return {}
