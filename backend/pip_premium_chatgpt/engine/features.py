"""Choose measured examples for the detected features, after inspection."""

import json
import re

from . import portfolio
from . import provider as api
from .catalog import tokens
from .paths import REF, write_json
from .references import index, inspect_assembly, keywords

DOMAINS = {
    "architecture": "carport lakehouse cabin cottage house building lodge chalet architecture dwelling hotel church skyscraper gable castle mansion garage tower",
    "car": "car sedan convertible sports coupe vehicle suv tesla mustang bmw porsche roadster crossover hatchback fastback lamborghini ferrari sian mclaren corvette volkswagen campervan truck",
    "flight": "plane helicopter airplane aircraft jet rotor airliner seaplane floatplane airfoil biplane",
    "bird": "bird owl dove parrot pelican toucan beak plumage partridge pigeon peacock pheasant feather peafowl robin heron macaw quail",
    "insect": "butterfly insect bug moth beetle ladybug dragonfly",
    "rail": "train locomotive railway",
    "fauna": "animal elephant mammal trunk tusk dragon bat wyvern",
    "marine": "boat ship sailboat yacht submarine ferry oceanliner waterline cutter arizona battleship icebreaker tugboat tug vessel destroyer",
    "bridge": "bridge suspension viaduct pylon",
    "figure": (
        "sculpture figure diorama figurine statue character human humanoid person people "
        "man men woman women fisherman fishermen fisherwoman angler fisher astronaut guitarist officer policeman policewoman cop"
    ),
    "woodland": "tree woodland canopy foliage maple fir spruce evergreen pine shrub garden forest palm sakura cherry conifer",
    "household": "typewriter oven espresso coffeemaker kettle candle toaster console appliance furniture table chair sofa couch armchair desk lamp bed",
}
# Constrain ambiguous terms (wing, frame, door) while allowing cross-subject
# matches for explicitly requested mechanisms and scenery.
SCOPE = {
    "10214": "architecture",
    "5770": "architecture",
    "21318": "architecture",
    "30023": "architecture",
    "30472": "bird",
    "7270": "bird",
    "7607": "insect",
    "396": "rail",
    "4904": "fauna",
    "7613": "car",
    "75878": "car",
    "75892": "car",
    "4439": "flight",
    "7903": "flight",
    "8841": "car",
}
PLANTS = keywords(
    "tree branch plant bough frond leaf leaves maple pine conifer fir evergreen foliage woodland shrub understory greenery groundcover"
)
LINKS = keywords("hinge axle piston steering propeller")
OPENINGS = keywords("window glazing sash glass mullion pane")
LATTICE = keywords("lattice latticed diamond leaded grille")
EXCLUDE = tokens(
    "model setting plane long narrow dark bright red gold light right near full side outside opening framed black brown orange overall trim edge single top double raised wall frame body"
)
RECIPES = {
    "gable": "gable roof eave pitch bargeboard shingle ridge skylight soffit pitched",
    "lattice": "diamond lattice latticed leaded",
    "woodland": "maple evergreen conifer fir pine autumn foliage tree woodland canopy shrub understory greenery groundcover",
    "shore": "lake lakeshore lakefront shoreline shore terrain bank reeds water rock reflection ground",
    "facade": "siding batten door shiplap window wall veranda porch balcony pier railing",
}


