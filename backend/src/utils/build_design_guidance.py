"""BrickBuilder product defaults shared by model-building entry points."""

import re

TECHNIC_SUSPENSION = (
    "For a working Technic suspension, first build one wheel station attached to a braced "
    "frame segment. Check pin axes, beam holes, the hub and both shock mounting eyes. "
    "Keep the shock body clear of the arms and every beam above the tire contact plane. "
    "Fix overlaps and unattached parts in this corner before mirroring it. Recheck all "
    "four corners and steering clearance on the assembled chassis."
)

BUILD_DESIGN_GUIDANCE = (
    "Create a three-dimensional LEGO model by default, with real depth, volume, "
    "and recognizable geometry when viewed from the front, sides, and back. "
    "For uploaded images, build the depicted subject in 3D: use its silhouette, "
    "colors, and defining features as reference and infer plausible unseen sides. "
    "A photograph, portrait, illustration, logo, or other flat reference image is "
    "not a request for a flat build. Only create a mosaic, pixel-art panel, relief, "
    "or other intentionally flat representation when the user explicitly asks "
    "for that format. Do not choose a mosaic as a shortcut for a difficult subject. "
    "Explicit user requests for those formats take precedence over the 3D default. "
    "When editing or resuming an existing model, preserve its established format "
    "unless the user asks to change it."
)


def guided_build_prompt(prompt: str | None) -> str:
    """Keep the user's request intact while supplying the app's design default."""
    guidance = BUILD_DESIGN_GUIDANCE
    if (re.search(r"\btechnic\b", prompt or "", re.I)
            and re.search(r"\b(?:suspension|wishbones?|shock absorbers?)\b", prompt or "", re.I)):
        guidance += "\n\n" + TECHNIC_SUSPENSION
    return (guidance + "\n\nUser request:\n"
            + (prompt or "Create a model from the reference image."))
