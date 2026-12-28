"""Build one alternate car design using the same construction and physical checks."""

import json
import re

from .paths import write_json


def cabin_trial(source, features, checks):
    """Keep the generator's bodywork, interior and lighting. Try the other roof mount."""
    if not re.search(r"\bpassengerFrame\s*\(", source):
        return None
    grounded = {
        f["id"]
        for f in features
        if f["priority"] != "optional"
        and re.search(
            r"\b(roof\w*|silhouette|cabin|height|profile|stance|beltline|proportions|glazing|windows?)\b",
            f["section"] + " " + f["detail"],
            re.I,
        )
    }
    for row in checks:
        if row.get("id") not in grounded or row.get("status") not in ("missing", "partial"):
            continue
        suggestion = row.get("action", "")
        if not re.search(
            r"\b(roof\w*|cabin|body|sills?|beltline|hatch|doors?|profile|stance|crossover)\b",
            suggestion,
            re.I,
        ):
            continue
        if re.search(r"\b(raise|taller|heighten|deepen|higher|lift|upright)\b", suggestion, re.I):
            option = "loft=true"
        elif re.search(r"\b(lower|shorter|sleeker|reduce height)\b", suggestion, re.I):
            option = "loft=false, hatch=true, glazed=true"
        else:
            continue
        # No model output is executed outside the existing construction sandbox.
        # Use a lexical wrapper, with no edits to the original generated code.
        return (
            row["id"],
            option,
            (
                """do
  local frame = passengerFrame
  local function passengerFrame(x,z,span,paint,trim,rim,original)
    local options={}
    for k,v in pairs(original or {}) do options[k]=v end
    for k,v in pairs({"""
                + option
                + """}) do options[k]=v end
    return frame(x,z,span,paint,trim,rim,options)
  end
"""
                + source
                + "\nend\n"
            ),
        )
    return None


def styled_trial(source):
    """Run the designer's alternative inside the same restricted Lua environment."""
    if not re.search(r"\bpassengerFrame\s*\(", source) or not re.search(r"\balternate\s*=", source):
        return None
    return (
        """do
  local frame = passengerFrame
  local function passengerFrame(x,z,span,paint,trim,rim,original)
    local options={}
    for k,v in pairs(original or {}) do options[k]=v end
    local alt=options.alternate
    assert(type(alt)=="table", "Expected a second passenger frame layout")
    for k,v in pairs(alt) do options[k]=v end
    options.alternate=nil
    return frame(x,z,alt.span or span,paint,trim,alt.rim or rim,options)
  end
"""
        + source
        + "\nend\n"
    )


def slot_trial(source, features, checks):
    """Give touching paired vents a visible border without widening the nose."""
    if not re.search(r"\bpassengerFrame\s*\(", source):
        return None
    # Match two neighboring front slots on the same mounting plane. Do not
    # reinterpret arbitrary callbacks, single vents or variable dimensions.
    pattern = re.compile(
        r"^\s*insetSlot\(\s*(-?\d{1,3})\s*,\s*(-?\d{1,3})\s*,\s*(\d{1,3})\s*,\s*2\s*,\s*3\s*,",
        re.M,
    )
    pair = sorted(tuple(map(int, m.groups())) for m in pattern.finditer(source))
    if len(pair) != 2 or pair[0][1:] != pair[1][1:] or pair[0][0] + 2 != pair[1][0]:
        return None
    targets = {
        f["id"]
        for f in features
        if f["priority"] != "optional"
        and re.search(
            r"\b(grilles?|vents?|intakes?|inlets?)\b", f["section"] + " " + f["detail"], re.I
        )
    }
    for check in checks:
        if check.get("id") not in targets or check.get("status") not in ("missing", "partial"):
            continue
        detail = check.get("observed", "") + " " + check.get("action", "")
        if not re.search(
            r"\b(touch\w*|separat\w*|merg\w*|divid\w*|narrow\w*|slimmer)\b", detail, re.I
        ):
            continue
        left, row, layer = pair[0]
        # Keep the AI's colors, lamps and intake. Only the supported pair
        # changes. A tile on the third row joins the lower intake.
        wrapper = f"""do
  local original = insetSlot
  local function insetSlot(x,z,y,width,height,rim,fill)
    if (x=={left} or x=={left + 2}) and z=={row} and y=={layer} and width==2 and height==3 then
      piece("centerSlot",x,z,y,fill,"F",rim)
      tile(x,z+2,y,2,1,fill)
    else
      original(x,z,y,width,height,rim,fill)
    end
  end
"""
        return check["id"], "separate openings on jumper plates", wrapper + source + "\nend\n"
    return None


def alternatives(design, records, drafts):
    """Consider at most one additional render. It must pass the same physical gates."""
    from .review import eligible, stage

    path = design.path
    report = path / "critique-1.json"
    if not design.target:
        return
    source = next((k for k, info in records.items() if eligible(info)), None)
    if not source:
        return
    original = (path / source / "design.lua").read_text()
    code = styled_trial(original)
    name = "cabin"
    if code:
        item, setting = "profile", "designer alternate"
    else:
        # Raising or lowering the whole cabin would undo the chosen outline.
        # Designer alternates above can still vary details within that outline.
        if source != "v1" or not report.exists():
            return
        checks = json.loads(report.read_text()).get("checks", [])
        if records[source].get("body_study", {}).get("preserved"):
            name = "openings"
            result = slot_trial(original, design.target, checks)
        else:
            result = cabin_trial(original, design.target, checks)
        if not result:
            return
        item, setting, code = result
    draft, info = stage(path, name, code)
    drafts[name] = draft
    records[name] = info
    write_json(
        path / (name + "-trial.json"),
        dict(source=source, target=item, setting=setting, eligible=eligible(info)),
    )
