"""Repair floating decorative groups in a brick diorama, character sculpture, or display scene.
Use when a verifier reports unattached details, or a builder needs to seat a hair tuft, feather,
blade accent, debris stack, or translucent effect. Keep each detail and its silhouette. First look
for an exposed stud on its intended parent. Try a nearby rigid move or add a short color-matched seat.
"""

# Worked example: the low end of a translucent arc is one plate above a terrain stud.
# x and z are stud coordinates of the exposed cell, y is the top of the terrain in plates.
# The arc can extend one stud if the shared plate retains a stud on the terrain.
def arc_seat(terrain, x, y, z, color, overhang=False):
    foot = place('3023b' if overhang else '3024', color, x, y, z)
    tip = place('3024', color, x + int(overhang), y + 1, z)
    require_joints(terrain, foot, tip)
    return tip


# For an existing draft, group the reported loose placements by measured contacts.
# Move a connected cluster together. Measure both sides of a new seat before repeating.
# Check all remaining groups, including those summarized at the end of the report.
# For a new build, seat each detail on a verified core before copying it to other points.

# If all parts are attached but the sequence check still fails, inspect the first
# obstructed seam. A low detail wedged under a broad cap may need to sit on an
# exposed stud instead. Use one larger plate to keep a structural seam bonded
# when changing its footprint. Avoid reworking other sections to chase downstream
# placements in a sequence report.