def subject(text):
    words = tokens(text)
    if "beetle" in words and words & {"volkswagen", "vw", "car"}:
        return "car"
    if "trunk" in words and words & {
        "tree",
        "pine",
        "maple",
        "fir",
        "spruce",
        "palm",
        "sakura",
        "conifer",
    }:
        # Keep an explicit animal subject, but a tree trunk alone is not an animal.
        words = words - {"trunk"}
    if re.search(r"\ba[- ]frame\b", text, re.IGNORECASE) and words & {
        "mountain",
        "dormer",
        "roof",
        "chimney",
        "gable",
    }:
        words = words | {"architecture"}
    # A tree can be the main build even when it carries another subject.
    lead = re.split(r"\bwith\b", text, maxsplit=1, flags=re.IGNORECASE)
    if len(lead) == 2 and re.search(r"\btree\s*$", lead[0], re.IGNORECASE):
        if subject(lead[0]) == "woodland":
            return "woodland"
    # Foliage is often secondary scenery, even when many species are named.
    main = [d for d in DOMAINS if d != "woodland" and words & tokens(DOMAINS[d])]
    if main:
        return max(main, key=lambda d: len(tokens(DOMAINS[d]) & words))
    if words & tokens(DOMAINS["woodland"]):
        return "woodland"
    # A hand or foot alone is useful in a figure request. Preserve more specific
    # subjects such as a bird's feet, a car body or the hands of a clock.
    anatomy = tokens("torso forearm elbow wrist ankle")
    if {"basketball", "player"} <= words or words & anatomy:
        return "figure"
    if words and words <= tokens("head face body arm leg hand foot feet shoe"):
        return "figure"
    return ""


def feature_terms(feature):
    primary = keywords(feature["section"])
    detail = keywords(feature["detail"])
    # Some planners give very short headings and put the entire observation
    # under detail. Use a local fallback, never terms from another feature.
    if (
        not primary
        - EXCLUDE
        - {"surface", "feature", "detail", "material", "original", "brief"}
    ):
        primary |= detail - EXCLUDE
    if primary & {"entry", "entrance", "doorway"}:
        primary.add("door")
    if primary & {"canopy", "crown"} and detail & PLANTS:
        primary.add("branch")
    if primary & PLANTS:
        primary |= {"branch"}
    if primary & OPENINGS:
        primary |= {"glazing"}
    if primary & LATTICE:
        primary |= {"lattice"}
    return primary, detail


def relevant(row, domain, primary, detail, hit=None):
    hit = hit or {}
    precise = bool(hit.get("parts"))
    related = hit.get("similarity", 0) >= 0.52
    local = keywords(row["section"].split(" - ")[-1].split(".")[0])
    tag = keywords(row["techniques"])
    if row["set"] == "5770" and "boat" in local:
        family = "marine"
    else:
        family = SCOPE.get(row["set"], "")
    if family != domain and not (primary & (PLANTS | LINKS) & tag):
        return 0
    if (
        domain == "architecture"
        and row["set"] == "10214"
        and not primary & {"bridge", "suspension", "cable", "truss", "arch", "tower"}
    ):
        return 0
    if row.get("inventory"):
        # Tag names refer to this exact excerpt. Original named studies carry set-wide tags.
        if row.get("fragment") and {"30046", "60607"} & row["inventory"].keys():
            # Glazing alone is not evidence of a decorative grille.
            if (primary | detail) & keywords(
                "glass glazed glazing clear transparent"
            ) and not ((primary | detail) & LATTICE):
                return 0
            if (
                not precise
                and not primary & (LATTICE | {"door", "entry"})
                and not (detail & LATTICE and primary & OPENINGS)
            ):
                return 0
            if (
                "60607" in row["inventory"]
                and not precise
                and not ((primary | detail) & LATTICE)
            ):
                return 0
        if "branch" in tag and not primary & PLANTS and not (precise or related):
            return 0
        terms = primary & (tag - EXCLUDE)
        if not terms and not (precise or related):
            return 0
        bonus = 0
        if row.get("fragment") and {"30046", "60607"} & row["inventory"].keys():
            bonus = 12 if "30046" in row["inventory"] else 10
            if primary & LATTICE and "60607" in row["inventory"]:
                bonus += 6
        if "branch" in tag:
            bonus = 8 + min(8, row["inventory"].get("2417", 0))
        return 4 * max(1, len(terms)) + min(3, len(detail & tag)) + bonus
    if related and local - keywords(row["title"]):
        # A named excerpt with a strong semantic match can be retrieved even
        # when the planner and local inventory use different terminology.
        return (
            5 * max(1, len(primary & local))
            + 2 * len(primary & tag)
            + min(2, len(detail & local))
        )
    if domain == "architecture" and not (primary & local):
        return 0
    match = primary & local
    # A generic family tag alone cannot turn a propeller into a seat reference.
    if not match and (not primary & tag or len(local - keywords(row["title"])) > 0):
        return 0
    return 5 * len(match) + 2 * len(primary & tag) + min(2, len(detail & local))


