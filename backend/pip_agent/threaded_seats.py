"""A closed cross axle hole cannot slide sideways onto an axle while engaging studs."""

from collections import defaultdict

import numpy as np


def threaded_stud_stops(parts, placements, stations, contacts):
    """For each moving beam, pairs of earlier pieces that block its rigid insertion.

    Require both the axle already measured through this receiver and a stud centered
    on an explicit socket. A nearby stud probe or an open clip provides no such constraint.
    """
    features = {}
    local = {}

    def placed(index):
        if index in features:
            return features[index]
        part = placements[index]
        if part.part not in local:
            from .connectors import stud_sockets
            found = [(p.kind.upper(), p.position, p.axis) for p in parts.ports(part.part)]
            found.extend(("STUD", s[:3], s[3:]) for s in parts.geometry(part.part).studs)
            found.extend(("STUD_RECEPTACLE", base, axis) for base, axis in stud_sockets(parts, part.part))
            local[part.part] = found
        matrix = np.reshape(part.matrix, (3, 3))
        by_kind = defaultdict(list)
        for kind, point, axis in local[part.part]:
            by_kind[kind].append((matrix @ point + part.position, matrix @ axis))
        features[index] = by_kind
        return by_kind

    receivers = defaultdict(list)
    for shaft, seats in stations.items():
        for _, member in seats:
            if member == shaft:
                continue
            for center, axis in placed(member)["AXLE_HOLE"]:
                for point, direction in placed(shaft)["AXLE"]:
                    if abs(axis @ direction) > .998 and np.linalg.norm(np.cross(point - center, axis)) < .25:
                        receivers[member].append((shaft, axis))
                        break
    stops = defaultdict(set)
    for c in contacts:
        if c.receiver not in receivers and c.stud not in receivers:
            continue
        for point, stud in placed(c.stud)["STUD"]:
            if not any(abs(stud @ axis) > .998 and np.linalg.norm(point - center) < .25
                       for center, axis in placed(c.receiver)["STUD_RECEPTACLE"]):
                continue
            for member, neighbor in ((c.receiver, c.stud), (c.stud, c.receiver)):
                for shaft, axle in receivers.get(member, ()):
                    if shaft != neighbor and abs(stud @ axle) < .1:
                        stops[member].add((shaft, neighbor))
    return dict(stops)
