# Part of BrickBuilder's copy of the "ldraw-nova" agent toolkit.
# Copyright (c) 2026 Carlos Antelo and contributors (https://github.com/anteloc/ldraw-nova),
# with changes by Jake Johnson in his fork at commit d98e9fe6b82ea725322db0dbc74519159f204f5e.
# Licensed under the GNU Affero General Public License, version 3: see LICENSE-AGPL-3.0 at the
# root of this repository and NOTICE.md in this folder. There is NO WARRANTY.
# Modified by BrickBuilder, 2026-11-26: copied unchanged apart from this header.
# Modified by BrickBuilder, 2026-11-27: definition() also accepts a part whose exact geometry differs
# from the measured one when its size and its holes match what was recorded (``data/technic-sizes.json``),
# so a release of the parts library that redraws a part's outline does not turn its checks off.
# Modified by BrickBuilder, 2026-11-29: restrict port comparisons to nearby measured spans.
# Modified by BrickBuilder, 2026-12-07: measure opposite axle ends seated in a keyed bush.
"""Reviewed Technic interfaces and seating, independent of mechanism simulation.

The registry replaces only mechanical features on measured, fingerprinted parts.
Unknown parts keep their original evidence. Contacts involving a reviewed port
must satisfy these rules; the generic cylinder solver cannot bypass them.
"""
from __future__ import annotations

from collections import OrderedDict, defaultdict
from dataclasses import replace
from functools import lru_cache
import hashlib
import json
import math

import numpy as np
from ldraw import Matrix, Vector
from ldraw.connection_types import (
    ConnectionFeature, ConnectionKind as Kind, ConnectionRole as Role,
    ConnectionSource as Source, ConnectionStatus as Status,
    ConnectionFreedom as Freedom, CylindricalProfile, CylindricalSection,
    CylindricalCaps, SectionShape, SnapTransform, connection_residual,
    frame_for_axis, snap_transform,
)
from ldraw.inspection import ConnectionContact, SnapCandidate

from .common import DATA, jsonable

MECHANICAL = {Kind.PIN, Kind.PIN_HOLE, Kind.AXLE, Kind.AXLE_HOLE}
MALE = {Kind.PIN, Kind.AXLE}
HOLES = {Kind.PIN_HOLE, Kind.AXLE_HOLE}
PREFIX = 'technic:'
TOL = 0.2
_geometry_cache = OrderedDict()


@lru_cache(maxsize=1)
def registry():
    return json.loads((DATA / 'technic-parts.json').read_text())


def canonical(code):
    code = code.casefold().removesuffix('.dat')
    return registry()['aliases'].get(code, code)


def definition(local):
    """Return a reviewed definition only for its exact expanded geometry."""
    code = canonical(local.code)
    entry = registry()['parts'].get(code)
    if entry is None:
        return None
    key = id(local)
    cached = _geometry_cache.get(key)
    if cached is None or cached[0] is not local:
        digest = hashlib.sha256(json.dumps([jsonable(v) for v in local.points],
                                          separators=(',', ':')).encode()).hexdigest()
        # Snap floating-point noise before rounding a half-micro-LDU tie.
        # Transformed curves frequently land exactly on these boundaries.
        points = sorted({tuple(math.floor(round(float(value), 10) * 1e6 + 0.500001)
                               for value in jsonable(v))
                         for v in local.points})
        portable = hashlib.sha256(json.dumps(points, separators=(',', ':')).encode()).hexdigest()
        cached = (local, digest, portable)
        _geometry_cache[key] = cached
        if len(_geometry_cache) > 128:
            _geometry_cache.popitem(last=False)
    # Floating-point expansion and point ordering vary across CPU architectures.
    # A millionth of an LDU is far below the mechanical seating tolerance.
    matches = cached[1] == entry['geometry_sha256'] or cached[2] == entry.get('geometry_points_sha256')
    return entry if matches or same_size(code, local) else None


