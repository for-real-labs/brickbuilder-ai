"""Offline Brickwith measurements. Only pinned, replay-tested upright fits are usable."""

import hashlib
import json
from functools import cache

import numpy as np

from . import ldraw, parts
from .paths import DATA


# These solid plates rest on the build surface. Their bottom faces have no sockets.
FOUNDATIONS = {
    "gds-2236": "b9ec77d04ca8d3f89715f4679de17a1227f8a8ad72b933c5b3359021b3295734",
    "gds-2237": "db94c580daceaecaabdd45f6720c4bcd8be69b81d8e0ca67e718ae246d3dbce6",
    "gds-2238": "addd3ab4e2171eff777fb36b52caa91a14997a44b5c0aa7b6b39598c58e3981d",
}


@cache
def measurements():
    return json.loads((DATA / "profile_backfill.json").read_text())


@cache
def tested():
    return json.loads((DATA / "profile_fixtures.json").read_text())


def signature(mesh, row):
    """Bind the tested sites to the source triangles at 0.0001 LDU precision."""
    digest = hashlib.sha256(np.rint(mesh.faces.astype(float) * 10000).astype("<i8").tobytes())
    digest.update(np.asarray(row["socket_candidates"], dtype="<f8").tobytes())
    return digest.hexdigest()


def candidate(part):
    """Only admit single-grid underside mounts with integral, orthogonal top studs."""
    row = measurements().get(part)
    if (
        not row
        or row["source"] != "ldraw"
        or not row["socket_candidates"]
        or not parts.colors(part)
    ):
        return None
    seats = np.array(row["socket_candidates"])
    studs = np.array(row["studs"]).reshape(-1, 6)
    if not np.array_equal(seats, seats.round()) or np.any((seats - seats[0]) % 20):
        return None
    if not np.array_equal(studs, studs.round()) or np.any(np.abs(studs[:, 3:]).sum(1) != 1):
        return None
    return row


@cache
def supported(part):
    if part in FOUNDATIONS:
        mesh = ldraw.geometry(part)
        if signature(mesh, measurements()[part]) != FOUNDATIONS[part] or not np.array_equal(
            mesh.studs, measurements()[part]["studs"]
        ):
            raise ValueError("Brickwith foundation geometry changed for " + part)
        low, high = mesh.low.astype(float), mesh.high.astype(float)
        low[1] = 0  # The top studs are represented separately.
        w, h, d = np.rint((high - low) / [20, 8, 20]).astype(int)
        return parts.Profile(low, high, np.empty((0, 3)), mesh.studs, w, d, h)

    row = candidate(part)
    if not row or part not in tested():
        raise ValueError("No tested Brickwith profile for " + part)
    mesh = ldraw.geometry(part)
    if signature(mesh, row) != tested()[part]["signature"] or not np.array_equal(
        mesh.studs, np.array(row["studs"]).reshape(-1, 6)
    ):
        raise ValueError("Brickwith geometry changed for " + part)
    low, high = mesh.low.astype(float), mesh.high.astype(float)
    studs = mesh.studs
    # The hollow stud on the inverted slope starts 4 LDU inside the body
    # and is drawn at double height. Its mating plane is flush with its neighbor.
    if part == "3665a":
        studs = studs.copy()
        studs[:, 1] = 0
    # Leave overhangs and recessed features solid. Only expose studs flush with
    # the outside of the envelope. Mesh contacts and insertion remain mandatory.
    points = mesh.faces.reshape(-1, 3)
    for axis in range(3):
        for sign, boundary in ((-1, low), (1, high)):
            plane = boundary[axis] - sign * 4
            tips = [s for s in studs if s[axis + 3] == sign and abs(s[axis] - plane) < 0.001]
            if not tips:
                continue
            outside = points[sign * (points[:, axis] - plane) > 0.001]
            for tip in tips:
                offset = outside - tip[:3]
                offset[:, axis] = 0
                outside = outside[np.sum(offset**2, axis=1) > 6.01**2]
            if not len(outside):
                boundary[axis] = plane
    w, h, d = np.ceil((high - low) / [20, 8, 20]).astype(int)
    return parts.Profile(low, high, np.array(row["socket_candidates"]), studs, w, d, h)
