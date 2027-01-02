"""Independent checks on the emitted part transforms, without a design voxel grid."""

import heapq
import math
from collections import Counter, defaultdict
from dataclasses import replace
from itertools import combinations, product

import numpy as np

from . import handle_clip, hollow_studs
from .ldraw import geometry
from .oriented import Body
from .parts import (
    APPROVED,
    BALLS,
    BRACKETS,
    CLEAR_ROWS,
    CLIP_ROTATIONS,
    EYE_TILES,
    FAIRINGS,
    HINGE_PITCHES,
    HINGES,
    RECESSES,
    RECT,
    RIMS_BY_SIZE,
    ROAD_RIMS,
    ROLLING,
    ROOF_ROTATIONS,
    SIDE,
    SOCKET_CENTER,
    TILT_ROTATIONS,
    TIRES,
    WHEEL_ARCHES,
    WHEEL_SHAFTS,
    clipped_leaf,
    colors,
    lattice_panes,
    locking_leaf,
    pivot_lid,
    profile,
    roof_lid,
    rotation,
    wheel_parts,
)

UP = (0, -1, 0)
PITCHES = (
    hollow_studs.SHUTTER,
    *HINGE_PITCHES.values(),
    *TILT_ROTATIONS.values(),
    *CLIP_ROTATIONS.values(),
    *ROOF_ROTATIONS.values(),
)
WHEEL_ENVELOPES = TIRES | ROAD_RIMS | {"18976", "24308a"}


def joint(v):
    return tuple(
        round(float(x)) if abs(x - round(float(x))) < 0.001 else round(float(x), 4) for x in v
    )


# Look up the few candidate poses sharing this stud normal, then verify the
# original high-precision transform. Rounding here never authorizes a pose.
PITCH_BY_NORMAL = {}
for _pose in PITCHES:
    PITCH_BY_NORMAL.setdefault(joint(_pose[:, 1]), []).append(_pose)


def axial(R):
    return bool(np.max(np.abs(R - R.round())) < 1.0e-7)


def ints(v):
    return tuple(int(round(x)) for x in v)


def cells(lo, hi, stride=40):
    return product(
        *(
            range(math.floor((s + 0.025) / stride), math.floor((t - 0.025) / stride) + 1)
            for s, t in zip(lo, hi)
        )
    )


def overlaps(a, b):
    return (
        a[0] < b[3] - 0.05
        and b[0] < a[3] - 0.05
        and a[1] < b[4] - 0.05
        and b[1] < a[4] - 0.05
        and a[2] < b[5] - 0.05
        and b[2] < a[5] - 0.05
    )


