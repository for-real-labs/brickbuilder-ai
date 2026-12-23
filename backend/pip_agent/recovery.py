"""Mid-run feedback for Pip when lookups or local repairs stop making progress."""
from collections import Counter


class PipRecovery:
    def __init__(self, toolbox):
        self.toolbox = toolbox
        self.actions = Counter()
        self.lookups = 0
        self.previous_problem = None
        self.stalled_section = None
        self.anchor_note = ""

    def record(self, action: str):
        self.actions[action] += 1
        self.lookups = self.lookups + 1 if action == "look_up" else 0
        if action not in {"build", "assemble", "patch", "install_section"}:
            return
        kind, count, section = self.toolbox.repair_progress()
        previous = self.previous_problem
        repeated = bool(kind and previous and (kind, section) == previous[:2] and count >= previous[2])
        self.previous_problem = (kind, section, count)
        if repeated and self.stalled_section != section:
            # Copy the evidence while both sides still exist, before the next patch removes the section.
            self.anchor_note = self.toolbox.section_anchors(section)
        self.stalled_section = section if repeated else None
        if not kind:
            self.anchor_note = ""

    @property
    def pause_lookups(self) -> bool:
        return self.lookups >= 2

    def guidance(self) -> list[str]:
        lines = []
        if self.pause_lookups:
            lines.append("You have spent consecutive rounds on part searches. Use the facts you have to build "
                         "or patch a working version of the feature now, or finish if it meets the request. "
                         "Part lookup will be available again after this action.")
        if stock_issue := self.toolbox.stock_repair_issue():
            lines.append(f"Resolve the unavailable part or color first: {stock_issue} Use any measured catalog "
                         "facts already in this request and patch every affected copy.")
            if not self.pause_lookups:
                lines.append("If you need a replacement, batch the part IDs and one search for a stocked "
                             "alternative in a single lookup.")
        if self.stalled_section is not None:
            lines.append(f"Repeated repairs have stalled in {self.stalled_section or 'the current assembly'}. "
                         "Isolate the smallest failing section. Before removing it, record in your notes each "
                         "attachment to the retained model: both part IDs, coordinates, orientation, connector "
                         "type and insertion direction. Rebuild that section from those anchors using a different "
                         "construction. Recheck connections, collisions and assembly order, including access to "
                         "insert each piece. Keep the working remainder. Finish if the result meets the request.")
        if self.anchor_note:
            lines.append(self.anchor_note)
        return lines

    def exhaustion(self, rounds: int) -> dict:
        kind, count, section = self.toolbox.repair_progress()
        if kind in {"floating", "overlap"}:
            label = "unattached groups" if kind == "floating" else "colliding pairs"
            check = f"{count} {label}, leading issue {kind} in {section or 'the model'}."
        elif kind:
            check = f"{count} outstanding errors, leading issue {kind} in {section or 'the model'}."
        else:
            check = "No outstanding physical repair was reported."
        return {"rounds": rounds, "actions": dict(self.actions), "check": check}
