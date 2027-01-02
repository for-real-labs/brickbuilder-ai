"""Export only a revalidated plan with exact replay, inventory and an offline step viewer."""

import base64
import csv
import gzip
import html
import json
import tempfile
from collections import Counter
from functools import lru_cache
from pathlib import Path

import numpy as np

from .assembly import remap
from .audit import replay_files, verify
from .instructions import check_steps, instructions, viewer_steps
from .ldraw import bounds, geometry, load, lookup, palette
from .motion import has_closed_lid, open_lid
from .parts import BALLS, BRACKETS, PLANTS, ROAD_RIMS, ROLLING, profile
from .paths import write_json
from .physical import UP, analyze, axial, ints
from .render import render, views


@lru_cache(maxsize=256)
def title(part):
    first = lookup(part + ".dat").open(encoding="utf8", errors="replace").readline()[2:].strip()
    if first.startswith("~Moved to"):
        return title(first.split()[-1])
    return " ".join(first.lstrip("~=").split())


def color_name(c):
    return palette()[c][0].replace("_", " ")


def placement_labels(parts):
    from .articulated import compound

    joints = compound(parts)
    if not joints:
        from . import handle_clip, hollow_studs
        from .mechanical import diagonal_windows, door_inserts, registry, sleeve_pins

        lamps = {}
        for clip, body, insert in handle_clip.wall_lanterns(parts).values():
            lamps[clip] = "Seat the shaft in the hollow wall stud with the claw upright"
            lamps[body] = "Clip the lantern handle into the claw"
            lamps[insert] = "Press the round brick into the lantern from below"
        windows = diagonal_windows(parts)
        roof = handle_clip.diagonal_clips(parts, lambda *_: None)
        doors = door_inserts(parts)
        pins = sleeve_pins(parts)
        eyes = {j for group in pins.values() for j in group}
        shutters = hollow_studs.suspended_handles(parts)
        inserts = hollow_studs.joints(parts, lambda *_: None)

        # Standalone axle mounts and wheel stacks use the same part IDs.
        poses = {
            (p.part, tuple(p.xyz.round(5)), tuple(p.matrix.round(6).flat))
            for p in parts
        }
        labels = []
        for i, p in enumerate(parts):
            if i in lamps:
                labels.append(lamps[i])
                continue
            if p.part in {"36841", "52107", "4733", "85984"} and abs(abs(p.matrix[0, 0]) - 2**-0.5) < 1e-7:
                labels.append({
                    "36841": "Set the bracket at 45° on the round plate, flange outward",
                    "4733": "Turn the four side studs diagonally",
                    "52107": "Center the underside pin in the open top stud of the 4733",
                    "85984": "Press the sloping sill over both studs with its low edge outward",
                }[p.part])
                continue
            if p.part in {"29119", "29120"} and abs(p.matrix[1, 0]) == 1:
                labels.append("Seat the recessed end on the side stud. Match the tapered tip to the view.")
                continue
            if p.part == "93273" and abs(p.matrix[1, 0]) == 1:
                labels.append("Seat the center post inside the hollow side stud at 45°"
                              if not axial(p.matrix) else "Center the curved face across the two side studs")
                continue
            if i in windows:
                labels.append(f"Center the frame at 45° on the top stud of {parts[windows[i]].part}")
                continue
            if i in roof:
                labels.append("Snap the clip onto the 26047 bar at 70°")
                continue
            if i in roof.values():
                labels.append("Set the round plate at 45° with its handle facing out")
                continue
            if p.part == "87087" and abs(abs(p.matrix[0, 0]) - 2**-0.5) < 1e-7:
                labels.append("Turn the side stud diagonally outward at 45°")
                continue
            if p.part in {"3069b", "63864"} and abs(abs(p.matrix[0, 1]) - 2**-0.5) < 1e-7:
                labels.append("Center the tile on the diagonal support")
                continue
            if i in doors:
                labels.append(f"Seat both hinge pins in the {parts[doors[i]].part} holder")
                continue
            if i in shutters:
                labels.append("Seat the handle ends in the facing 87087 studs · tilt 22.5° outward from vertical")
                continue
            if p.part == "80326":
                labels.append("Clip the flag to the top of the pole with both clips engaged")
                continue
            if i in pins:
                labels.append("Slide the 3L bar through the three aligned 4081b eyes")
                continue
            if i in eyes:
                labels.append("Align the side eye with the 3L pivot bar")
                continue
            if i in inserts and p.part in {"30374", "87994"}:
                labels.append(f"Slide the bar into the open stud of {parts[inserts[i]].part}")
                continue
            mounted = False
            if p.part in ROLLING and (entry := registry().get(p.part)):
                r = p.matrix @ np.reshape(entry["rotation"], (3, 3)).T
                origin = p.xyz - r @ entry["offset"]
                mounted = (
                    entry["host"],
                    tuple(origin.round(5)),
                    tuple(r.round(6).flat),
                ) in poses
            labels.append(label(p, standalone=mounted))
        return labels
    cues = [[] for p in parts]
    for (a, b), fit in joints.items():
        kind = fit["kind"].replace("_", " ")
        for i, j in ((a, b), (b, a)):
            cues[i].append(f"{kind} with {parts[j].part}")
    return [
        " · ".join(row) if row else "Align studs and sockets as shown" for row in cues
    ]


