"""Replay the placement order the vehicle instruction viewer actually receives."""
from .kit import BUILD_TOGETHER
from .sequence import MAX_PARTS_PER_STEP


class InstructionError(ValueError):
    pass


def replay(text, placements, order, pairs):
    if len(order) != len(placements) or set(order) != set(range(len(placements))):
        raise InstructionError("Incomplete or repeated placement order")
    neighbors = [set() for _ in placements]
    for a, b in pairs:
        neighbors[a].add(b)
        neighbors[b].add(a)
    seen, pending = set(), []
    number = position = 0
    bench = False

    def finish_step():
        if not pending:
            if bench:
                raise InstructionError("Empty bench assembly")
            return
        if len(pending) > MAX_PARTS_PER_STEP:
            raise InstructionError(f"Step {number + 1} exceeds the maximum piece count")
        if bench:
            members = set(pending)
            reached = {pending[0]}
            todo = [pending[0]]
            while todo:
                new = (neighbors[todo.pop()] & members) - reached
                reached.update(new)
                todo.extend(new)
            if reached != members or (seen and not any(neighbors[i] & seen for i in members)):
                raise InstructionError(f"Step {number + 1} has an unattached bench assembly")
            seen.update(members)
        else:
            for i in pending:
                if seen and not neighbors[i] & seen:
                    raise InstructionError(f"Step {number + 1}: {placements[i].part} needs an earlier attachment")
                seen.add(i)

    for line in text.splitlines():
        if line == "0 STEP":
            finish_step()
            number += bool(pending)
            pending.clear()
            bench = False
        elif line == BUILD_TOGETHER:
            if pending or bench:
                raise InstructionError("Misplaced subassembly marker")
            bench = True
        elif line.startswith("1 "):
            if position >= len(order):
                raise InstructionError("Extra part in the instructions")
            i = order[position]
            p = placements[i]
            fields = line.split()
            try:
                matches = (len(fields) == 15 and fields[-1] == p.part + ".dat" and int(fields[1]) == p.color
                           and tuple(map(float, fields[2:14])) == (*p.position, *p.matrix))
            except ValueError:
                matches = False
            if not matches:
                raise InstructionError("The exported part differs from the checked placement")
            pending.append(i)
            position += 1
    finish_step()
    if len(seen) != len(placements) or not seen:
        raise InstructionError("Incomplete instruction file")
    return number + bool(pending)
