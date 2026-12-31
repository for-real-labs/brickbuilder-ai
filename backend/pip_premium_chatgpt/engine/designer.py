"""Prompt assembly is independent of the scoring and comparison code."""

import json
import re
import time
from dataclasses import asdict, dataclass
from pathlib import Path

from . import provider as api
from . import targets
from .catalog import find_sets
from .paths import REF, RUNS, write_json
from .references import find_references, inspect_assembly

PROMPTS = Path(__file__).with_name("prompts")


def template(name):
    return (PROMPTS / (name + ".txt")).read_text()


def standing_bird(prompt):
    """Offer the slim torso, fan and foot assemblies for relevant bird requests."""
    return bool(
        re.search(
            r"\b(?:pigeons?|doves?|peafowl|peacocks?|peahens?|pheasants?|quails?|partridges?|grouse|roadrunners?|turkeys?|roosters?|cranes?|flamingos?|herons?|egrets?|ostrich(?:es)?)\b|\b(?:standing|freestanding|crested) birds?\b",
            prompt,
            re.IGNORECASE,
        )
    ) and not re.search(
        r"\b(?:tower crane|construction crane|mobile crane|crane truck|turkey dinner)\b",
        prompt,
        re.IGNORECASE,
    )


def touring_car(prompt):
    """Show the large bodywork options only when a road car is relevant."""
    return bool(
        re.search(
            r"\b(?:coup[eé]s?|sports? cars?|roadsters?|convertibles?|targas?|fastbacks?|grand tourers?|touring cars?|sedans?|saloons?|hatchbacks?|cars?|suvs?|crossovers?|tesla|electric vehicles?|bmw|porsche|ferrari|corvette|mustang|miata|jaguar e-type)\b",
            prompt,
            re.IGNORECASE,
        )
    ) and not re.search(
        r"\b(?:horses?|stallions?|p-?51|motorcycles?|motorbikes?|boxcars?|train cars?|cable cars?|minifig(?:ure)?|[4-9][ -]stud(?:s)?[ -]wide)\b",
        prompt,
        re.IGNORECASE,
    )


def passenger_car(prompt):
    """Use the number of rows and body type to retrieve relevant attachment layouts."""
    return bool(
        re.search(
            r"\b(?:(?:4|four)[ -]door|two[ -]row|sedans?|saloons?|suvs?|crossovers?|hatchbacks?|model [3ysx])\b",
            prompt,
            re.IGNORECASE,
        )
    )


@dataclass
class Options:
    run: str
    prompt: str
    photos: tuple = ()
    strategy: str = "G"
    model: str = "opus"
    effort: str = "medium"
    cache: bool = False
    history: str = "compact"
    cap: float = 0.80
    case: str = ""
    max_tokens: int = api.MAX_OUTPUT
    revisions: int = 1
    workshop: bool = False
    revise_model: str = "opus"
    nature: bool = False
    selection_model: str = "opus"
    critique_model: str = "opus"
    reference_search: bool = True
    retrieval: str = "auto"
    invent: bool = True

    def check(self):
        from .retrieval import MODES

        if self.retrieval not in MODES:
            raise ValueError("Retrieval mode")
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,70}", self.run):
            raise ValueError("Invalid run ID")
        if self.strategy not in list("ABCDEFG"):
            raise ValueError("Invalid strategy")
        if not (0 < self.cap <= 2 and 0 <= self.revisions <= 5):
            raise ValueError("Budget/revision limit")
        if type(self.max_tokens) is not int or not 0 < self.max_tokens <= api.MAX_OUTPUT:
            raise ValueError(f"Output limit must be 1–{api.MAX_OUTPUT} tokens")
        for name in (
            self.model,
            self.revise_model or self.model,
            self.selection_model,
            self.critique_model or self.model,
        ):
            if name not in api.MODELS and name not in api.RATES:
                raise ValueError("Unpriced model")
        if self.history not in ("compact", "full"):
            raise ValueError("History mode")
        if (
            not isinstance(self.prompt, str)
            or not self.prompt.strip()
            and not self.photos
            or len(self.prompt) > 12000
            or len(self.photos) > 5
        ):
            raise ValueError("Bad inputs")


