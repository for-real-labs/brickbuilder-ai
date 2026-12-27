"""Build one alternate silhouette using the same construction and physical checks."""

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
    if code:
        item, setting = "profile", "designer alternate"
    else:
        if source != "v1" or not report.exists():
            return
        checks = json.loads(report.read_text()).get("checks", [])
        result = cabin_trial(original, design.target, checks)
        if not result:
            return
        item, setting, code = result
    draft, info = stage(path, "cabin", code)
    drafts["cabin"] = draft
    records["cabin"] = info
    write_json(
        path / "cabin-trial.json",
        dict(source=source, target=item, setting=setting, eligible=eligible(info)),
    )
