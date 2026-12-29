"""Local LDraw codes for finishes sold without an official color reference."""

# Keep finishes distinct even when their RGB values coincide with another paint.
# (code, LDraw name, RGB, pearlescent)
FINISHES = {
    "027": (60027, "Egg_White", "#EFDBB2", False),
    "041": (60041, "Army_Green", "#555631", False),
    "064": (60064, "Pink_Purple", "#DECDE7", False),
    "056": (60056, "Light_Slate_Gray", "#CBD3EB", False),
    "092": (60092, "Pale_Gray", "#D9D9D6", False),
    "091": (60091, "Cool_White", "#FFFFFF", False),
    "037": (60037, "Bright_Pearl_Gold", "#D9963F", True),
}


def color_reference(row):
    supplier = row["color_id"]
    reference = row["ldraw_color_id"]
    if supplier not in FINISHES or reference != "/":
        return reference
    code, name, rgb, _ = FINISHES[supplier]
    if row["color_hex_value"].upper() != rgb or row["color_name"].replace(" ", "_") != name:
        raise ValueError("Changed supplier finish " + supplier)
    return str(code)


def definitions(used):
    """Embed only local finishes actually referenced by this exported model."""
    codes = set(used)
    return [
        f"0 !COLOUR {name} CODE {code} VALUE {rgb} EDGE #333333" + (" PEARLESCENT" if pearl else "")
        for code, name, rgb, pearl in FINISHES.values() if code in codes
    ]
