"""One checked move list drives the step viewer, placements and LDraw file."""

import numpy as np


def approach(d):
    if not d:
        return "Start on a clear surface."
    if d[1] < -0.999999:
        return "Press down from above."
    if d[1] > 0.999999:
        return "Turn the build over and attach from underneath."
    if abs(d[1]) < 1e-6 and min(abs(d[0]), abs(d[2])) > 0.5:
        corner = ("front" if d[2] > 0 else "rear") + (" right" if d[0] > 0 else " left")
        return f"Press in diagonally from the {corner}."
    side = (
        ("right" if d[0] > 0 else "left") if abs(d[0]) > 0.9 else ("front" if d[2] > 0 else "rear")
    )
    if abs(d[1]) < 1e-6:
        return f"Press in from the {side}."
    position = "above" if d[1] < 0 else "below"
    return f"Approach from {position} and the {side}. Press square to the tilted studs."


def unit_text(unit, parts):
    first = parts[unit["ids"][0]]
    kind = unit["kind"]
    if kind == "window" and first.part == "gds-90140":
        return "Fit the slope over two studs, then the two small tiles on the adjacent side. Install the finished corner."
    if kind == "window" and first.part == "87087":
        return ("Push the round insert into the lantern from below. Snap the handle into the claw, "
                "slide the shaft into the open wall stud and fit the assembly.")
    if kind == "window" and first.part == "3581":
        return "Snap the gate leaf into the shutter holder. Fit the pair with the curved edge at the top."
    if kind == "window" and first.part == "60596":
        return "Snap both door pins into the frame on the side shown. Close the door before fitting the frame."
    if kind == "window":
        return "Snap one lattice pane into each side of the frame. Close both leaves and fit the complete window."
    if kind == "wheel":
        if any(parts[i].part == "32073" for i in unit["ids"]):
            return (
                "Fit the tire to the rim. Thread the black 5L axle through the hub and bearing "
                "with the spokes facing out. Fit one half bush to each end. Leave the inner "
                "end nearly flush, then check that the wheel turns freely before fitting the brick."
            )
        if any(parts[i].part == "15462" for i in unit["ids"]):
            return (
                "Fit the tire to the rim. Slide the light gray half bush to the stop on the 5L axle. "
                "Thread the axle from outside through the rim and bearing. Fit the black half bush "
                "inside the bearing. Check that the wheel spins freely, then fit the brick."
            )
        if any(parts[i].part == "87083" for i in unit["ids"]):
            return (
                "Build this wheel separately. Fit the tire on the rim. Hold the spokes outward "
                "and the half bush inside the bearing brick. Thread the axle from outside "
                "through the rim, brick and bush. Check that it spins, then fit the brick."
            )
        return (
            "Build the wheel separately. Insert the axle pin in the bearing brick. Fit the "
            "tire to the rim, press the rim onto the pin and add the cap. Fit the brick."
        )
    if kind == "bearing" and first.part == "87087" and parts[unit["ids"][1]].part == "85984":
        return "Press one end of the slope onto the side stud as shown. Fit the pair together."
    if kind == "bearing":
        return {
            "gds-90140": "Fit the slope over both side studs. Lower the assembled window support into place.",
            "87087": "Press the recessed end of the curved wedge onto the side stud. Fit both pieces together.",
            "3680": "Snap the turntable together. Set the angle shown, then fit it as one unit.",
            "26047": "Snap the clip over the bar. Set the clip 70° from level and seat the round plate diagonally.",
            "3937": "Pair the hinge halves and set the angle shown before fitting the hinge.",
            "60471": "Snap the hinge fingers together. Set the angle shown and fit the pair.",
            "48336": "Snap both clips over the bar. Tilt the plate as shown and fit the pair.",
        }[first.part]
    return ""