def plan_domain(text, features):
    # An unfamiliar subject name can still have one unambiguous inspected family.
    families = {f["family"] for f in features if f.get("family") in DOMAINS}
    if domain := subject(text):
        return domain
    if len(families) == 1:
        return next(iter(families))
    # Occupations often have no exact catalog keyword or family annotation.
    if not families:
        cues = tokens(" ".join(f.get("section", "") for f in features))
        anatomy = (
            "face head neck",
            "arm arms hands gloves",
            "legs trousers boots feet",
            "torso chest coat",
        )
        if sum(bool(cues & tokens(group)) for group in anatomy) >= 3:
            return "figure"
    # Use a unique reviewed subject cue for unfamiliar prompt vocabulary.
    from .hybrid import terms
    from .materials import ALIASES
    from .source_choice import SHAPE, pose

    colors = {word for name in ALIASES for word in name.split()}
    intent = terms(text) - colors - SHAPE
    matches = {
        row["domains"][0]
        for row in portfolio.catalog().values()
        if row["kind"] == "model"
        and row.get("replay_verified")
        and row["id"].startswith("reviewed-")
        and (
            intent & terms(row["feature"])
            or len(intent & terms(row["shape"])) >= 2
            or pose(intent) & pose(terms(row["shape"]))
        )
    }
    return next(iter(matches)) if len(matches) == 1 else ""


def choose_features(text, features, limit=6, *, search=None):
    family = plan_domain(text, features)
    matches = []
    for f in features:
        primary, detail = feature_terms(f)
        local = f.get("family", family)
        techniques = [
            k
            for k, terms in RECIPES.items()
            if (local == "architecture" or (k == "woodland" and primary & PLANTS))
            and ((primary | (detail if k == "lattice" else set())) & tokens(terms))
        ]
        hits = search.hits.get(f["id"], {}) if search else {}
        scores = []
        for r in index():
            hit = hits.get("catalog:" + r["id"], {})
            score = relevant(r, local, primary, detail, hit)
            if not score and "level" in hit:
                score = relevant(r, local, set(hit["matches"]), detail, hit)
            if score > 0:
                scores.append((round(score + 8 * hit.get("score", 0), 4), r))
        scores.sort(key=lambda pair: (-pair[0], pair[1]["parts"], pair[1]["id"]))
        matches.append(
            {
                "id": f["id"],
                "section": f["section"],
                "techniques": techniques,
                "candidates": [r["id"] for _, r in scores[:3]],
                "score": scores[0][0] if scores else 0,
                "priority": f["priority"],
            }
        )
    selected = []

    def add(key):
        if key not in selected and len(selected) < limit:
            selected.append(key)

    for match in sorted(
        matches, key=lambda x: (x["priority"] == "optional", -x["score"])
    ):
        if match["candidates"]:
            add(match["candidates"][0])
    for match in matches:
        if "lattice" in match["techniques"]:
            for key in match["candidates"][1:]:
                if next(r for r in index() if r["id"] == key).get("fragment"):
                    add(key)
    for m in matches:
        m["references"] = [key for key in m["candidates"] if key in selected]
    return {"domain": family, "features": matches, "references": selected}


def refresh(d, description):
    if not d.lookup or d.o.strategy != "G" or not d.target:
        return
    path = d.path / "feature-studies.json"
    from . import retrieval

    # A secondary object in the prompt must not override a clear primary subject.
    text = description + " " + d.o.prompt
    primary = description if subject(description) else text
    retrieval.begin(d, plan_domain(primary, d.target))
    plan = choose_features(primary, d.target, search=getattr(d, "retrieval", None))
    studies = portfolio.select(plan["domain"], d.target, getattr(d, "retrieval", None))
    if plan["domain"] == "bird":
        from .designer import standing_bird

        plan["standing"] = standing_bird(text)
    if studies:
        plan["studies"] = studies
    write_json(path, plan)
    restore(d, plan)
    file = d.path / "request.json"
    if file.exists():
        request = json.loads(file.read_text())
        request.update(references=plan["references"], sets=d.sets)
        write_json(file, request)
    (d.path / "system.txt").write_text(d.sys)