SIZE_PLAY = 0.6  # LDU a part's outline may differ between library releases: their axle ends differ by 0.5
HOLE_PLAY = 0.1  # LDU a hole may move; any more and the measured ports no longer describe the part


@lru_cache(maxsize=1)
def sizes():
    try:
        return json.loads((DATA / 'technic-sizes.json').read_text())['parts']
    except (OSError, ValueError, KeyError):
        return {}


def part_size(local):
    """What a part is recognised by when its exact geometry is not the measured one: its outline,
    and the holes the library draws in it, in its own frame."""
    if local.bounds is None:
        return None
    b = local.bounds
    holes = sorted([str(f.kind), *(round(float(v), 3) for v in (f.position.x, f.position.y, f.position.z))]
                   for f in local.connections if f.kind in HOLES)
    return dict(bounds=[round(float(v), 3) for v in (b.min.x, b.min.y, b.min.z, b.max.x, b.max.y, b.max.z)],
                holes=holes)


def same_size(code, local):
    recorded, found = sizes().get(code), part_size(local)
    if recorded is None or found is None or len(recorded['holes']) != len(found['holes']):
        return False
    return (all(abs(a - b) <= SIZE_PLAY for a, b in zip(recorded['bounds'], found['bounds']))
            and all(h[0] == g[0] and all(abs(x - y) <= HOLE_PLAY for x, y in zip(h[1:], g[1:]))
                    for h, g in zip(recorded['holes'], found['holes'])))


def managed(feature):
    return bool(feature.feature_id and feature.feature_id.startswith(PREFIX)
                and feature.kind in MECHANICAL)


def local_features(code, entry):
    for port in entry['ports']:
        kind = Kind(port['kind'])
        male = kind in MALE or kind is Kind.STUD
        shape = SectionShape.AXLE if kind in {Kind.AXLE, Kind.AXLE_HOLE} else SectionShape.ROUND
        freedoms = set()
        if kind in {Kind.PIN, Kind.PIN_HOLE}:
            freedoms.add(Freedom.ROTATE)
        if kind in {Kind.AXLE, Kind.AXLE_HOLE}:
            freedoms.add(Freedom.SLIDE)
        frame = frame_for_axis(Vector(*port['axis']))
        if 'roll_degrees' in port:
            # Rotate about the bore's local Y axis, preserving the measured centreline.
            angle = math.radians(port['roll_degrees'])
            c, s = math.cos(angle), math.sin(angle)
            frame = frame * Matrix([[c, 0, s], [0, 1, 0], [-s, 0, c]])
        yield ConnectionFeature(
            kind=kind, role=Role.MALE if male else Role.FEMALE,
            position=Vector(*port['at']), frame=frame,
            profile=CylindricalProfile((CylindricalSection(shape, 6, port['length']),),
                centered=kind is not Kind.STUD, friction=port.get('friction', False),
                caps=CylindricalCaps.ONE if kind is Kind.STUD else CylindricalCaps.NONE),
            feature_id=PREFIX+port['id'], name=port['id'], owner_code=code,
            source=Source.OVERRIDE, confidence=1, freedoms=frozenset(freedoms),
            provenance=('nova:technic-parts-v1', entry['evidence']),
            scale_inheritance='none',
        )


def curate(inspection):
    occurrences = []
    for item in inspection.occurrences:
        entry = definition(item.local)
        # Non-rigid transforms must never receive authored mechanical evidence.
        matrix = np.asarray(item.occurrence.matrix.rows)
        proper = np.allclose(matrix.T @ matrix, np.eye(3), atol=1e-6) and np.linalg.det(matrix) > 0
        if entry is not None and proper:
            retained = tuple(f for f in item.connections if f.kind not in MECHANICAL
                             and not (f.feature_id or '').startswith(PREFIX))
            if entry.get('preserve_side_bores'):
                # The panel also has deep/blind side bores. Keep their authored
                # profiles; only the perpendicular corner bores were measured.
                face_normal = item.occurrence.matrix * Vector(0, 1, 0)
                retained += tuple(f for f in item.connections
                                  if f.kind is Kind.PIN_HOLE and f.source is Source.LDCAD_SHADOW
                                  and abs(f.axis.dot(face_normal)) < 1e-6)
            ports = tuple(f.transformed(position=item.occurrence.position,
                                        matrix=item.occurrence.matrix, inherit=False)
                          for f in local_features(canonical(item.local.code), entry))
            item = replace(item, connections=(*retained, *ports))
        occurrences.append(item)
    return replace(inspection, occurrences=tuple(occurrences))