class Design:
    def __init__(self, opts, *, lookup=True):
        opts.check()
        self.o = opts
        self.path = RUNS / opts.run
        self.ctx = []
        self.target = []
        self.outlines = []
        self.surfaces = []
        self.examples = []
        self.lookup = lookup
        self.feature_plan = None
        self.retrieval = None
        self.prepared = False
        self.sys = template("design") + "\n"
        if opts.strategy in ("F", "G"):
            self.sys += template("solid") + "\n"
        if opts.strategy == "G":
            self.sys += template("craft") + "\n"
        if opts.workshop and opts.strategy == "G":
            self.sys += template("panels") + "\n"
            self.sys += template("profiles") + "\n"
        if opts.nature:
            self.sys += template("nature") + "\n"
        elif opts.strategy == "G" and opts.workshop and standing_bird(opts.prompt):
            self.sys += template("plumage") + "\n"
        elif opts.strategy == "G" and opts.workshop and touring_car(opts.prompt):
            if passenger_car(opts.prompt):
                self.sys += template("road") + "\n" + template("passenger") + "\n"
            else:
                self.sys += template("road") + "\n" + template("vehicles") + "\n"
                if opts.photos:
                    self.sys += template("passenger") + "\n"
        self.sys += template("end")
        self.refs = []
        self.sets = []
        if lookup and opts.strategy in ("B", "C", "D", "G"):
            road = touring_car(opts.prompt)
            if road or not (opts.workshop and opts.strategy == "G"):
                self.refs = find_references(opts.prompt, 3, unique=True, road_car=road)
            self.sets = find_sets(opts.prompt, 4, road_car=road)

    def photo_vehicle(self, vehicle):
        """Enable car tools after the existing vision stage identifies a road car."""
        if not self.o.photos or self.o.strategy != "G" or not self.o.workshop:
            return
        group = vehicle.get("layout")
        tool = (
            {"passenger": "passenger", "coupe": "vehicles"}.get(group)
            if isinstance(group, str)
            else None
        )
        if not tool or template(tool) in self.sys:
            return
        end = template("end")
        library = "" if template("road") in self.sys else template("road") + "\n"
        self.sys = self.sys.removesuffix(end) + library + template(tool) + "\n" + end
        (self.path / "system.txt").write_text(self.sys)

    def input(self):
        from .techniques import suggestions

        items = targets.original(self) + targets.checklist(self) + suggestions(self)
        if self.feature_plan:
            from .features import blocks

            return items + blocks(self)
        if self.refs:
            items.append(
                api.say(
                    "Independent technique studies, for inspiration only. The brief takes precedence. Catalog search: "
                    + json.dumps(self.sets)
                )
            )
        for ref in self.refs:
            items += [
                api.say(
                    f"{ref['title']} / {ref['section']} by {ref['author']}. {ref['study_note']}"
                ),
                api.image_block(REF / ref["preview"], 360),
            ]
            if self.o.strategy != "B":
                a = inspect_assembly(ref["id"])
                items.append(
                    api.say(
                        "Measured LDraw fragment, units of 1/20 stud, +y down. 8 LDU per plate. Extents "
                        + str(a["dimensions_ldu"])
                        + ". Placements then example studs [part index,x,y,z,nx,ny,nz]. Use only our supported functions.\n"
                        + "\n".join(a["placements"][:12])
                        + "\n"
                        + str(a["studs_index_xyz_normal"][:5])
                    )
                )
        return items

    def start(self):
        self.path.mkdir(parents=True, exist_ok=False)
        write_json(
            self.path / "request.json",
            dict(
                **asdict(self.o),
                started=time.time(),
                references=[r["id"] for r in self.refs],
                sets=self.sets,
            ),
        )
        (self.path / "system.txt").write_text(self.sys)
        # Store the exact construction library alongside the design. No previous
        # designs are provided to the generator or loaded back into the sandbox.
        library = self.path / "library"
        library.mkdir()
        for helper in Path(__file__).parent.glob("*.lua"):
            (library / helper.name).write_bytes(helper.read_bytes())

    def call(
        self,
        phase,
        items,
        maximum=None,
        model=None,
        system=None,
        context=None,
        limit=None,
        effort=None,
    ):
        messages = (context or []) + [dict(role="user", content=items)]
        text, status = api.complete(
            self.o.run,
            phase,
            system or self.sys,
            messages,
            model=model or self.o.model,
            effort=effort or self.o.effort,
            cache=self.o.cache,
            max_tokens=maximum or self.o.max_tokens,
            cap=min(self.o.cap, limit or self.o.cap),
        )
        (self.path / (phase + ".txt")).write_text(text)
        if not text.strip():
            raise ValueError("No model text. Stop status " + status)
        return text, status

    def draft(self, retry=False):
        if self.o.strategy == "D":
            from .modules import modular

            return modular(self)
        from . import body_study, figure_draft, premium_studies

        targets.prepare(self)
        body_study.prepare(self)

        from . import figure_edits, study_edits

        items = self.input()
        library = RUNS.parent / "assembly-library.json"
        if self.o.workshop:
            from .opportunities import guide

            self.assembly_guidance = guide(self, library)
        from .bearing_plan import reserve

        name = study_edits.select(self)
        figure = not name and figure_edits.compatible(self)
        reservation = reserve(self, name, figure)
        if not reservation:
            if name:
                return study_edits.draft(self, items, name, retry=retry)
            if figure:
                return figure_edits.draft(self, items, retry=retry)
        message = getattr(self, "assembly_guidance", "")
        if message and message not in getattr(self, "sys", ""):
            self.sys = getattr(self, "sys", "") + "\n" + message
        # Only show the seated alternative when no more specific build fits.
        items += premium_studies.evidence(self) or figure_draft.evidence(self)
        if getattr(self.o, "invent", False) and self.o.workshop and self.o.strategy == "G":
            from . import invention

            items.extend(invention.evidence(self))
        if reservation:
            if reservation not in self.sys:
                self.sys += "\n" + reservation
                (self.path / "system.txt").write_text(self.sys)
            items.append(
                api.say(
                    "Build around the reserved bearing plan. Start with the support and working load, leave room for their motion, then add the shell and details. Prefer the bearing helper for its measured source footprint and use a different connection when necessary. Avoid oversized static backdrops."
                )
            )
        items.append(api.say("Design and build it now. "))
        if retry:
            items.append(
                api.say(
                    "The earlier response exhausted the available output without a completed program. Write a compact, runnable version directly."
                )
            )
            text, status = self.call(
                "fresh", items, model=self.o.revise_model or self.o.model, effort="low"
            )
        else:
            # The draft may grow to fit the budget. Keep a share for visual
            # feedback on E/G, and release all of it if revision is disabled.
            limit = self.o.cap
            if self.o.revisions and self.o.strategy in ("E", "G"):
                limit -= min(self.o.cap / 5, 0.32)
            text, status = self.call("draft", items, limit=limit)
        self.ctx = [dict(role="user", content=items), dict(role="assistant", content=text)]
        return extract(text), status


def extract(text):
    chunks = re.findall(r"```(?:lua|Lua)?[ \t]*\n([\s\S]*?)(?:\n```|$)", text)
    return "\n".join(chunks).strip() if chunks else text.strip()