def restore(d, plan):
    from .designer import template

    d.feature_plan = plan
    table = {r["id"]: r for r in index()}
    d.refs = [table[k] for k in plan["references"] if k in table]
    if plan["domain"] == "figure" and d.o.workshop and "jointArm(" not in d.sys:
        d.sys += "\n" + template("figure")
    architecture = plan["domain"] == "architecture"
    if (
        architecture
        and "function gable" not in d.sys
        and "gable(x,z,y,w,d," not in d.sys
    ):
        d.sys += "\n" + template("architecture")
    if plan["domain"] == "bird":
        if "walkingFeet(" not in d.sys and "grip(" not in d.sys:
            bird = "plumage" if plan.get("standing") else "nature"
            d.sys += "\n" + template(bird)
    trees = plan["domain"] == "woodland" or any(
        "woodland" in f["techniques"] for f in plan["features"]
    )
    if (architecture or trees) and "understory(x,z,y," not in d.sys:
        d.sys += "\n" + template("woodland")
    # The catalog titles used for web photo discovery need not be design hints.
    d.sets = [
        r for r in d.sets if any(r["number"].split("-")[0] == a["set"] for a in d.refs)
    ]


def blocks(d, focus=None, *, studies=None):
    plan = d.feature_plan
    if not plan:
        return []
    rows = [f for f in plan["features"] if focus is None or f["id"] in focus]
    reference = d.path / "body-study" / "coupe-example.json"
    if reference.is_file():
        # Prefer the validated region chosen for this exact target over an
        # unrelated catalog fragment with the same broad topic.
        sections = json.loads(reference.read_text()).get("sections", [])
        covered = {i for section in sections for i in section["ids"]}
        rows = [f for f in rows if f["id"] not in covered]
    lines = []
    for row in rows:
        options = row["techniques"] + row["references"]
        if options:
            lines.append(f"#{row['id']} {row['section']} → " + ", ".join(options))
    extra = portfolio.blocks(d, focus, studies)
    if not lines:
        return extra
    result = [
        api.say(
            "Construction options for each ID. Match the subject and its scale first. Study only the relevant connections. Never reproduce a donor model. An empty match is fine.\n"
            + "\n".join(lines)
        )
    ]
    for r in d.refs:
        ids = [row["id"] for row in rows if r["id"] in row["references"]]
        if not ids:
            continue
        a = inspect_assembly(r["id"])
        # Keep every support in a measured local excerpt. The older index
        # also includes entire models, which must only contribute a sample.
        parts = a["placements"]
        priority = {
            "2417",
            "2423",
            "3937",
            "3938",
            "60592",
            "38320",
            "60601",
            "60602",
            "60607",
            "30046",
        }
        order = (
            list(range(len(parts)))
            if a.get("inventory")
            else sorted(
                range(len(parts)),
                key=lambda j: (parts[j].split()[-1][:-4] not in priority, j),
            )[:14]
        )
        sites = [site for site in a["studs_index_xyz_normal"] if site[0] in order][:6]
        adaptation = (
            "Brickwith adaptation. Some original details may be omitted. "
            if a.get("stocked_excerpt")
            else ""
        )
        result += [
            api.say(
                f"{r['id']} for {ids} · {r['title']} / {r['section']} by {r['author']}. {r['study_note']} "
                f"{adaptation}Size {r['dimensions_ldu']} LDU. 20 per stud, 8 per plate. Down is +y. "
                f"Measured part rows with original indices and sample stud normals {sites}. Only use supported Lua commands.\n"
                + "\n".join(f"{j} {parts[j]}" for j in order)
            ),
            api.image_block(REF / r["preview"], 360),
        ]
    return result + extra
