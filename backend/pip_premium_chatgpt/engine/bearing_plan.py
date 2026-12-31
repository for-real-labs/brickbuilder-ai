"""Plan a supported bearing footprint before drawing its rigid payload."""

from dataclasses import replace
from functools import lru_cache

import numpy as np

from . import assemblies, parts

INTERFACES = {
    "3680": ("3679",1),
    "60471": ("44567b",2),
    "3937": ("3938",1),
}

def transplant(key, placed, count):
    """Register the source carrier(s) on the requested seat and articulate to the chosen stop."""
    module=assemblies.resolve(key)
    root=module.pieces[0]
    if root.part not in INTERFACES:
        raise ValueError("Unsupported bearing")
    leaf,n=INTERFACES[root.part]
    if module.roots!=n or module.leaves!=n or count<2*n:
        raise ValueError("Bearing count changed")
    offset=count-2*n
    anchor=placed[offset]
    frame=anchor.matrix@root.matrix.T
    result=placed.copy()
    for i in range(n):
        base,moving=placed[offset+2*i:offset+2*i+2]
        src=module.pieces[i]
        if (base.part,moving.part)!=(root.part,leaf) or src.part!=root.part or not np.allclose(frame@(src.xyz-root.xyz),base.xyz-anchor.xyz) or not np.allclose(frame@src.matrix,base.matrix):
            raise ValueError("Incompatible source footprint")
        # Retain the actual donor joint geometry, including its axle offset.
        for mate in module.pieces[n:n*2]:
            if mate.part!=leaf:
                continue
            if leaf=="3679":
                axis=np.zeros(3)
            elif leaf=="44567b":
                axis=parts.HINGE_AXIS
            else:
                axis=parts.TILT_AXIS
            pivot=frame@(mate.xyz+mate.matrix@axis-src.xyz)
            if np.allclose(base.xyz+pivot,moving.xyz+moving.matrix@axis):
                result[offset+2*i]=replace(src,xyz=anchor.xyz+frame@(src.xyz-root.xyz),matrix=frame@src.matrix,color=base.color,section=base.section)
                result[offset+2*i+1]=replace(mate,xyz=base.xyz+pivot-moving.matrix@axis,matrix=moving.matrix,color=moving.color,section=moving.section)
                break
        else:
            raise ValueError("Source pivot does not align")
    return result

@lru_cache(maxsize=64)
def bench(key,dir):
    from . import repair,section_motion,physical
    angle={"U":180,"D":45,"H":35,"F":180}[dir]
    width,depth={"U":(2,2),"D":(4,1),"H":(2,1),"F":(2,1)}[dir]
    load={"D":"plate(0,-3,0,4,4,4)","H":"plate(0,0,0,2,4,4)"}.get(dir,"plate(0,0,0,2,2,4)")
    program=f'''section("support")
box(-7,-8,0,16,16,3,0)
for i=0,4 do brick(0,0,3+i*3,{width},{depth},0) end
section("load")
bearing("{key}",0,0,18,"{dir}",0,{angle},function() {load} end)'''
    draft=repair.construct(program,repair=False)
    if not draft.ready():
        return None
    checks=section_motion.measure(draft,physical.analyze(draft.parts,planning=False)[3])
    return next((r for r in checks if r.get("angles") and r["moving"]),None)

def prepare(design, features):
    from . import opportunities
    from .paths import write_json
    targets=[f for f in features if f.get("mechanism") in ("pivot","pose","swivel") and opportunities.goal(f)!="none"]
    if not targets:
        return ""
    rows=opportunities.catalog()
    tried=[]
    offers=[]
    for direction,host in [("U","3680"),("F","3680"),("D","60471"),("H","3937")]:
        if direction in {"D","H"} and not any(f["mechanism"] in {"pivot","pose"} for f in targets):
            continue
        choices=[r for r in rows if r["ids"][0]==host and INTERFACES[host][0] in r["ids"]]
        choices.sort(key=lambda r:(-len(opportunities.assemblies.words(r["section"]) & assemblies.words(" ".join(f["section"] for f in targets))), len(r["ids"]),r["key"]))
        seen=set()
        for r in choices:
            source=r["key"].partition(":")[0]
            if source in seen:continue
            seen.add(source)
            try:proof=bench(r["key"],direction)
            except (ValueError,KeyError,OSError):proof=None
            record={"key":r["key"],"direction":direction,"section":r["section"],"parts":r["ids"],"proof":proof}
            tried.append(record)
            if proof:
                offers.append(record)
                break
    write_json(design.path/"bearing-plan.json",{"targets":[f["section"] for f in targets],"trials":tried})
    if not offers:return ""
    specs={
      "U":"2x2 level swivel on top studs. Use 180 for grid alignment. Carry local 2x2 at (0,0,0). Reserve a clear circle.",
      "F":"sideways rotation facing +Z. Provide 2x1 studs plus 5 plates of mount height. Use 180 for straight. Local x,z span the vertical face; cover local (0,0) to (1,1).",
      "D":"paired locking hinges on a 4x1 ledge. Only 45 or 22.5 degrees. Tie x=0..3 at z=0, extend toward negative z with open space below.",
      "H":"tilting hinge on 2x1 ledge. 12 or 35 degrees. Cover local x=0..1 at z=0, extend positive z."}
    return """MECHANISM FIRST. Before drawing surfaces reserve the support, pivot and swept space for the most important moving section. Use one of these bench-tested donor interfaces where possible. If incompatible try the next suitable mounting orientation or another valid joint. Build the support first, then the complete moving load inside the callback. Each bearing includes BOTH mates. Use the moving feature's exact section name. Keep all fixed structure outside its path. Use compact Lua loops. These are verified alternatives to panel with the same coordinate rules. Never nest them.
Targets: """+", ".join(f["section"] for f in targets[:6])+"\n"+"\n".join(f'bearing("{r["key"]}",x,z,y,"{r["direction"]}",color,angle,function() ... end) '+specs[r["direction"]] for r in offers)


def reserve(design,study,figure):
    """Keep explicit study choices. A generic static likeness need not dictate moving machinery."""
    opts=design.o
    if not opts.workshop or opts.strategy!="G":
        return ""
    targets=getattr(design,"target",None) or []
    if study or figure:
        name=(study or "").replace("-"," ")
        if name and name in opts.prompt.lower().replace("-"," "):
            return ""
        if not any(f.get("primary_motion") for f in targets):
            return ""
    return prepare(design,targets)