def label(p, *, standalone=False):
    from .mechanical import registry

    if p.part == "6039":
        return "Center the octagonal cone over the support shown"
    if p.part == "18838":
        return "Align the end sockets of the raised arch with the supports shown"
    if p.part == "37762":
        return "Slide the socket onto the exposed bar or previous rod segment shown"
    if p.part == "26047" and not np.array_equal(p.matrix[:, 1], [0, 1, 0]):
        return "Snap the handle into the clip at the angle shown"
    if (p.part not in ROLLING or standalone) and (entry := registry().get(p.part)):
        return f"Fit to {entry['host']} using the {entry['kind'].replace('_', ' ')} shown in the view"
    spec = profile(p.part)
    a = p.xyz + p.matrix @ spec.low
    b = p.xyz + p.matrix @ spec.high
    lo = np.minimum(a, b)
    hi = np.maximum(a, b)
    norm = ints(-p.matrix[:, 1])
    if p.part == "27261" and norm == UP and axial(p.matrix):
        x, _, z = (spec.sockets @ p.matrix.T + p.xyz).min(axis=0)
        facing = {(0, 1): "front", (0, -1): "rear", (-1, 0): "left", (1, 0): "right"}
        direction = tuple(ints(-p.matrix[:, 2])[::2])
        return f"X {x / 20:g} · Z {z / 20:g} · Y {-p.xyz[1] / 8 - 1:g} · toes toward {facing[direction]}"
    if p.part == "35789" and norm == UP:
        x, y, z = (spec.sockets @ p.matrix.T + p.xyz).min(axis=0)
        return f"X {x / 20:g} · Z {z / 20:g} · Y {-y / 8:g} · fit rounded lip over tire"
    if p.part == "60470a":
        angle = np.degrees(np.arctan2(p.matrix[2, 1], p.matrix[1, 1]))
        if angle == 0:
            return "Snap both clips onto the handle · set the lid level"
        return f"Snap both clips onto the handle · set {abs(angle):g}° {'down' if angle < 0 else 'up'} toward the front"
    if p.part == "3938":
        if abs(p.matrix[0, 1]) > 1e-5:
            pitch = np.degrees(np.arccos(p.matrix[1, 1]))
            return f"Fit the roof hinge lid at {pitch:g}° rising toward {'right' if p.matrix[0, 1] > 0 else 'left'}"
        pitch = np.degrees(np.arctan2(p.matrix[2, 1], p.matrix[1, 1]))
        return f"Clip on hinge lid · lean {abs(pitch):g}° toward {'rear' if pitch > 0 else 'front'}"
    if p.part == "60607":
        return "Seat the two end pins in the frame and close the lattice pane"
    if p.part == "60471":
        return f"Fixed hinge at X {(p.xyz[0] - 10) / 20:g} · Z {p.xyz[2] / 20:g} · Y {-hi[1] / 8:g} · fingers toward rear"
    if p.part == "44567b":
        pitch = np.degrees(np.arctan2(p.matrix[2, 1], p.matrix[1, 1]))
        return f"Snap into the dual fingers · set {pitch:g}° down toward rear"
    if 0 < p.matrix[1, 1] < 1:
        return "Press perpendicular to the sloping panel · follow the 3D view"
    directions = {
        (1, 0, 0): "right",
        (-1, 0, 0): "left",
        (0, 0, 1): "front",
        (0, 0, -1): "rear",
        (0, -1, 0): "up",
        (0, 1, 0): "down",
    }
    face = directions[norm]
    if p.part in BALLS:
        x, _, z = (spec.sockets @ p.matrix.T + p.xyz).min(axis=0)
        return f"X {x / 20:g} · Z {z / 20:g} · Y {-p.xyz[1] / 8 - 1:g} · ball points to the rear"
    if p.part == "14418":
        return "Fit the socket on this panel. It snaps onto the ball in the join step"
    if p.part == "87747":
        return f"Insert the blade pin through the open stud on the {face} face · curve the tip down"
    if p.part == "15279":
        return f"Seat the stem on the crown stud · X {p.xyz[0] / 20:g} · Z {p.xyz[2] / 20:g} · match the curl in the view"
    if not axial(p.matrix):
        import math

        axis = ints(-p.matrix[:, 1])
        unit = np.array([axis[2], 0, -axis[0]]) if norm != UP else np.array([1, 0, 0])
        down = np.array([0, 1, 0]) if norm != UP else np.array([0, 0, 1])
        angle = math.degrees(math.atan2(p.matrix[:, 0] @ down, p.matrix[:, 0] @ unit))
        return f"{face.title()} · turned {angle:.0f}° · follow the 3D view"
    if p.part == "4728":
        return f"Flower center · X {p.xyz[0] / 20:g} · Z {p.xyz[2] / 20:g} · Y {-hi[1] / 8:g}"
    if p.part == "32123":
        if p.color == 71:
            return "Slide the outer half bush against the axle stop before inserting the axle"
        return "Align the half bush on the indicated end of the axle, next to the bearing or rim"
    if p.part in ROAD_RIMS:
        return "Hold the spoked hub outside the bearing, spokes facing out"
    if p.part in ("15413", "41897"):
        return "Seat the tire evenly on the rim before inserting the axle"
    if p.part in ("15462", "87083", "32073"):
        return "Push the axle through the rim, bearing and half bush from outside. Leave the wheel free to turn"
    if p.part in ROLLING:
        return f"Wheel module · {int(p.xyz[0])}, {int(p.xyz[1])}, {int(p.xyz[2])} LDU"
    if norm != UP:
        if p.part == "76795":
            return f"Press onto {face} studs · keep the bevel facing out over the tire"
        if p.part.startswith(("98138p", "14769p")):
            return "Press onto " + face + " studs · align the highlight as shown"
        return "Press onto " + face + " studs"
    if p.part in BRACKETS:
        x, y, z = (spec.sockets @ p.matrix.T + p.xyz).min(axis=0)
        side = directions[ints(-p.matrix[:, 2])]
        return f"Bracket foot · X {x / 20:g} · Z {z / 20:g} · Y {-y / 8:g} · studs facing {side}"
    if p.part in PLANTS:
        sockets = spec.sockets @ p.matrix.T + p.xyz
        x, y, z = sockets.min(axis=0)
        return f"Stem · X {x / 20:g} · Z {z / 20:g} · Y {-y / 8:g} · orient as shown"
    if p.part == "48336":
        x, y, z = (spec.sockets @ p.matrix.T + p.xyz).min(axis=0)
        side = directions[ints(-p.matrix[:, 2])]
        return f"X {x / 20:g} · Z {z / 20:g} · Y {-y / 8:g} · handle facing {side}"
    # Half-stud centers on jumper plates must survive the written guide.
    x, z = (round((lo[axis] + 10) / 10) / 2 for axis in (0, 2))
    w, d = round((hi[0] - lo[0]) / 20), round((hi[2] - lo[2]) / 20)
    y = round(-hi[1] / 8)
    text = f"X {x:g} · Z {z:g} · Y {y}  /  {w} × {d}"
    if p.part in {
        "3937",
        "13547",
        "87552",
        "60581",
        "5852",
        "32803",
        "24201",
        "48092",
        "5152",
        "27507",
        "3660",
        "16577",
        "76797",
        "79491",
        "7126",
        "41749",
        "41750",
        "22385",
        "67810",
        "5907",
        "79393",
        "30357",
        "6003",
        "27925",
        "54200",
        "85984",
        "29119",
        "29120",
        "15068",
        "50950",
        "3039",
        "3037",
        "3038",
        "3040b",
        "30363",
        "4286",
        "3298",
        "87087",
        "4070",
        "3700",
        "2417",
        "2423",
        "28192",
        "44126",
        "42022",
        "3573",
        "61678",
        "42918",
        "24309",
        "80177",
        "80178",
        "41769",
        "41770",
        "41767",
        "41768",
        "43712",
        "66956",
        "43722",
        "43723",
        "4287",
        "3747b",
        "49668",
        "60592",
    }:
        text += (
            "  "
            + {(0, 0, 1): "front", (0, 0, -1): "back", (1, 0, 0): "right", (-1, 0, 0): "left"}[
                ints(-p.matrix[:, 2])
            ]
        )
    return text