def eligible(first, second):
    if not (managed(first) and managed(second)):
        return False
    a, b = (first, second) if first.kind in MALE else (second, first)
    return (a.kind is Kind.PIN and b.kind is Kind.PIN_HOLE or
            a.kind is Kind.AXLE and b.kind in HOLES)


def fit(first, second):
    """Measure the occupied shaft span after checking the bore, axis and keyed roll."""
    if not eligible(first, second):
        return None
    male, hole = (first, second) if first.kind in MALE else (second, first)
    residual = connection_residual(male, hole)
    if residual.distance > TOL or residual.alignment < math.cos(math.radians(0.5)):
        return None
    if hole.kind is Kind.AXLE_HOLE and residual.roll_alignment < math.cos(math.radians(0.5)):
        return None
    offset = (hole.position - male.position).dot(male.axis)
    low, high = offset - hole.length/2, offset + hole.length/2
    if hole.length <= TOL:
        return None
    inside_low, inside_high = max(low, -male.length/2), min(high, male.length/2)
    engagement = inside_high - inside_low
    if engagement < hole.length - TOL:
        # A full-width keyed bush can couple two axle ends. Each needs at least the
        # engagement of a half bush. A round bearing still requires a through axle.
        role = registry()['parts'].get(canonical(hole.owner_code), {}).get('role')
        if male.kind is not Kind.AXLE or hole.kind is not Kind.AXLE_HOLE or role != 'retainer' or engagement < 10 - TOL:
            return None
    # Supported thin layers occupy a half-module cell of a standard grip.
    # Two such layers must jointly fill the pin grip before claiming retention.
    if male.kind is Kind.PIN and not (abs(offset) <= TOL and abs(hole.length-male.length) <= TOL or
                                      hole.length == 10 and abs(abs(offset)-5) <= TOL):
        return None
    return dict(interval=[inside_low, inside_high], engagement=engagement,
                behavior='bearing' if male.kind is Kind.AXLE and hole.kind is Kind.PIN_HOLE else
                         'keyed' if male.kind is Kind.AXLE else 'pin',
                friction=male.profile.friction)


def nearby_ports(inspection):
    """Pairs of occurrences whose measured ports could share any shaft span."""
    spans = []
    for item in inspection.occurrences:
        ports = [p for p in item.connections if managed(p)]
        if not ports:
            continue
        ends = np.array([jsonable(p.position + p.axis * (sign * p.length / 2))
                         for p in ports for sign in (-1, 1)])
        # Almost-parallel bores are projected onto the shaft during seating review.
        # Allow for the largest sideways projection permitted by its .9999 threshold.
        pad = TOL + max(p.length for p in ports) * .015
        spans.append((item, ports, ends.min(axis=0) - pad, ends.max(axis=0) + pad))
    spans.sort(key=lambda span: span[2][0])
    for i, (a, first, low, high) in enumerate(spans):
        for j in range(i + 1, len(spans)):
            b, second, other_low, other_high = spans[j]
            if other_low[0] > high[0]:
                break
            if (low[1] <= other_high[1] and other_low[1] <= high[1]
                    and low[2] <= other_high[2] and other_low[2] <= high[2]):
                yield a, first, b, second