def hull_margin(points, center):
    def cross(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    pts = sorted(set(points))
    if len(pts) < 3:
        return -1

    def half(seq):
        r = []
        for p in seq:
            while len(r) > 1 and cross(r[-2], r[-1], p) <= 0:
                r.pop()
            r.append(p)
        return r[:-1]

    h = half(pts) + half(reversed(pts))
    return min(cross(p, q, center) / math.dist(p, q) for p, q in zip(h, h[1:] + h[:1]))


def components(adj):
    todo = set(range(len(adj)))
    groups = []
    while todo:
        q = [todo.pop()]
        for i in q:
            for j in adj[i]:
                if j in todo:
                    q.append(j)
                    todo.remove(j)
        groups.append(sorted(q))
    return sorted(groups, key=lambda c: (-len(c), c[0]))


def bridges(adj):
    """Iterative low-link walk. Report heavy sections hanging off one stud."""
    n = len(adj)
    seq = [-1] * n
    low = [0] * n
    size = [1] * n
    parent = [-1] * n
    risks = []
    seq[0] = 0
    tick = 1
    todo = [(0, iter(adj[0]))]
    while todo:
        i, it = todo[-1]
        j = next(it, None)
        if j is None:
            todo.pop()
            p = parent[i]
            if p >= 0:
                size[p] += size[i]
                low[p] = min(low[p], low[i])
                weight = min(size[i], n - size[i])
                if low[i] > seq[p] and adj[i][p] == 1 and weight >= 6:
                    risks.append([p, i, weight])
            continue
        if seq[j] < 0:
            seq[j] = low[j] = tick
            tick += 1
            parent[j] = i
            todo.append((j, iter(adj[j])))
        elif j != parent[i]:
            low[i] = min(low[i], seq[j])
    return sorted(risks, key=lambda x: -x[2])


def leaf_sprays(free, parts, adj, studs):
    """Recognize small, rigid sprays on a single round stud from raw transforms."""
    waiting = set(free)
    sprays = []
    while waiting:
        group = [waiting.pop()]
        for i in group:
            for j in adj[i]:
                if j in waiting:
                    waiting.remove(j)
                    group.append(j)
        if len(group) > 5 or any(parts[i].part not in {"2417", "2423", "32607"} for i in group):
            continue
        external = [(i, j) for i in group for j in adj[i] if j not in group]
        if len(external) != 1:
            continue
        root, host = external[0]
        leaf = parts[root]
        if (
            leaf.part not in {"2417", "2423"}
            or parts[host].part not in RECT["plate"]
            or not axial(parts[host].matrix)
            or adj[root][host] != 1
            or any(
                joint(-parts[i].matrix[:, 1]) != UP or not axial(leaf.matrix.T @ parts[i].matrix)
                for i in group
            )
        ):
            continue
        socket = [0, 8, -60]
        if studs.get((joint(leaf.xyz + leaf.matrix @ socket), UP)) == host:
            sprays.append(group)
    return sprays


def wheel_clearance(wheel, arch):
    """Minimum opening radius less the rotating envelope, in LDU.

    Project each arch face onto the plane perpendicular to the axle.
    The nearest point can lie inside an edge, even if the vertices clear.
    The tire and hub are each bounded by a full cylinder of revolution.
    """
    local = wheel.matrix.T @ arch.matrix
    offset = wheel.matrix.T @ (arch.xyz - wheel.xyz)
    faces = geometry(arch.part).faces @ local.T + offset
    if arch.part == "35789":
        # The compact mudguard sits directly on the bearing. Only project
        # triangles overlapping the axial span of the rotating part.
        wheel_mesh = geometry(wheel.part)
        near, far = wheel_mesh.low[2], wheel_mesh.high[2]
        faces = faces[(faces[:, :, 2].max(1) > near) & (faces[:, :, 2].min(1) < far)]
        if not len(faces):
            return math.inf
    tri = faces[:, :, :2]
    edge = np.roll(tri, -1, axis=1) - tri
    cross = edge[:, :, 0] * tri[:, :, 1] - edge[:, :, 1] * tri[:, :, 0]
    if ((cross.min(1) > 0) | (cross.max(1) < 0)).any():
        return -1.0
    u = -(tri * edge).sum(2) / np.maximum((edge * edge).sum(2), 1e-14)
    near = tri + edge * u.clip(0, 1)[:, :, None]
    radius = np.linalg.norm(geometry(wheel.part).faces[:, :, :2], axis=2).max()
    return float(np.linalg.norm(near, axis=2).min() - radius)


def support(parts, boxes, bodies, turned, foundations, mechanical_parts, normals, issue):
    ground = max(b[4] for b in boxes)
    for i in sorted(foundations):
        if abs(boxes[i][4] - ground) >= 0.05:
            issue("elevated_foundation", i)
    contacts = []
    total = 0.0
    cx = cz = 0.0
    anchors = []
    for i, b in enumerate(boxes):
        x, _, z, X, Y, Z = b
        # Rotating a long plate increases its world bounding box, not its mass.
        # Use the local envelope, with the two-to-one taper area correction.
        w, h, d = bodies[i].half
        mass = float(8 * w * h * d)
        if parts[i].part in ("47397", "47398"):
            mass *= 2 / 3
        if parts[i].part in ROLLING:
            mass *= 0.48
        total += mass
        cx += (x + X) * 0.5 * mass
        cz += (z + Z) * 0.5 * mass
        if abs(Y - ground) < 0.05:
            if i in mechanical_parts:
                issue("unsupported_mechanical_ground", i)
                continue
            anchors.append(i)
            # Slightly inset contact points avoid assuming corner contact on round stock.
            if i in turned:
                # A conservative support point for a rotated footprint.
                contacts.append(((x + X) / 2, (z + Z) / 2))
            elif parts[i].part in TIRES:
                contacts.extend([(x + 2, (z + Z) / 2), (X - 2, (z + Z) / 2)])
            elif parts[i].part in {"6082", "23996"} and normals[i] == UP:
                # Only the bottom socket rims bear weight on the table.
                from .backfill import supported

                p = parts[i]
                for socket in supported(p.part).sockets:
                    tx, ty, tz = p.xyz + p.matrix @ socket
                    if abs(ty - ground) < 0.05:
                        contacts.append((tx, tz))
            elif parts[i].part == "27261" and normals[i] == UP:
                # Only the three tips touch down. Use the actual bottom vertices,
                # never the empty space under the elevated attachment strip.
                p = parts[i]
                pts = geometry(p.part).faces.reshape(-1, 3)
                for pt in np.unique(pts[pts[:, 1] == 16], axis=0):
                    tx, _, tz = p.xyz + p.matrix @ pt
                    contacts.append((tx, tz))
            else:
                contacts.extend(
                    (a, bz)
                    for a in [x + 0.2 * (X - x), X - 0.2 * (X - x)]
                    for bz in [z + 0.2 * (Z - z), Z - 0.2 * (Z - z)]
                )
    center = [cx / total, cz / total]
    margin = hull_margin(contacts, center)
    if margin < 0.05:
        issue("balance")
    return ground, anchors, center, margin


def _recessed_fits(parts, studs, sockets, normals):
    """Resolve real clutch sites hidden inside a rock or stepped arch envelope."""
    from .contact import contact

    fits = set()
    for site, child in sockets.items():
        host = studs.get(site)
        if host is not None and parts[host].part == "60596" and normals[child] == UP:
            if not contact(parts[child], parts[host]) and not contact(parts[child], parts[host], UP):
                fits.add(tuple(sorted((host, child))))
            continue
        if host is not None and (parts[host].part, parts[child].part) in {
            ("2540", "3069b"), ("61252", "3024"), ("87087", "93273"), ("4733", "93273"),
            ("87087", "29119"), ("87087", "29120"), ("52107", "29120"),
        }:
            if not contact(parts[child], parts[host]) and not contact(
                parts[child], parts[host], -parts[child].matrix[:, 1]
            ):
                fits.add(tuple(sorted((host, child))))
            continue
        if host is None or normals[host] != UP or normals[child] != UP:
            continue
        base, cap = parts[host], parts[child]
        terrace = base.part in {"6082", "23996"} and cap.part in {
            "15279", "30176", "6255", "32607", "2682a"
        }
        step = base.part in {"18838", "76768", "13965"} and site[0][1] > base.xyz[1]
        # The sleeve projects above and below the plate body.
        if not (terrace or step or "4081b" in (base.part, cap.part)):
            continue
        # A clear approach and a valid seat are both required. The full
        # surface inspection and assembly replay still examine these pairs.
        if contact(cap, base) != 2 and not contact(cap, base, UP):
            fits.add(tuple(sorted((host, child))))
    return fits


def _mesh_clearances(parts, boxes, normals, grid, wedges):
    """Check open treads, plant stems and tilted wedge recesses against nearby surfaces."""
    from .contact import contact

    clear = set()
    plants = {"3741a", "6255", "30176", "32607", "2682a", "15279"}
    # The stepped rock panels have ledges and recessed undersides. Check
    # both assembly orders against the meshes before clearing their boxes.
    ledges = plants | {
        "3062b", "4073", "23996", "3001", "3002", "3003", "3004", "3005",
        "3010", "30145", "14716", "2449", "4460b", "3022", "3070b", "3622", "3623",
    }
    upright = plants | {"30134", "6082", "23996", "3943b"}
    for i, p in enumerate(parts):
        leaf = p.part == "32607" and normals[i][1] == 0
        if not leaf and i not in wedges and (normals[i] != UP or p.part not in upright):
            continue
        lo, hi = np.array(boxes[i][:3]), np.array(boxes[i][3:])
        nearby = {j for cell in cells(lo - 5, hi + 5) for j in grid.get(cell, ())}
        for j in nearby:
            if i == j:
                continue
            q = parts[j]
            if leaf:
                if q.part not in {"2417", "2423", "32607"} or normals[j] != normals[i]:
                    continue
                moving, host = p, q
            elif i in wedges:
                moving, host = p, q
            elif p.part == "3943b":
                if q.part == "61678":
                    if not contact(q, p) and not contact(q, p, -q.matrix[:, 1]):
                        clear.add(tuple(sorted((i, j))))
                    continue
                if q.part != "3685" or normals[j] != UP:
                    continue
                moving, host = p, q
            elif p.part in {"6082", "23996"}:
                if q.part not in ledges or normals[j] != UP:
                    continue
                moving, host = q, p
            elif normals[j] == UP or (p.part in plants and q.part in {"2417", "2423"}):
                moving, host = p, q
            else:
                continue
            if contact(moving, host) == 2:
                continue
            if not contact(moving, host, -moving.matrix[:, 1]) or (
                p.part in {"30134", "6082", "23996"} and not contact(host, moving, UP)
            ):
                clear.add(tuple(sorted((i, j))))
    return clear


def analyze(parts, *, planning=True, replay=None, backfill=True):
    """The catalog extension accepts tested upright mounts and fixed connector poses."""
    n = len(parts)
    if not 1 <= n <= 8000:
        raise ValueError("Expected 1..8000 elements")
    if backfill is True:
        from . import articulated

        joints = articulated.compound(parts)
        if joints:
            return articulated.analyze(parts, joints, planning, replay)

    boxes = []
    bodies = []
    turned = set()
    mechanical_parts = set()
    foundations = set()
    grid = defaultdict(list)
    studs = {}
    sockets = {}
    adj = [Counter() for _ in parts]
    errors = []
    normals = []
    ids = defaultdict(list)

    def issue(reason, *idx):
        if len(errors) < 100:
            errors.append([reason, *idx])

    handles = handle_clip.joints(parts, issue) if backfill else {}
    roof_clips = handle_clip.diagonal_clips(parts, issue) if backfill else {}
    handles.update(roof_clips)
    stem_hosts = hollow_studs.joints(parts, issue) if backfill else {}
    clip_hosts = set(handles.values())
    handle_frames = defaultdict(list)
    masonry = {
        i for i, p in enumerate(parts)
        if p.part in {"87087", "36841", "4733"} and np.array_equal(p.matrix[:, 1], [0, 1, 0])
        and abs(abs(p.matrix[0, 0]) - 2**-0.5) < 1e-7
    }
    faces = {}
    for i in masonry:
        p = parts[i]
        frame = p.matrix @ np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]])
        depth = 22 if p.part == "36841" else 18
        faces[joint(p.xyz + p.matrix @ [0, 10, -depth])] = (frame, i)
    curve_hosts = {
        joint(p.xyz + p.matrix @ [0, 10, -2]): i
        for i, p in enumerate(parts)
        if p.part in {"87087", "4733"} and np.array_equal(p.matrix[:, 1], [0, 1, 0])
    }
    for i, p in enumerate(parts):
        if p.part == "52107" and not axial(p.matrix):
            frame = p.matrix @ np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]])
            faces[joint(p.xyz + p.matrix @ [0, 10, -18])] = (frame, i)
    tiles = set()
    for j in handles:
        frame = parts[j].matrix
        handle_frames[joint(frame[:, 1])].append(frame)

    # Only this measured bar/segment chain can use the inclined rod frame.
    # The host, seating depth and root support are checked below.
    rod_frames = tuple(
        ROOF_ROTATIONS[hand, 30] @ np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]])
        for hand in ("L", "R")
    )
    from . import mechanical

    wedges = mechanical.hinged_wedges(parts) if backfill else set()
    diagonal = mechanical.diagonal_windows(parts) if backfill else {}
    doors = mechanical.door_inserts(parts) if backfill else {}
    shutters = hollow_studs.suspended_handles(parts) if backfill else {}
    pins = mechanical.sleeve_pins(parts) if backfill else {}
    sleeves = {j for group in pins.values() for j in group}
    rod_parts = set()
    for i, p in enumerate(parts):
        extended = p.part not in APPROVED
        if extended:
            if backfill is not True:
                raise ValueError("No certified physical profile for " + p.part)
            from . import mechanical
            from .backfill import FOUNDATIONS, supported

            if p.part in FOUNDATIONS:
                foundations.add(i)

            if mechanical.has_profile(p.part):
                mechanical_parts.add(i)
                g = mechanical.sleeve_profile() if i in sleeves else mechanical.profile(p.part)
                if i in roof_clips:
                    g = replace(g, studs=geometry(p.part).studs)
            else:
                g = supported(p.part)
                if i in wedges:
                    g = replace(g, sockets=np.array([[-10, 8, 0], [10, 8, 0]]))
        else:
            g = profile(p.part)
        if p.color not in colors(p.part):
            issue("unverified_color", i)
        R = p.matrix
        if p.part in {"3069b", "63864"} and joint(p.xyz) in faces:
            frame, host = faces[joint(p.xyz)]
            if np.allclose(R, frame, atol=1e-7, rtol=0):
                from .contact import contact

                # The open groove beneath a 1x2 tile also accepts a single
                # centered stud. Require full clearance through insertion.
                if not contact(p, parts[host]) and not contact(p, parts[host], -R[:, 1]):
                    tiles.add(i)
                    if p.part == "3069b" and parts[host].part != "52107":
                        g = replace(g, sockets=np.array([[0, 8, 0]]))
        if p.part == "52107" and not axial(R):
            from .contact import contact

            for j in masonry:
                base = parts[j]
                if (base.part == "4733" and np.allclose(base.xyz, p.xyz + [0, 24, 0], rtol=0, atol=1e-7)
                        and np.allclose(base.matrix, R, rtol=0, atol=1e-7)
                        and mechanical.mesh_digest(base.part) == hollow_studs.MESHES["4733"]
                        and mechanical.mesh_digest(p.part) == "da88827499a7cd72053183bf7a5fc4233d60fd234d38feeb15e80d83cf6d4439"
                        and not contact(p, base) and not contact(p, base, UP)):
                    # The center tube fits the open top stud of the four-sided brick.
                    g = replace(g, sockets=np.array([[0, 24, 0]]))
                    tiles.add(i)
                    break
        if p.part in {"93273", "29119", "29120"} and R[1, 1] == 0 and abs(R[1, 0]) == 1:
            # The 93273 center post nests inside the open side stud.
            # Its normal two recessed sockets are separate mounting options.
            host = curve_hosts.get(joint(p.xyz))
            if p.part == "93273" and host in masonry:
                from .contact import contact

                base = parts[host]
                if (np.allclose(R[:, 1], base.matrix[:, 2], atol=1e-7, rtol=0)
                        and not contact(p, base) and not contact(p, base, -R[:, 1])
                        and mechanical.mesh_digest(p.part) == "af2fabc54129748a04adce61be024e04db3781927ff7ee6cb7593be871dfa28e"
                        and mechanical.mesh_digest(base.part) == hollow_studs.MESHES[base.part]):
                    g = replace(g, sockets=np.array([[0, -8, 0]]))
                    tiles.add(i)
            elif axial(R):
                tiles.add(i)
        # Judge a signed tabletop pose by the receiver frame. Exact pose
        # matching and upright support are checked again in connections().
        tabletop = i in mechanical_parts and mechanical.registry().get(p.part, {}).get("kind") == "tabletop"
        tilted_ball = i in mechanical_parts and p.part == "2736" and mechanical.tilted_axle(R)
        if i in mechanical_parts and p.part in ("30374", "37762") and any(
            np.max(abs(R - frame)) < 1e-7 for frame in rod_frames
        ):
            rod_parts.add(i)
        if (
            not np.allclose(R.T @ R, np.eye(3), atol=1e-7, rtol=0)
            or not (
                i in rod_parts
                or i in tiles
                or tilted_ball
                or tabletop
                or np.allclose(R[:, 1], R[:, 1].round(), atol=1e-7, rtol=0)
                or any(
                    np.allclose(R[:, 1], pitch[:, 1], atol=1e-7, rtol=0) and axial(pitch.T @ R)
                    for frames in (PITCH_BY_NORMAL, handle_frames)
                    for pitch in frames.get(joint(R[:, 1]), ())
                )
            )
            or abs(np.linalg.det(R) - 1) > 1e-6
        ):
            raise ValueError("Invalid rotation on part " + str(i))
        if not tabletop and not axial(R):
            if i not in masonry and i not in tiles and p.part in SIDE | ROLLING | {"3700", "3680"}:
                issue("unsupported_bearing_pose", i)
            turned.add(i)
        grid_origin = p.xyz
        if i in mechanical_parts and i not in stem_hosts and i not in rod_parts and not tilted_ball:
            # A registered pane can sit on a fractional datum. Its receiver
            # must still be on the grid and connections() requires an exact match.
            entry = mechanical.registry()[p.part]
            frame = R @ np.reshape(entry["rotation"], (3, 3)).T
            grid_origin = p.xyz - frame @ entry["offset"]
        if (
            not np.isfinite(p.xyz).all()
            or np.max(np.abs(p.xyz)) > 10000
            or (i not in turned and np.max(np.abs(grid_origin - grid_origin.round())) > 0.001)
        ):
            raise ValueError("Invalid placement on part " + str(i))
        key = joint if i in turned else ints
        ids[(p.part, key(p.xyz))].append(i)
        normal = key(-R[:, 1])
        if p.part == "15712" and any(
            np.max(abs(R - ROOF_ROTATIONS[hand, 30])) < 1e-7 for hand in ("L", "R")
        ):
            clip_hosts.add(i)
        # Side clips and straight hanging chains use the same measured
        # socket profile. Both chain ends must engage studs below.
        side_mount = p.part in {"30104", "15712"} and normal[1] == 0 and abs(R[1, 2]) == 1
        if (
            extended
            and i not in stem_hosts
            and i not in handles
            and i not in clip_hosts
            and i not in rod_parts
            and i not in diagonal
            and i not in masonry
            and i not in tiles
            and not (p.part == "30046" and normal == UP and abs(abs(R[0, 0]) - 2**-0.5) < 1e-7)
            and i not in wedges
            and i not in shutters
            and not tilted_ball
            and not tabletop
            and (not axial(R) or (i not in mechanical_parts and normal != UP and not side_mount))
        ):
            issue("unsupported_orientation", i)
        normals.append(UP if tabletop else normal)
        if (
            i not in mechanical_parts
            and normal != UP
            and (p.part in SIDE or p.part == "3700" or normal[1] == 1)
            and p.part not in ROLLING
        ):
            issue("unsupported_orientation", i)
        body = Body.from_profile(p, g)
        bodies.append(body)
        lo, hi = body.box()
        box = tuple(np.r_[lo, hi].round(3).tolist())
        boxes.append(box)
        for pos in cells(lo, hi):
            grid[pos].append(i)
        if p.part in ROLLING:
            continue
        for socket in g.sockets:
            k = key(p.xyz + R @ socket), normal
            if k in sockets:
                issue("double_socket", i, sockets[k])
            sockets[k] = i
        for stud in g.studs:
            k = key(p.xyz + R @ stud[:3]), key(R @ stud[3:])
            if k in studs:
                issue("double_stud", i, studs[k])
            studs[k] = i

    def attach(i, j, count=1):
        adj[i][j] += count
        adj[j][i] += count

    # A 10 LDU blade pin goes through the hollow 24866 and two units into
    # the open side stud of 87087. A solid stud at either position is illegal.
    for i, p in enumerate(parts):
        if p.part != "87747":
            continue
        outward = -p.matrix[:, 1]
        host = studs.get((joint(p.xyz - 4 * outward), normals[i]))
        inner = studs.get((joint(p.xyz - 12 * outward), normals[i]))
        if (
            host is None
            or parts[host].part != "24866"
            or inner is None
            or parts[inner].part != "87087"
            or not np.allclose(-parts[inner].matrix[:, 2], outward)
        ):
            issue("blocked_blade_pin", i)
    # Only the registered bearing stacks may occupy the same space.
    wheels = {}
    rolling = set()
    exempt = set()
    precedence = set()
    turntables = {}
    hinges = handles.copy()
    for child, host in handles.items():
        attach(host, child, 2)
        precedence.add((host, child))
        exempt.add(tuple(sorted((host, child))))
    frames = {}
    for leaf, frame in doors.items():
        if frame in frames:
            issue("duplicate_door", frame, leaf)
            continue
        frames[frame] = [leaf]
        attach(frame, leaf, 2)
        precedence.add((frame, leaf))
        exempt.add(tuple(sorted((frame, leaf))))
    seated = set(doors)
    sockets_by_center = defaultdict(list)
    ball_joints = {}
    for i, p in enumerate(parts):
        if p.part == "14418":
            sockets_by_center[joint(p.xyz + p.matrix @ SOCKET_CENTER)].append(i)
    for i, p in enumerate(parts):
        if p.part == "60594":
            inserts = []
            for expected in lattice_panes(p, 297):
                matches = [
                    j
                    for j in ids.get(("60607", joint(expected.xyz)), ())
                    if np.allclose(parts[j].matrix, expected.matrix, atol=1e-7, rtol=0)
                    and np.allclose(parts[j].xyz, expected.xyz, atol=1e-5, rtol=0)
                ]
                if len(matches) != 1 or matches[0] in seated:
                    issue("missing_or_misaligned_lattice", i)
                    break
                j = matches[0]
                inserts.append(j)
                seated.add(j)
                attach(i, j, 2)
                precedence.add((i, j))
                exempt.add(tuple(sorted((i, j))))
            if len(inserts) == 2:
                frames[i] = inserts
        if p.part in BALLS:
            tip = np.array(BALLS[p.part])
            mates = sockets_by_center[joint(p.xyz + p.matrix @ tip)]
            stem = p.matrix @ np.sign(tip * [1, 0, 1])
            if (
                normals[i] != UP
                or not axial(p.matrix)
                or len(mates) != 1
                or mates[0] in ball_joints
                or not np.allclose(parts[mates[0]].matrix[:, 1], stem, atol=1e-7, rtol=0)
            ):
                issue("unseated_ball", i)
                continue
            j = mates[0]
            ball_joints[j] = i
            exempt.add(tuple(sorted((i, j))))
            attach(i, j, 2)
            precedence.add((i, j))
        if p.part == "48336" and np.array_equal(p.matrix, rotation("F")):
            # An ordinary exposed handle is also legal. A clip, however,
            # must be seated on its own coincident bar at the right pitch.
            matches = []
            for deg in CLIP_ROTATIONS:
                leaf = clipped_leaf(p, deg)
                for j in ids.get(("60470a", joint(leaf.xyz)), ()):
                    if np.allclose(parts[j].matrix, leaf.matrix, rtol=0, atol=1e-7):
                        matches.append(j)
            if len(matches) > 1 or (matches and matches[0] in hinges):
                issue("duplicate_clip_hinge", i)
            elif matches:
                j = matches[0]
                hinges[j] = i
                exempt.add(tuple(sorted((i, j))))
                attach(i, j, 2)
                precedence.add((i, j))
        if p.part == "3937":
            matches = []
            side = next((h for h in ("L", "R") if np.array_equal(p.matrix, rotation(h))), None)
            if side:
                lids = (roof_lid(p, hand, deg) for hand, deg in ROOF_ROTATIONS if hand == side)
            else:
                lids = (
                    pivot_lid(p, deg)
                    for deg in (*TILT_ROTATIONS, 0)
                    if np.array_equal(p.matrix, rotation("B" if deg >= 0 else "F"))
                )
            # The hinge can be installed at any quarter turn with the
            # same relative bearing pose as the 70 degree rear-facing pair.
            if np.array_equal(p.matrix[:, 1], [0, 1, 0]) and not np.array_equal(p.matrix, rotation("F")):

                local = pivot_lid(p, -70)
                yaw = p.matrix @ rotation("F")
                lids = (*lids, replace(local, xyz=p.xyz + yaw @ (local.xyz - p.xyz), matrix=yaw @ local.matrix))
            for lid in lids:
                for j in ids.get(("3938", joint(lid.xyz)), ()):
                    if np.allclose(parts[j].matrix, lid.matrix, rtol=0, atol=1e-7) and np.allclose(
                        parts[j].xyz, lid.xyz, rtol=0, atol=1e-4
                    ):
                        matches.append(j)
            if len(matches) != 1 or matches[0] in hinges:
                issue("incomplete_tilt_hinge", i)
                continue
            j = matches[0]
            hinges[j] = i
            exempt.add(tuple(sorted((i, j))))
            attach(i, j, 2)
            precedence.add((i, j))
        if p.part == "60471":
            mates = []
            for degrees in HINGE_PITCHES:
                expected = locking_leaf(p, degrees)
                mates.extend(
                    j
                    for j in ids.get(("44567b", joint(expected.xyz)), ())
                    if np.allclose(parts[j].matrix, expected.matrix, atol=1e-7, rtol=0)
                )
            if not np.array_equal(p.matrix, np.eye(3)) or len(mates) != 1 or mates[0] in hinges:
                issue("incomplete_locking_hinge", i)
                continue
            j = mates[0]
            hinges[j] = i
            exempt.add(tuple(sorted([i, j])))
            attach(i, j, 2)
            precedence.add((i, j))
        if p.part == "3680":
            tops = ids.get(("3679", joint(p.xyz)), [])
            if len(tops) != 1 or normals[tops[0]] != normals[i]:
                issue("incomplete_turntable", i)
                continue
            j = tops[0]
            if j in turntables:
                issue("shared_turntable", i, j)
            turntables[j] = i
            exempt.add(tuple(sorted([i, j])))
            attach(i, j, 2)
            precedence.add((i, j))
        if p.part != "3700":
            continue
        if abs(p.matrix[0, 2]) < 0.99:
            # A stud-mounted Technic brick can have an unused hole.
            continue
        for d in ["R", "L"]:
            for size in (0, *RIMS_BY_SIZE):
                js = [i]
                for expected in wheel_parts(p, d, 0, size):
                    compatible = (expected.part,)
                    if expected.part in ROAD_RIMS:
                        compatible = RIMS_BY_SIZE[size]
                    elif expected.part == "15462":
                        # Either 5L shaft must engage both collars in the
                        # same position, with the same axis and wheel stack.
                        compatible = ("15462", "32073")
                    position = ints(expected.xyz)
                    matches = [j for part in compatible for j in ids.get((part, position), [])]
                    if (
                        len(matches) != 1
                        or not np.array_equal(parts[matches[0]].matrix, expected.matrix)
                        or not np.allclose(parts[matches[0]].xyz, expected.xyz, rtol=0, atol=1e-5)
                    ):
                        break
                    js.append(matches[0])
                if len(js) != (6 if size == 56 else 5):
                    continue
                if rolling.intersection(js):
                    issue("shared_axle", i)
                rolling.update(js)
                exempt.update(tuple(sorted(pair)) for pair in combinations(js, 2))
                for j in js[1:]:
                    normals[j] = (1, 0, 0) if d == "R" else (-1, 0, 0)
                _, axle, hub, tire, stop, *spacers = js
                wheels[i] = (hub, tire, stop, *spacers, axle) if size else (axle, hub, tire, stop)
                attach(i, axle, 2)
                attach(axle, hub, 2)
                attach(hub, tire, 2)
                attach(axle if size else hub, stop, 2)
                for collar in spacers:
                    attach(axle, collar, 2)
                    precedence.update(((tire, collar), (collar, axle)))
                if size:
                    # Lower the inboard bush into the chassis pocket. The
                    # axle slides through the outer collar and hub last.
                    normals[stop] = UP
                    precedence.update(((i, stop), (stop, hub), (hub, tire), (tire, axle)))
                else:
                    precedence.update(((i, axle), (axle, hub), (hub, tire), (hub, stop)))
    for i, p in enumerate(parts):
        if p.part == "60607" and i not in seated:
            issue("unseated_lattice", i)
        if p.part in ROAD_RIMS | WHEEL_SHAFTS and i not in rolling and backfill is True:
            # Separately mounted rims, shafts and collars require their own matching host.
            # Complete road wheel assemblies keep their original rules.
            from . import mechanical

            if p.part in mechanical.registry():
                mechanical.profile(p.part)
                mechanical_parts.add(i)
                continue
        if p.part in ROLLING and i not in rolling:
            issue("incomplete_wheel", i)
        if p.part == "3679" and i not in turntables:
            issue("missing_turntable_base", i)
        if p.part == "60470a" and i not in hinges:
            issue("unseated_clip", i)
        if p.part == "3938" and i not in hinges:
            issue("incomplete_tilt_hinge", i)
        if p.part == "44567b" and i not in hinges:
            issue("missing_locking_hinge", i)
        if p.part == "14418" and i not in ball_joints:
            issue("missing_ball", i)
    lanterns = handle_clip.wall_lanterns(parts) if backfill else {}
    lamp_clips = {clip for clip, _, _ in lanterns.values()}
    pulls = {}
    glazing = {}
    if mechanical_parts:
        # Preserve the single-plate fixture. With both ends seated, use
        # ordinary clutch edges and keep every surface test enabled.
        spans = {
            i
            for i in mechanical_parts
            if parts[i].part in {"18838", "6039"}
            and normals[i] == UP
            and all(
                (ints(parts[i].xyz + parts[i].matrix @ s), UP) in studs
                for s in mechanical.profile(parts[i].part).sockets
            )
        }
        pulls = mechanical.connections(parts, mechanical_parts - stem_hosts.keys() - spans - sleeves - pins.keys() - doors.keys() - diagonal.keys() - roof_clips.keys() - lamp_clips, issue)
        for wall, (clip, lamp, glass) in lanterns.items():
            h = parts[wall]
            site = joint(h.xyz + h.matrix @ [0, 10, -10]), joint(-h.matrix[:, 2])
            if site in sockets:
                issue("occupied_connector", wall, clip)
            pulls[wall, clip] = tuple(-h.matrix[:, 2])
            pulls[clip, lamp] = tuple(-h.matrix[:, 2])
        for child, host in diagonal.items():
            pulls[host, child] = UP
        for pin, eyes in pins.items():
            for eye in eyes:
                pulls[eye, pin] = tuple(-parts[pin].matrix[:, 1])
        for child, host in stem_hosts.items():
            pulls[host, child] = (0, -1, 0)
        for a, b in pulls:
            if a in handles.values():
                issue("occupied_connector", a, b)
            if mechanical.registry().get(parts[b].part, {}).get("kind") == "integral_glazing":
                glazing[a] = [b]
            attach(a, b)
            precedence.add((a, b))
            exempt.add(tuple(sorted((a, b))))
    for handle, (left, right) in shutters.items():
        for host, dx in ((left, 1), (right, -1)):
            attach(host, handle)
            precedence.add((host, handle))
            pulls[host, handle] = (dx, 0, 0)
            exempt.add(tuple(sorted((host, handle))))
    # Only explicitly paired mechanisms can bypass the surface check.
    mechanisms = exempt.copy()
    for wall, (clip, lamp, glass) in lanterns.items():
        mechanisms.discard(tuple(sorted((wall, clip))))
        mechanisms.discard(tuple(sorted((glass, lamp))))
    for child, host in diagonal.items():
        mechanisms.discard(tuple(sorted((host, child))))
    for handle, hosts in shutters.items():
        for host in hosts:
            mechanisms.discard(tuple(sorted((host, handle))))
    for pin, eyes in pins.items():
        for eye in eyes:
            mechanisms.discard(tuple(sorted((eye, pin))))
    for child, host in stem_hosts.items():
        mechanisms.discard(tuple(sorted((host, child))))
    # Use the ordinary test unless the full collar mesh passed with aligned bar facets.
    for child, host in handles.items():
        clip, bar = (child, host) if child in roof_clips else (host, child)
        if not handle_clip.seated_bar_clear(parts[clip], parts[bar]):
            mechanisms.discard(tuple(sorted((host, child))))
    # The fitted window uses full mesh checks even between the panes and frame.
    for frame, panes in frames.items():
        for pane in panes:
            mechanisms.discard(tuple(sorted((frame, pane))))
    # Allow shared bounding boxes only for concentric arcs and pupils.
    nested = defaultdict(set)
    for i, p in enumerate(parts):
        if p.part == "11833":
            for j in ids.get(("18674", joint(p.xyz)), ()):
                if normals[i] == normals[j] and np.linalg.norm(p.xyz - parts[j].xyz) < 1e-5:
                    nested[i].add(j)
                    exempt.add(tuple(sorted((i, j))))
        if p.part == "43898":
            # A centred round plate fits inside the hollow 3x3 dish.
            for j in ids.get(("4073", joint(p.xyz + p.matrix[:, 1] * 8)), ()):
                if normals[i] == normals[j]:
                    nested[i].add(j)
                    exempt.add(tuple(sorted((i, j))))
        if p.part not in ("27925", "79393"):
            continue
        origin = p.xyz
        if p.part == "27925":
            origin = p.xyz + p.matrix @ [-10, 0, 10]
            for q in ids.get(("79393", joint(origin)), ()):
                if np.allclose(p.matrix, parts[q].matrix, atol=1e-7, rtol=0) and np.allclose(
                    origin, parts[q].xyz, atol=0.0001, rtol=0
                ):
                    nested[q].add(i)
                    exempt.add(tuple(sorted((q, i))))
        for j in (j for tile in EYE_TILES for j in ids.get((tile, joint(origin)), ())):
            if normals[i] == normals[j] and np.allclose(origin, parts[j].xyz, atol=0.0001, rtol=0):
                nested[i].add(j)
                exempt.add(tuple(sorted((i, j))))
    # Only the tips of the small leaves turn up above the stud plane.
    # A centered five-petal flower fits within their clear central aperture.
    for i, p in enumerate(parts):
        if p.part != "32607":
            continue
        for j in ids.get(("24866", joint(p.xyz - p.matrix[:, 1] * 8)), ()):
            if normals[i] == normals[j]:
                exempt.add(tuple(sorted((i, j))))
    detail = {
        i: bodies[i].segments(p)
        for i, p in enumerate(parts)
        if p.part in RECESSES
        or p.part in BALLS
        or p.part == "14418"
        or p.part in BRACKETS
        or p.part == "36840"
        or p.part in HINGES
        or p.part in FAIRINGS
        or p.part
        in (
            "6081",
            "26047",
            "48336",
            "60470a",
            "3937",
            "3938",
            "6267",
            "85984",
            "13547",
            "32803",
            "24201",
            "48092",
            "5152",
            "27507",
            "80015",
            "35787",
            "35789",
        )
        or p.part
        in ("3565", "4070", "6148", "27261", "32607", "30176", "6255", "47397", "47398", "87747")
    }
    withdrawal = {child: vector for (_, child), vector in pulls.items()}

    def clears_neighbor(i, j):
        # A curved shell can surround the support below its host. Require
        # separation at rest AND along the full withdrawal ray for non-mates.
        from .contact import contact

        if i not in withdrawal:
            i, j = j, i
        return (
            i in withdrawal
            and not contact(parts[i], parts[j])
            and not contact(parts[i], parts[j], withdrawal[i])
        )

    recessed = _recessed_fits(parts, studs, sockets, normals)
    recessed.update(_mesh_clearances(parts, boxes, normals, grid, wedges))
    arch_order = set()
    # Rounded rims, window reveals and foliage have empty space inside
    # their boxes. Require both clear meshes and an ordered insertion ray.
    for i, moving in enumerate(parts):
        if moving.part == "32607" and normals[i][1] == 0:
            neighbors = {"3741a"}
        elif moving.part in {"36841", "3069b"} and (i in masonry or i in tiles):
            neighbors = {"4073", "30565"}
        elif moving.part == "29120" and i in tiles and axial(moving.matrix):
            neighbors = {"3299"}
        elif moving.part == "85984" and normals[i] == UP and i in turned:
            neighbors = {"54200"}
        else:
            continue
        for j, other in enumerate(parts):
            if other.part not in neighbors or not overlaps(boxes[i], boxes[j]):
                continue
            if other.part == "54200" and normals[j][1] != 0:
                continue
            from .contact import contact

            if not contact(moving, other) and not contact(moving, other, normals[i]):
                recessed.add(tuple(sorted((i, j))))
                arch_order.add((j, i))
    for i in doors:
        if parts[i].part != "6105":
            continue
        for j, other in enumerate(parts):
            if i == j or normals[j] != UP or not overlaps(boxes[i], boxes[j]):
                continue
            from .contact import contact

            if not contact(parts[i], other) and not contact(other, parts[i], UP):
                recessed.add(tuple(sorted((i, j))))
    exempt.update(recessed)
    clearances = []
    tested = set()
    for bucket in grid.values():
        for i, j in combinations(bucket, 2):
            if (i, j) in tested or (i, j) in exempt:
                continue
            tested.add((i, j))
            if not overlaps(boxes[i], boxes[j]):
                continue
            wheel, arch = (
                (parts[i], parts[j]) if parts[j].part in WHEEL_ARCHES else (parts[j], parts[i])
            )
            if arch.part in WHEEL_ARCHES and wheel.part in WHEEL_ENVELOPES:
                gap = wheel_clearance(wheel, arch)
                clearances.append(gap)
                if gap > 0.05:
                    continue
            if i in detail or j in detail:
                if not any(
                    a.intersects(b)
                    for a in detail.get(i, (bodies[i],))
                    for b in detail.get(j, (bodies[j],))
                ):
                    continue
            elif (i in turned or j in turned) and not bodies[i].intersects(bodies[j]):
                continue
            # A rounded window nests inside the arch. Check the actual
            # surfaces and the arch's insertion path, then order it last.
            if {parts[i].part, parts[j].part} == {"30044", "3659"}:
                from .contact import contact

                cap, window = (i, j) if parts[i].part == "3659" else (j, i)
                if (
                    normals[cap] == normals[window] == UP
                    and not contact(parts[cap], parts[window])
                    and not contact(parts[cap], parts[window], UP)
                ):
                    arch_order.add((window, cap))
                    exempt.add((i, j))
                    continue
            if mechanical_parts and clears_neighbor(i, j):
                continue
            issue("collision", i, j)
    studgrid = defaultdict(list)
    for (point, d), i in studs.items():
        j = sockets.get((point, d))
        if j is not None:
            attach(i, j)
            precedence.add((i, j))
        # Unmated studs may remain visible or project into a registered recess.
        tilted = max(map(abs, d)) < 1
        if tilted:
            shape = Body(
                np.asarray(point) + 2 * np.asarray(d), parts[i].matrix, np.array([5.9, 2.0, 5.9])
            )
            lo, hi = shape.box()
            box = tuple(lo) + tuple(hi)
        else:
            lo = tuple(x + min(0, m * 4) if m else x - 5.9 for x, m in zip(point, d))
            hi = tuple(x + max(0, m * 4) if m else x + 5.9 for x, m in zip(point, d))
            box = lo + hi
            shape = None
        seen = set()
        for pos in cells(lo, hi):
            for q in grid.get(pos, ()):
                if q in (i, j) or q in seen or not overlaps(box, boxes[q]):
                    continue
                if tuple(sorted((i, q))) in recessed:
                    continue
                if q in shutters and i in shutters[q] and d != UP:
                    if j is not None:
                        issue("occupied_connector", i, q, j)
                    continue
                if (i, q) in pulls and mechanical.registry().get(parts[q].part, {}).get("kind") == "dual_pin":
                    # The fairing spans the stud boxes. Its exact two-pin fixture
                    # checks the whole brick, including studs, along the pull.
                    # Check the installed meshes without collar compression.
                    from .contact import contact

                    if not contact(parts[i], parts[q]):
                        continue
                if (i, q) in pulls and parts[i].part in {"3024", "3626b", "3062b"}:
                    # These hosts have one stud. The pinned attachment consumes it.
                    if j is not None:
                        issue("occupied_connector", i, q, j)
                    continue
                if q in mechanical_parts and clears_neighbor(q, i):
                    continue
                if j is not None and (turntables.get(q) == j or j in nested.get(q, ())):
                    continue
                seen.add(q)
                if (tilted or q in turned or q in detail) and not any(
                    b.intersects(shape or Body.from_bounds(lo, hi))
                    for b in detail.get(q, (bodies[q],))
                ):
                    continue
                p = parts[q]
                # The curved brick's box includes empty space between its
                # sockets. Check the whole plate, including the extra studs.
                if p.part == "48092" and parts[i].part == "30565" and normals[q] == d == UP:
                    from .contact import contact

                    if not contact(p, parts[i]) and not contact(p, parts[i], UP):
                        continue
                # A tire's bounding box may contain the studs of the beveled arch.
                # Test the entire rotating envelope against the mesh, including studs.
                if (
                    p.part in WHEEL_ENVELOPES
                    and parts[i].part in WHEEL_ARCHES
                    and wheel_clearance(p, parts[i]) > 0.05
                ):
                    continue
                if p.part == "5906" and normals[q] == d:
                    loc = p.matrix.T @ (np.array(point) - p.xyz)
                    if np.allclose(loc, [0, 40, 0], atol=0.001):
                        continue
                if p.part in ("2423", "2417", "4728") and normals[q] == d:
                    # Only the stem and molded tube sites extend to the bottom.
                    # At a full stud away there is clearance under the petals.
                    loc = p.matrix.T @ (np.array(point) - p.xyz)
                    spec = profile(p.part)
                    if abs(loc[1] - spec.high[1]) < 0.001 and all(
                        max(abs(loc[0] - sx), abs(loc[2] - sz)) >= 19.99
                        for sx, _, sz in spec.sockets
                    ):
                        continue
                if p.part in CLEAR_ROWS and normals[q] == d:
                    loc = p.matrix.T @ (np.array(point) - p.xyz)
                    spec = profile(p.part)
                    row = (loc[2] - spec.low[2] - 10) / 20
                    if (
                        abs(loc[1] - spec.high[1]) < 0.02
                        and abs(row - round(row)) < 1e-5
                        and round(row) in CLEAR_ROWS[p.part]
                        and abs(loc[0]) <= spec.high[0] - 9.99
                    ):
                        continue
                issue("blocked_stud", i, q)
            for q, other, other_shape in studgrid[pos]:
                if q != i and overlaps(box, other):
                    if (tilted or other_shape) and not (
                        shape or Body.from_bounds(lo, hi)
                    ).intersects(other_shape or Body.from_bounds(other[:3], other[3:])):
                        continue
                    issue("stud_collision", i, q)
            studgrid[pos].append((i, box, shape))
    if backfill:
        # Upright fixtures still need their own real supporting stud.
        # Fixed connector poses are checked separately against their one allowed host.
        mounted = {j for site, j in sockets.items() if site in studs and studs[site] != j}
        mounted.update(handles)
        floor = max(box[4] for box in boxes)
        # A vertical chain can be pressed onto two outward-facing studs in
        # one motion. A loose end cannot hold the modeled straight pose.
        for i, p in enumerate(parts):
            if p.part == "30104" and normals[i] != UP:
                anchors = [
                    studs.get((ints(p.xyz + p.matrix @ socket), normals[i]))
                    for socket in supported(p.part).sockets
                ]
                if len(anchors) != 2 or any(j is None or j == i for j in anchors):
                    issue("missing_chain_anchor", i)
            if i in foundations:
                continue
            if i in shutters:
                continue
            if p.part in {"6082", "23996"} and abs(boxes[i][4] - floor) < 0.05 and normals[i] == UP:
                continue
            if p.part not in APPROVED and i not in mechanical_parts and i not in mounted:
                issue("missing_backfill_support", i)
    surfaces = None
    if not errors:
        from .contact import inspect

        surfaces = inspect(parts, mechanisms, issue)
    # Off-grid parts need a real bearing, locking hinge or a verified leaf stem.
    free = turned.difference(stem_hosts)
    # A clip on a tilted subassembly must trace back to a real pivot.
    # Its handle cannot certify the supporting assembly's own rotation.
    roots = turntables.keys() | hinges.keys() | ball_joints.keys()
    roots.difference_update(child for child, host in handles.items() if host in turned)
    for i in masonry | set(roof_clips.values()):
        seat = joint(parts[i].xyz + [0, 24 if i in masonry and parts[i].part != "36841" else 8, 0]), UP
        if sockets.get(seat) == i and studs.get(seat) in adj[i]:
            roots.add(i)
        else:
            issue("missing_pivot", i)
    roots.update(diagonal)
    roots.update(shutters)
    roots.update(child for host, child in pulls if (parts[host].part, parts[child].part) == ("14704", "2736"))
    queue = list(turned.intersection(roots))
    free.difference_update(queue)
    for i in queue:
        for j in adj[i]:
            if j in free:
                free.remove(j)
                queue.append(j)
    sprays = leaf_sprays(free, parts, adj, studs)
    for spray in sprays:
        free.difference_update(spray)
    if free:
        issue("missing_pivot", min(free))
    groups = components(adj)
    if len(groups) > 1:
        issue("disconnected", *[g[0] for g in groups[1:9]])
    ground, anchors, center, margin = support(
        parts, boxes, bodies, turned, foundations, mechanical_parts, normals, issue
    )
    # Opposing wall faces can block horizontal insertion across a courtyard.
    # First seat the wedge on its only stud, then lower both pieces together.
    side_pairs = {
        j: i for i, j in precedence
        if parts[j].part in {"29119", "29120"} and normals[j][1] == 0
        and parts[i].part == "87087" and normals[i] == UP
        and len(adj[j]) == 1 and tuple(sorted((i, j))) in recessed
    }
    for i, j in precedence:
        studs_needed = {"87087": 1, "gds-90140": 2}.get(parts[i].part)
        if not studs_needed or parts[j].part != "85984" or normals[i] != UP:
            continue
        if normals[j][1] == 0 and adj[j] == {i: studs_needed}:
            from .contact import contact

            if not contact(parts[j], parts[i]) and not contact(parts[j], parts[i], normals[j]):
                side_pairs[j] = i
    # The side tiles on an outside corner face the opposite wall. Assemble
    # them on the support before placing it, along with the stepped slope.
    corners = {}
    for slope, post in list(side_pairs.items()):
        if parts[post].part != "gds-90140":
            continue
        trim = [j for j in adj[post] if parts[j].part == "3070b" and normals[j][1] == 0]
        if len(trim) != 2:
            continue
        from .contact import contact

        if all(adj[j] == {post: 1} and not contact(parts[j], parts[post], normals[j])
               and not contact(parts[j], parts[slope], normals[j]) for j in trim):
            corners[post] = (slope, *sorted(trim))
            del side_pairs[slope]
    grouped_trim = {j for group in corners.values() for j in group}
    weak = bridges(adj) if len(groups) == 1 else []
    order = []
    if (
        planning
        and all(e[0] in ("disconnected", "balance") for e in errors)
        # The single-frame solver reports spurious cycles across ball mounts.
        # Repair disconnected groups first, then plan the joined assembly.
        and (not ball_joints or len(groups) == 1)
        and any(m != UP for i, m in enumerate(normals) if i not in mechanical_parts)
    ):
        cycle = []
        # The socket withdraws along the positive bar axis, opposite the
        # usual plate removal direction. Use the measured pull for planning.
        # Side-mounted clip bars slide along the bar instead of through the base.
        # Inverted reed tips also lift off vertically from above the water.
        normals = [
            UP if i in side_pairs or i in grouped_trim else
            joint(withdrawal[i])
            if i in rod_parts or i in stem_hosts or (i in withdrawal and parts[i].part == "30374")
            else d
            for i, d in enumerate(normals)
        ]
        # Clearance constraints are ordering edges only, never clutch links.
        dependencies = precedence | arch_order
        if ball_joints and len(groups) == 1:
            order = articulated_sequence(
                adj, ball_joints, boxes, normals, dependencies, exempt, cycle, bodies, detail, issue
            )
        else:
            order = sequence(boxes, normals, dependencies, exempt, cycle, bodies)
        if len(order) != n:
            for loop in cycle:
                issue("insertion_cycle", *loop[:24])
    elif planning and not errors:
        # For all-upright parts contact dependencies strictly increase in height.
        # Sorting by the bottom plane also places every vertical obstruction last.
        order = sorted(
            range(n),
            key=lambda i: (-boxes[i][4], parts[i].part == "3679", boxes[i][2], boxes[i][0], i),
        )
    plan = None
    if planning and not errors:
        from .assembly import NoSequence, Planner, Sequence

        try:
            solver = Planner(
                parts,
                adj,
                precedence,
                turntables | hinges | side_pairs,
                ball_joints,
                wheels,
                order,
                {**frames, **glazing, **lanterns, **corners},
                pulls=pulls,
            )
            operations = solver.plan() if replay is None else replay
            plan = solver.verify(operations)
            order = Sequence(operations)
            if replay is not None and order != list(range(n)):
                issue("invalid_replay_order")
        except NoSequence as exc:
            issue("no_connected_sequence", *exc.args)
            order = []
    pivots = turntables.keys() | hinges.keys() | ball_joints.keys() | seated
    result = dict(
        valid=not errors,
        exportable=bool(not errors and not weak and plan and surfaces),
        surfaces=surfaces,
        assembly=plan,
        parts=n,
        types=len({(p.part, p.color) for p in parts}),
        components=len(groups),
        group_sizes=[len(g) for g in groups[:20]],
        joints=sum(len(row) for row in adj) // 2,
        stud_contacts=len(precedence)
        - len(pulls)
        - sum(1 for a, b in precedence if (parts[b].part in ROLLING and b not in mechanical_parts) or b in pivots),
        clutch_points=sum(sum(row.values()) for row in adj) // 2
        - sum(2 for a, b in precedence if (parts[b].part in ROLLING and b not in mechanical_parts) or b in pivots),
        locking_hinges=sum(parts[i].part == "44567b" for i in hinges),
        clip_hinges=len(handles) + sum(parts[i].part == "60470a" for i in hinges),
        tilt_hinges=sum(parts[i].part == "3938" for i in hinges),
        lattice_frames=len(frames),
        ball_joints=len(ball_joints),
        joint_pairs=list(hinges.items()) + list(ball_joints.items()) + list(handles.items()),
        pivots=len(turntables),
        leaf_sprays=len(sprays),
        vertical_rotors=sum(normals[i] != UP for i in turntables),
        min_arch_clearance_ldu=round(min(clearances), 3) if clearances else None,
        wheel_sets=sum(p.part in TIRES for p in parts),
        ground_y_ldu=ground,
        support_parts=len(anchors),
        center_xz_ldu=[round(k, 2) for k in center],
        stability_margin_ldu=round(margin, 2),
        weak_links=weak,
        errors=errors,
    )
    if mechanical_parts:
        kinds = {
            i: "bar_socket" if i in pins else hollow_studs.kind(parts[host].part)
            if i in stem_hosts
            else mechanical.mount_entry(parts[host].part, parts[i].part)["kind"]
            for host, i in pulls if i not in shutters
        }
        result["mechanical_connections"] = dict(Counter(kinds.values()))
        loose = sorted(i for i, kind in kinds.items() if kind in mechanical.LOOSE)
        if loose:
            result["loose_display_parts"] = loose
            result["clutch_points"] -= len(loose)
    return result, groups, order, adj