def compressed_mesh(parts):
    """Index unique part surfaces. Keep the viewer local and compact."""
    by_name = {}
    for n in {p.part for p in parts}:
        mesh = geometry(n)
        v = mesh.faces
        vs, indices = np.unique(v.reshape(-1, 3).round(4), axis=0, return_inverse=True)
        # Keep printed details in the offline guide without duplicating vertices.
        ids = indices.reshape(-1, 3)
        spans = []
        runs = []
        for color in np.unique(mesh.colors):
            block = ids[mesh.colors == color].ravel()
            ink = None if color == 16 else palette().get(int(color), ("", int(color) & 0xFFFFFF))[1]
            spans.append([len(block), ink])
            runs.extend(block.tolist())
        by_name[n] = [vs.ravel().tolist(), runs, spans]
    payload = json.dumps(by_name, separators=(",", ":")).encode()
    return base64.b64encode(gzip.compress(payload, compresslevel=6, mtime=0)).decode()


def guide(parts, groups, display, marks, destination, timeline, raised=None):
    labels = placement_labels(parts)
    groups_as_rows = []
    for group in groups:
        rows = []
        for i in group:
            p = parts[i]
            spec = profile(p.part)
            center = p.xyz + p.matrix @ ((spec.low + spec.high) / 2)
            extent = abs(p.matrix) @ ((spec.high - spec.low) / 2)
            lo, hi = center - extent, center + extent
            rows.append(
                [
                    i,
                    p.part,
                    p.color,
                    p.xyz.tolist(),
                    p.matrix.ravel().tolist(),
                    labels[i],
                    p.section,
                    np.minimum(lo, hi).round(1).tolist(),
                    np.maximum(lo, hi).round(1).tolist(),
                ]
            )
        groups_as_rows.append(rows)
    data = dict(
        title=display,
        groups=groups_as_rows,
        marks=marks,
        steps=timeline,
        parts={p.part: title(p.part) for p in parts},
        colors={p.color: [color_name(p.color), f"#{palette()[p.color][1]:06x}"] for p in parts},
        box=bounds(parts).tolist(),
    )
    if raised is not None:
        # Index by the drawing IDs in groups, not by assembly order.
        data["lid"] = {
            "box": bounds(raised).tolist(),
            "parts": {
                i: [p.xyz.tolist(), p.matrix.ravel().tolist()]
                for i, p in enumerate(raised)
                if p is not parts[i]
            },
        }
    shell = Path(__file__).with_name("guide.html").read_text()
    js = json.dumps(data, separators=(",", ":"), ensure_ascii=False).replace("<", r"\u003c")
    page = (
        shell.replace("___NAME___", html.escape(display))
        .replace("___GEOMETRY___", compressed_mesh(parts))
        .replace("___DATA___", js)
    )
    destination.write_text(page)


