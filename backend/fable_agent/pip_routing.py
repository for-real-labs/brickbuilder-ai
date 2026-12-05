"""Route a stuck Pip construction to Astra within the original run and spending limit."""
from math import dist

from .edit_review import EditDelta, placements
from .session import MODEL_FILE

SOL = "gpt-6.2-sol"
ASTRA = "gpt-6.2-astra"
ROUTES = ("handoff", "finish")

REQUEST_REDESIGN = {
    "name": "request_redesign",
    "description": "Use immediately if the customer rejects how the existing feature was constructed "
                   "and wants a different solution. Identify the rejected section and its attachments.",
    "input_schema": {"type": "object", "properties": {"section": {"type": "string"}},
                     "required": ["section"], "additionalProperties": False},
}


class PipRouting:
    def __init__(self, mode, astra):
        self.mode = mode
        self.astra = astra
        self.task = ""
        self.handoff = ""
        self.origin = None
        self.failed_patches = 0
        self.joint = None
        self.escalated = False

    def escalate(self, task, model_path):
        self.origin = placements(model_path)
        self.task = task
        self.handoff = ""
        self.escalated = True
        self.failed_patches = 0
        self.joint = None

    @staticmethod
    def same_joint(first, second):
        # Placement indices change when a script inserts or reorders pieces. Follow the
        # checker finding at the same mounting point, allowing a small alignment adjustment.
        return (first is not None and second is not None and first[:2] == second[:2]
                and dist(first[2], second[2]) <= 10)

    def record_patch(self, before, after, target, model_path):
        if not self.same_joint(before, after):
            self.failed_patches = 0
            self.joint = None
            return
        self.failed_patches = self.failed_patches + 1 if self.same_joint(self.joint, before) else 1
        self.joint = after
        if self.failed_patches >= 2:
            self.escalate(target, model_path)

    def accept_section(self, session, notes, succeeded):
        if not succeeded or not (session.meta.get("built") or {}).get("ok"):
            return False
        if not isinstance(notes, str) or not notes.strip():
            return False
        delta = EditDelta.compare(self.origin, placements(session.path(MODEL_FILE)))
        # Require a newly installed placement, ignoring paint. Removing the bad section alone
        # can make the physical report clean without leaving Sol anything to repeat.
        old = {(p, pose) for p, pose, _ in self.origin}
        if not any((part, pose) not in old for part, pose, _ in delta.added):
            return False
        self.handoff = self.task + "\nInstalled section and instructions from Astra: " + notes[:1500]
        self.task = ""
        return True

    def guidance(self, can_request):
        if self.task:
            action = ("Install one working replacement with install_section. Keep existing copies outside "
                      "the trial intact. Include the mounting points and how Sol can repeat or mirror it in notes."
                      if self.mode == "handoff" else
                      "Build a working replacement and carry it through the entire requested design, then finish.")
            return "Astra is responsible for this redesign. " + action + "\nSection to replace: " + self.task
        if self.handoff:
            return ("Sol: the checked replacement is present in the current script. Repeat or mirror its "
                    "actual construction across the requested extent, preserving its connections. "
                    "Validate the final model.\n" + self.handoff)
        if can_request:
            return ("If the customer explicitly rejects the existing construction and asks for a different "
                    "approach, call request_redesign now with the feature, rejected approach and attachments. "
                    "Handle ordinary edits and identifiable local repairs yourself.")
        return ""