def instructions(parts, ops):
    """Small batches share a press direction and working area. LDraw STEP
    boundaries show only connected states of the main assembly. The viewer
    also shows the intermediate steps on a separate bench for each module.
    """
    steps = []
    stack = []
    pos = 0
    number = 0
    for unit in ops:
        ids = unit["ids"]
        p = parts[ids[0]]
        d = unit["pull"]
        key = tuple(d), round(float(p.xyz @ d) / 8) if d else None
        if not d:
            number += 1
            stack.append((pos, number))
        start, workspace = stack[-1]
        msg = unit_text(unit, parts)
        if (
            d
            and not msg
            and steps
            and steps[-1].get("key") == key
            and pos - steps[-1]["begin"] < 7
            and np.linalg.norm(parts[steps[-1]["first"]].xyz - p.xyz) < 165
        ):
            steps[-1]["end"] += len(ids)
            steps[-1]["anchors"].extend(unit["links"])
        else:
            heading = "Main build" if workspace == 1 else f"Section {workspace - 1}"
            if not d and workspace != 1:
                heading += " · Build separately"
            action = (msg + " " if msg else "") + approach(d)
            steps.append(
                {
                    "start": start,
                    "begin": pos,
                    "end": pos + len(ids),
                    "heading": heading,
                    "action": action,
                    "pull": d,
                    "anchors": list(unit["links"]),
                    "first": ids[0],
                    "key": key if not msg else None,
                    "kind": unit["kind"],
                }
            )
        pos += len(ids)
        for move in unit.get("joins", ()):
            begin, child = stack.pop()
            parent, work = stack[-1]
            target = "the main build" if work == 1 else f"section {work - 1}"
            d = move["pull"]
            ball = any(parts[i].part in {"14417", "22890"} for i in move["links"])
            action = (
                "Snap the socket over the ball."
                if ball
                else "Align the attachment points highlighted in teal."
            )
            steps.append(
                {
                    "start": parent,
                    "begin": begin,
                    "end": pos,
                    "heading": f"Fit section {child - 1} to {target}",
                    "action": approach(d) + " " + action,
                    "pull": d,
                    "anchors": move["links"],
                    "kind": "join",
                }
            )
    if len(stack) != 1 or pos != len(parts):
        raise ValueError("Unfinished assembly sequence")
    order = [i for op in ops for i in op["ids"]]
    index = {i: k for k, i in enumerate(order)}
    groups = []
    previous = 0
    for step in steps:
        step.pop("key", None)
        step.pop("first", None)
        step["anchors"] = sorted({index[i] for i in step["anchors"] if index[i] < step["begin"]})
        if step["start"] == 0:
            groups.append(order[previous : step["end"]])
            previous = step["end"]
        step["main_step"] = len(groups) + (step["start"] != 0)
    return steps, groups


def check_steps(groups, adj):
    """Incrementally union all contacts, including connections made inside a
    wheel or other subassembly. Every single LDraw step must end connected."""
    parent = {}
    count = 0

    def root(i):
        while i != parent[i]:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for k, group in enumerate(groups, 1):
        if not group:
            raise ValueError("Empty assembly step")
        for i in group:
            if i in parent:
                raise ValueError("Repeated assembly piece")
            parent[i] = i
            count += 1
            for j in adj[i]:
                if j in parent and root(i) != root(j):
                    parent[root(i)] = root(j)
                    count -= 1
        if count != 1:
            raise ValueError(f"Step {k} leaves {count} disconnected groups")
    if len(parent) != len(adj):
        raise ValueError("Missing assembly pieces")


def viewer_steps(timeline):
    """Keep bench modules intact when BrickBuilder splits large loose batches."""
    for move in timeline:
        if move["start"] != 0:
            continue
        markers = []
        if move["kind"] in {"join", "bearing", "wheel", "window"}:
            markers.append("0 !BRICKBUILDER BUILD_TOGETHER")
        if move["pull"]:
            vector = " ".join(f"{v:.9g}" for v in move["pull"])
            markers.append("0 !BRICKBUILDER APPROACH " + vector)
        markers.append("0 !BRICKBUILDER DIRECTION " + move["action"])
        yield markers