def export(draft, folder, display="Untitled build", size=1200, yaw=0):
    if not draft.ready():
        raise ValueError("Validation required before export")
    parts = draft.parts
    report, _, order, adj = analyze(parts)
    if not report["exportable"] or len(order) != len(parts):
        raise ValueError("Recheck failed")
    display = " ".join(display.split())
    if len(display) > 140:
        display = display.partition(". ")[0]
        if len(display) > 140:
            display = (display[:137].rsplit(" ", 1)[0] or display[:137]) + "..."
    folder = Path(folder)
    folder.parent.mkdir(exist_ok=True, parents=True)
    timeline, groups = instructions(parts, order.operations)
    check_steps(groups, adj)
    index = {i: j for j, i in enumerate(order)}
    warns = [[index[i] + 1, index[j] + 1, k] for i, j, k in report["weak_links"]]
    with tempfile.TemporaryDirectory(dir=folder.parent) as work:
        path = Path(work)
        lines = [
            "0 " + display,
            "0 Name: model.ldr",
            "0 Author: Studwork",
            "0 !LDRAW_ORG Unofficial_Model",
            "0 // Coordinates in LDraw units. The step guide uses X Z and height Y.",
        ]
        from src.utils.supplier_colors import definitions

        lines.extend(definitions(p.color for p in parts))
        placements = []
        record = remap(order.operations, {i: k + 1 for i, k in index.items()})
        write_json(
            path / "assembly.json",
            dict(
                numbering="One-based placement numbers from placements.csv. Pull vectors point toward the approaching builder. Join lengths count units.",
                units=record,
                main_steps=[len(g) for g in groups],
                viewer_markers=True,
            ),
        )
        labels = placement_labels(parts)
        sheet = [
            (k, t["heading"], t["action"])
            for k, t in enumerate(timeline, 1)
            if t["kind"] != "join"
            for _ in range(t["begin"], t["end"])
        ]
        for k, (group, markers) in enumerate(zip(groups, viewer_steps(timeline), strict=True), 1):
            if k > 1:
                lines.append("0 STEP")
            lines.extend(markers)
            for i in group:
                p = parts[i]
                lines.append(p.line())
                placements.append(
                    [
                        k,
                        index[i] + 1,
                        p.part,
                        p.color,
                        color_name(p.color),
                        title(p.part),
                        labels[i],
                        *p.xyz.round(8),
                        *p.matrix.round(8).flat,
                        *sheet[index[i]],
                    ]
                )
        model = path / "model.ldr"
        model.write_text("\n".join(lines) + "\n")
        checked = replay_files(path)
        replay, compare, _, _ = checked
        if [p.line() for p in replay] != [parts[i].line() for i in order] or not compare[
            "exportable"
        ]:
            raise ValueError("LDraw round-trip check failed")
        inventory = Counter((p.part, p.color) for p in replay)
        with (path / "parts.csv").open("w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["Part", "Description", "LDraw color", "Color", "Qty", "Example set"])
            from .catalog import db

            for (n, c), qty in sorted(inventory.items(), key=lambda x: (x[0][1], x[0][0])):
                w.writerow([n, title(n), c, color_name(c), qty, db("evidence").get(n, {}).get(str(c), "")])
        with (path / "placements.csv").open("w", newline="") as f:
            w = csv.writer(f)
            w.writerow(
                [
                    "Step",
                    "Sequence",
                    "Part",
                    "Color",
                    "Color name",
                    "Description",
                    "Location",
                    "X LDU",
                    "Y LDU",
                    "Z LDU",
                    *[f"R{i}{j}" for i in range(3) for j in range(3)],
                    "Guide step",
                    "Work area",
                    "Action",
                ]
            )
            w.writerows(placements)
        note = "Digital fit check only. Build each section separately and attach it at its join step. Each main step ends connected. Support the model when turning it over. Stability uses a volume-based mass estimate. Grip strength, flex and actual assembly need a physical test."
        raised = None
        if has_closed_lid(parts):
            raised, motion = open_lid(parts, adj)
            alt = path / "hood-open.ldr"
            alt.write_text(
                "0 "
                + display
                + " - raised hood\n0 Name: hood-open.ldr\n0 Author: Studwork\n"
                + "\n".join(raised[i].line() for i in order)
                + "\n"
            )
            other = load(alt)
            if [p.line() for p in other] != [raised[i].line() for i in order] or not analyze(
                other, planning=False
            )[0]["valid"]:
                raise ValueError("Open hood did not survive LDraw round trip")
            compare["lid_motion"] = motion
            render(other, (yaw + 42, 32), size, aa=2).save(path / "hood-open.png")
            note += f" The hood was checked through {motion['travel_deg']}° of motion. Support it while open. Test clip friction, play and actual clearances by hand."
        if compare["pivots"]:
            note += " Turntables are shown in the target pose. Verify friction, torque and swept clearance manually."
        if compare["tilt_hinges"]:
            note += " Hold the angled panels during assembly. Test hinge friction and clearances by hand."
        from .parts import provisional

        approximate = sorted({p.part for p in parts if provisional(p.part)})
        if approximate:
            note += " Provisional geometry for " + ", ".join(approximate) + ". Verify dimensions and fit before ordering. Prints, pack quantities and moving or electrical functions are outside this check."
        if any(p.part in ("15413", "41897") for p in parts):
            note += " Assemble each tire and hub before threading the axle. Hold the inboard bush against its bearing while pressing the axle in from outside."
        if compare["ball_joints"]:
            note += " Support each socket while snapping it onto the corresponding ball in the direction shown. Check that each joint holds its pose under load."
        if compare["locking_hinges"]:
            note += " Locking hinges are checked in the illustrated pose. Test the snap fit and holding strength by hand."
        write_json(
            path / "validation.json",
            dict(
                **compare,
                round_trip=True,
                step_count=len(groups),
                guide_steps=len(timeline),
                connected_steps=len(groups),
                assists=[],
                thin_joints_1_based=warns,
                limits=note,
                changes=draft.changes,
                dimensions_ldu=(np.diff(bounds(parts), axis=0)[0]).round(2).tolist(),
            ),
        )
        guide(
            parts,
            groups,
            display,
            dict(weak=warns),
            path / "instructions.html",
            timeline,
            raised,
        )
        verify(path, checked=checked)
        views(replay, path, size=size, yaw=yaw)
        credits = "Geometry from the LDraw Parts Library. Rendered and triangulated locally.\nhttps://library.ldraw.org/updates\nCC BY 2.0 https://creativecommons.org/licenses/by/2.0/ and CC BY 4.0 https://creativecommons.org/licenses/by/4.0/ per file.\nPart and color availability from Brickwith. Example set IDs from Rebrickable https://rebrickable.com/downloads/\n\n"
        for n in sorted({p.part for p in parts}):
            credit = [
                line[2:].strip()
                for line in lookup(n + ".dat").read_text(errors="replace").splitlines()
                if line.startswith(("0 Author:", "0 !LICENSE"))
            ]
            credits += n + " · " + title(n) + " · " + " · ".join(credit) + "\n"
        (path / "CREDITS.txt").write_text(credits)
        folder.mkdir(exist_ok=True)
        for f in path.iterdir():
            f.replace(folder / f.name)
    return json.loads((folder / "validation.json").read_text())
