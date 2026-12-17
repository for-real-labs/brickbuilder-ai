"""Improve a simplified brick-built character, figure pair, or reference-image diorama.
Use for higher likeness or detail in a figure's pose, hair, face, coat, armor, wing or held prop.
Give each character a different silhouette, use local highlights where the reference shows a
feature, and build those details onto a connected core. Spend pieces on the focal figures first.
"""

# Measure the visible anchors and compare front and three-quarter views before repeating details.
# Reserve pieces for the eyes, brow, hair outline, shoulder shapes and the prop's edge.
# Separate recognizable shapes by silhouette: for example, a short spiked crown against a
# longer layered sweep. Give each a different profile in both front and side views.
# Use side-facing studs to break broad vertical surfaces. Here a head core places a
# front-facing cheek or brow detail. LOW Z is the front, y goes up in plates.
def front_face_detail(x, y, z, skin, accent):
    mount = place_ldu('87087', skin, (20*x + 10, -8*y - 24, 20*z + 10))
    # The side stud is centered 14 LDU above the brick's bottom. One 1x1 plate faces front.
    turn = (1, 0, 0, 0, 0, -1, 0, 1, 0)
    detail = place_ldu('3024', accent, (20*x + 10, -8*y - 14, 20*z - 8), turn)
    require_joints(mount, detail)
    return mount, detail


# For feathers, overlap a longer plate with the wing spar before extending the visible tip.
# Stagger the visible ends, alternate two lengths and taper the outer edge.
# Use one contrasting band for a large blade bevel and keep its rest on a continuous core.
# Reopen the final render to check that changes show at the normal viewer scale.