def articulated_sequence(
    adj, pins, boxes, normals, precedence, exempt, cycle, bodies, detail, issue
):
    """Build each socket panel off the model, then press it onto its stem.

    A socket's studs point *into* the body. Following those studs when
    attaching the socket to the stem would push the panel through its support.
    Require an independent, unobstructed approach for the complete panel.
    """
    graph = [set(row) for row in adj]
    for sock, ball in pins.items():
        graph[sock].remove(ball)
        graph[ball].remove(sock)
    chunks = components(graph)
    socket_ids = set(pins)
    roots = [chunk for chunk in chunks if not socket_ids.intersection(chunk)]
    if len(roots) != 1 or len(chunks) != len(pins) + 1 or not set(pins.values()) <= set(roots[0]):
        issue("unsupported_ball_chain", min(pins))
        return []
    order = []
    for group in sorted(chunks, key=lambda ids: ids != roots[0]):
        index = {j: i for i, j in enumerate(group)}

        def restrict(edges, index=index):
            return {(index[a], index[b]) for a, b in edges if a in index and b in index}

        failure = []
        local = sequence(
            [boxes[j] for j in group],
            [normals[j] for j in group],
            restrict(precedence),
            restrict(exempt),
            failure,
            [bodies[j] for j in group],
        )
        if len(local) != len(group):
            cycle.extend([group[k] for k in loop] for loop in failure)
            return []
        if order:
            sock = next(iter(socket_ids.intersection(group)))
            motion = np.asarray(normals[sock])
            axis = int(np.argmax(np.abs(motion)))
            plane = axis if motion[axis] > 0 else axis + 3
            border = min(boxes[j][plane] * motion[axis] for j in order)
            for i in group:
                if normals[i] != normals[sock]:
                    issue("unsupported_ball_panel", i)
                    return []
                for b in detail.get(i, (bodies[i],)):
                    # Each moving part has a local y axis parallel to insertion.
                    reach = max(0.0, b.center[axis] * motion[axis] - border)
                    sweep = Body(b.center - motion * reach / 2, b.axes, b.half + [0, reach / 2, 0])
                    lo, hi = sweep.box()
                    box = (*lo, *hi)
                    for j in order:
                        if (i == sock and j == pins[sock]) or not overlaps(box, boxes[j]):
                            continue
                        if any(sweep.intersects(v) for v in detail.get(j, (bodies[j],))):
                            issue("blocked_ball_panel", i, j)
                            return []
        order.extend(group[i] for i in local)
    return order