def contacts(inspection):
    """Only reviewed port pairs; other connection families are handled upstream."""
    for first, ports, second, others in nearby_ports(inspection):
        for a in ports:
            for b in others:
                details = fit(a, b)
                if details is None:
                    continue
                male = a if a.kind in MALE else b
                yield ConnectionContact(first, second, a, b, connection_residual(a, b),
                    Status.POTENTIAL if male.kind is Kind.PIN and details['engagement'] < male.length-TOL
                    else Status.CONFIRMED)


def endpoints(contact):
    if contact.first.kind in MALE:
        return contact.first_occurrence, contact.first, contact.second_occurrence, contact.second
    return contact.second_occurrence, contact.second, contact.first_occurrence, contact.first


def conflicts(found):
    """Distinct occupied intervals may share a shaft; intersecting ones may not."""
    by_male, by_hole = defaultdict(list), defaultdict(list)
    for contact in found:
        if not (managed(contact.first) and managed(contact.second)):
            continue
        m, mf, h, hf = endpoints(contact)
        interval = fit(mf, hf)['interval']
        by_male[m.index, mf.feature_id].append((h.index, hf.feature_id, interval))
        # Two axle tips can meet inside one bush. Compare the occupied intervals in
        # the hole's own coordinates, including when one axle is reversed.
        offset = (mf.position - hf.position).dot(hf.axis)
        sign = mf.axis.dot(hf.axis)
        hole_span = sorted(offset + sign * x for x in interval)
        by_hole[h.index, hf.feature_id].append((m.index, mf.feature_id, hole_span))
    problems = []
    for (owner, port), spans in by_male.items():
        for i, (a, af, (lo, hi)) in enumerate(spans):
            for b, bf, (low, high) in spans[i+1:]:
                if (a, af) != (b, bf) and min(hi, high)-max(lo, low) > TOL:
                    problems.append(dict(code='technic.occupied_span', instances=sorted({owner, a, b}), port=port))
    for (owner, port), males in by_hole.items():
        for i, (a, af, (lo, hi)) in enumerate(males):
            for b, bf, (low, high) in males[i+1:]:
                if (a, af) != (b, bf) and min(hi, high) - max(lo, low) > TOL:
                    problems.append(dict(code='technic.occupied_hole', instances=sorted({owner, a, b}), port=port))
    return problems


def candidates(inspection, moving, fixed=None):
    subject = next(o for o in inspection.occurrences if o.index == moving)
    for target in inspection.occurrences:
        if target.index == moving or fixed is not None and target.index != fixed:
            continue
        for a in subject.connections:
            for b in target.connections:
                if not eligible(a, b):
                    continue
                male, hole = (a, b) if a.kind in MALE else (b, a)
                margin = (male.length-hole.length)/2
                if margin < -TOL:
                    continue
                offsets = [0.0] if abs(margin) <= TOL else [-margin, margin]
                if male.kind is Kind.AXLE and margin > TOL:
                    offsets += [float(i) for i in range(math.ceil(-margin/10), math.floor(margin/10)+1)
                                for i in [i*10]]
                    # Preserve an already useful continuous axial coordinate.
                    offsets.append(max(-margin, min(margin, (a.position-b.position).dot(b.axis))))
                delta = snap_transform(a, b)
                for offset in sorted(set(offsets)):
                    shifted = delta.position + b.axis * offset
                    yield SnapCandidate(subject, target, a, b,
                        SnapTransform(shifted + delta.matrix * subject.occurrence.position,
                                      delta.matrix * subject.occurrence.matrix),
                        connection_residual(a, b))


def parts_report(parts, code=None):
    codes = [canonical(code)] if code else list(registry()['parts'])
    if any(c not in registry()['parts'] for c in codes):
        raise ValueError('Part is outside the reviewed Technic registry; use technic parts')
    result = []
    for c in codes:
        geometry = parts.geometry(c)
        entry = registry()['parts'][c]
        result.append(dict(ref=c+'.dat', **entry, geometry_matches=definition(geometry) is not None))
    return dict(version=1, units='LDU', parts=result,
                note='Reviewed nominal interfaces; manufacturing fit and strength remain unproven.')