def sequence(boxes, normals, precedence, exempt, cycle=None, bodies=None):
    """Order by attachment dependency and insertion ray clearance. No approach
    through an already placed body. A loose subassembly may need to be held."""
    n = len(boxes)
    needs = [set() for _ in boxes]
    for i, j in precedence:
        needs[j].add(i)
    # Upright parts withdraw upward. Horizontal accessories withdraw outward.
    # Testing all pairs is unnecessary. Bin by the plane normal to the motion.
    # A single clip can introduce an insertion direction absent from the
    # fixed hinge tables. Use its actual orthonormal local frame.
    extra = {}
    for normal, body in zip(normals, bodies or ()):
        if max(map(abs, normal)) < 1 and joint(-np.asarray(normal)) not in PITCH_BY_NORMAL:
            pitch = body.axes
            if joint(pitch[:, 1]) == normal:
                pitch = pitch @ np.diag([1, -1, -1])
            extra.setdefault(normal, pitch)
    for axis, pitch in enumerate(
        [
            None,
            None,
            None,
            *HINGE_PITCHES.values(),
            *(m for k, m in (TILT_ROTATIONS | CLIP_ROTATIONS).items() if k not in HINGE_PITCHES),
            *ROOF_ROTATIONS.values(),
            *extra.values(),
        ]
    ):
        if pitch is not None:
            # Project into the hinge plane so insertion follows the tilted
            # stud axis. Avoid treating its y and z components independently.
            normal = joint(-pitch[:, 1])
            moving = [i for i in range(n) if normals[i] == normal]
            if not moving:
                continue
            frame = []
            for body in bodies:
                center = pitch.T @ body.center
                ext = np.abs(pitch.T @ body.axes) @ body.half
                frame.append(tuple(center - ext) + tuple(center + ext))
            axis = 1
        else:
            frame = boxes
            moving = [i for i in range(n) if abs(normals[i][axis]) == 1]
        if not moving:
            continue
        a, b = (axis + 1) % 3, (axis + 2) % 3
        plane = defaultdict(list)

        def bins(box, a=a, b=b):
            return product(
                range(math.floor((box[a] + 0.05) / 40), math.floor((box[a + 3] - 0.05) / 40) + 1),
                range(math.floor((box[b] + 0.05) / 40), math.floor((box[b + 3] - 0.05) / 40) + 1),
            )

        for j, box in enumerate(frame):
            for key in bins(box):
                plane[key].append(j)
        for i in moving:
            box = frame[i]
            s = normals[i][axis] if frame is boxes else -1
            for j in {m for key in bins(box) for m in plane[key]}:
                if i == j or (min(i, j), max(i, j)) in exempt:
                    continue
                z = frame[j]
                if (
                    box[a] >= z[a + 3] - 0.05
                    or box[b] >= z[b + 3] - 0.05
                    or z[a] >= box[a + 3] - 0.05
                    or z[b] >= box[b + 3] - 0.05
                ):
                    continue
                if (s == 1 and z[axis] >= box[axis + 3] - 0.05) or (
                    s == -1 and z[axis + 3] <= box[axis] + 0.05
                ):
                    needs[j].add(i)
    ready = []

    def offer(i):
        if not needs[i]:
            heapq.heappush(ready, (-boxes[i][4], normals[i] != UP, boxes[i][2], boxes[i][0], i))

    consumers = [[] for _ in boxes]
    for i, row in enumerate(needs):
        for j in row:
            consumers[j].append(i)
        offer(i)
    order = []
    while ready:
        i = heapq.heappop(ready)[-1]
        order.append(i)
        for j in consumers[i]:
            needs[j].remove(i)
            offer(j)
    if len(order) < n and cycle is not None:
        seen = set()
        for j, row in enumerate(needs):
            if not row or j in seen:
                continue
            first = j
            trail = {}
            while first not in trail and first not in seen:
                trail[first] = len(trail)
                first = min(needs[first])
            if first in trail:
                cycle.append(list(trail)[trail[first] :])
            seen.update(trail)
    return order


def validate(parts):
    report = analyze(parts)[0]
    return dict(report, valid=report["exportable"])
