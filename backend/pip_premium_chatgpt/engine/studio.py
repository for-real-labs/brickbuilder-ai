"""A single workshop conversation with bounded, job-local construction tools."""

import re
import time
from collections import Counter

from . import (
    adaptation,
    body_study,
    export,
    parts,
    provider,
    review,
    section_fit,
    study_edits,
    targets,
)
from .designer import extract
from .paths import RUNS, write_json
from .provider import say
from .render import render

TOOLS = """
You are the building agent. Keep one working Lua program for this job. Your output
protocol overrides earlier formatting instructions. Respond with tool calls only.
Start each call on its own line with @ followed by its name. Batch related calls.
At most 12 tools per response. After @run_script, inspect the result before editing
again in your next response. Never simulate tool output.
The text after a command up to the next @ line is its argument. No JSON required.
@notes short factual design decisions, constraints and next checks, never reasoning
@find_examples optional name/domain fragment (reviewed assemblies)
@extract_assembly example-id optional section (inspect placements, not executable code)
@find_parts part number or words in its name (stocked colors)
@read_script optional previous version such as v1
@edit_script followed by complete Lua on subsequent lines; or replace one unique
literal block by giving old text, a line containing only >>>, then replacement text
@restore v2 restore an earlier version exactly, then patch or inspect it
@run_script compile a complete candidate, check assembly and cache standard renders
@run_script probe test a partial construction, excluded from final selection
@check_connections inspect current connections and errors
@validate_assembly check replay and physical eligibility
@render_model optional yaw elevation in degrees for an extra camera
@view_image one or more of front rear side angle custom
@finish_model optional verified version such as v1

The selected assembly is already loaded when provided. Keep its working joints.
Record in @notes which assemblies suit the request and which joints to keep.
Keep compatible chains intact, including their length and working connections.
After a verified baseline, test one promising compatible assembly from another
example when budget permits. A working baseline is a fallback, not a reason
to skip a measured alternative. Prioritize a suggested fit as your next batch
before cosmetic edits. Run it separately and inspect both versions. Compare
useful movement, stability, construction and appearance. Record the tradeoff
in @notes. Keep the baseline if the trial fails or does not improve the build.
Respect the request and skip incompatible ideas. Do not invent extra requirements.
Record the identity features you need in @notes. Build a complete, recognizable
candidate FIRST, including its focal features, distinctive proportions, finished
tips and a deliberate color scheme. Preserve depth and expressive shaping. Avoid leaving temporary stubs.
In your first turn aim for @notes, @edit_script, @run_script and @view_image rear side.
For an editable study, mark a section adapt if ANY original detail might be
removed, even if the structural core stays. Preserve means zero removals.
Keep both sides of each joint, or remove the entire conflicting pair. Track
small attached trims when cutting supports. On failure, repair the listed
sites only. Do not start a second redesign until this edit passes.
Use small local edits for fit failures. Keep complete candidates as checkpoints.
A passing fit only confirms mechanics. Inspect the actual renders from more than
one direction. Check for missing requested features, accidental duplicates,
unintended exposed hardware, stray colors, and awkward joins between new and
inherited shapes. If you see a specific weakness, refine it on the best checkpoint.
Avoid replacing a good assembly for a minor detail. Preserve the gains between
versions. If a later idea fails, use @restore instead of recreating the whole program.
Use probes only for necessary isolation. Return to a complete build immediately.
Finish your strongest complete candidate before the remaining budget runs out.
"""
CALL = re.compile(r"^@([a-z_]+)\b", re.MULTILINE)


def commands(text):
    matches = list(CALL.finditer(text))
    if not matches or len(matches) > 12:
        raise ValueError("Send 1 to 12 @tool_name calls")
    for i, match in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        yield match[1], text[match.end() : end].strip()


def edit(source, change):
    old, sep, new = (change + "\n" if change.endswith("\n>>>") else change).partition(
        "\n>>>\n"
    )
    if sep:
        if not old or source.count(old) != 1:
            raise ValueError("Patch must match once. Read the current script.")
        result = source.replace(old, new, 1)
    else:
        result = extract(change)
    if not result or len(result) > 100_000:
        raise ValueError("Expected a complete script up to 100000 characters")
    return result


def find_parts(query):
    words = query.lower().split()
    hits = []
    for n in sorted(parts.APPROVED, key=lambda n: (n != query, len(n), n)):
        title = export.title(n)
        if all(word in (n + " " + title).lower() for word in words):
            hits.append(f"{n} {title} colors {sorted(parts.colors(n))}")
            if len(hits) == 10:
                break
    return "\n".join(hits) or "No supported part matches"


def inspect_assembly(query):
    name, _, section = query.partition(" ")
    if name not in study_edits.sources():
        raise ValueError("Use an ID from find_examples")
    model, digest = study_edits.base(name)
    counts = Counter(p.section for p in model)
    rows = [
        f"{i} {p.line()}"
        for i, p in enumerate(model, 1)
        if not section or p.section == section
    ]
    return (
        f"{name} {digest} sections {dict(counts)}. First 32 placements:\n"
        + "\n".join(rows[:32])
    )


def cut_neighbors(meta, issues):
    """Identify removed supports next to disconnected original placements."""
    loose = {
        i
        for row in issues
        if row[0] == "disconnected"
        for i in row[1:]
        if type(i) is int
    }
    if not loose or not meta.get("removed"):
        return ""
    removed = set(meta["removed"])
    graph, _ = study_edits.interfaces(meta["source"], meta["ordered_sha256"])
    kept = [i for i in range(1, meta["original"] + 1) if i not in removed]
    cuts = {}
    for index in sorted(loose):
        if 0 <= index < len(kept):
            source = kept[index]
            lost = sorted({j + 1 for j in graph[source - 1]} & removed)
            if lost:
                cuts[source] = lost[:6]
                if len(cuts) == 10:
                    break
    if not cuts:
        return ""
    return f"\nLoose source ID -> removed original neighbors: {cuts}. Restore support or remove orphan trim."


class Workspace:
    def __init__(self, design):
        self.design = design
        self.path = design.path
        self.code = ""
        self.current = None
        self.finished = None
        self.records = {}
        self.drafts = {}
        self.notes = []
        self.log = []
        self.seen = set()
        self.probes = set()
        self.saved = {}
        self.checkpoint = None
        self.last_error = None
        self.recoveries = []
        self.offered_alternative = False

    def recover(self, turn):
        """Return to the last good branch after the same compile error twice."""
        key = self.current
        if not key or key in self.probes:
            return
        if self.verified(key):
            self.checkpoint = key
            self.last_error = None
            return
        errors = self.records[key].get("errors") or []
        failure = errors[0] if errors and errors[0][0] == "compile" else None
        repeat = failure and failure == self.last_error
        self.last_error = failure
        if not repeat or not self.checkpoint:
            return
        self.invoke("restore", self.checkpoint)
        self.last_error = None
        self.recoveries.append({"turn": turn, "failed": key, "restored": self.current})
        return (
            f"Repeated compile failure. Automatically restored {self.current}. "
            f"Failed script {key} is archived. Read the restored script, then try a "
            "different, smaller change or finish if already complete."
        )

    def verified(self, key):
        return key in self.records and review.eligible(self.records[key])

    def candidates(self):
        return [k for k in self.records if k not in self.probes and self.verified(k)]

    def progress(self):
        candidates = self.candidates()
        text = f"Working version: {self.current or 'unbuilt'}. Verified candidates: {candidates}."
        if not self.current:
            return text
        record = self.records[self.current]
        if self.current in self.probes:
            return text + " Partial probe. Complete the model before submitting."
        if self.current not in candidates:
            if candidates:
                return text + " Repair locally or restore a verified candidate."
            return text + " Prioritize a complete verified version now."
        option = ""
        if not self.offered_alternative:
            option = section_fit.alternative(
                self.design, self.code, validate=lambda src: review.construct(src).ready()
            )
            self.offered_alternative = bool(option)
        meta = record.get("study_adaptation", {})
        sections = meta.get("section_plan", {})
        retained = {
            name: f"{row['retained']}/{row['retained'] + row['removed']}"
            for name, row in sections.items()
        }
        return (
            text + f" Retained/original per section: {retained}. "
            f"Added {len(meta.get('added', []))} placements. Check requested features "
            "and working connections. Retention counts are descriptive, not edit targets."
            + option
        )

    def status(self):
        key = self.current
        if not key:
            raise ValueError("Run the current script first")
        info = self.records[key]
        result = {
            k: info.get(k)
            for k in (
                "parts",
                "components",
                "mechanical_connections",
                "assembly",
                "weak_links",
            )
        }
        issues = info.get("errors", [])[:10]
        msg = f"{key} eligible={self.verified(key)} {result} errors={issues}"[:1700]
        if self.drafts[key] and info.get("study_adaptation") and not self.verified(key):
            msg += "\n" + adaptation.problem_sites(self.drafts[key], issues)
            msg += cut_neighbors(info["study_adaptation"], issues)
        return msg

    def run(self, probe=False):
        if self.code in self.saved:
            self.current = self.saved[self.code]
            if not probe:
                self.probes.discard(self.current)
            return self.status()
        if not self.code:
            raise ValueError("Write a script first.")
        key = f"v{len(self.records) + 1}"
        self.drafts[key], self.records[key] = review.stage(self.path, key, self.code)
        self.current = key
        self.saved[self.code] = key
        if probe:
            self.probes.add(key)
        return self.status()

    def inspect(self, args):
        key = self.current
        if not key or not self.drafts[key]:
            raise ValueError("No constructed model. Run or repair the script.")
        folder = self.path / key
        names = args.split() or ["angle"]
        if len(names) > 4 or not set(names) <= {
            "angle",
            "front",
            "rear",
            "side",
            "custom",
        }:
            raise ValueError("Choose up to four named views")
        blocks = []
        for name in names:
            image = folder / (name + ".png")
            if not image.is_file():
                blocks.append(
                    say(f"{name} unavailable for {key}. Render that camera first.")
                )
                continue
            blocks.extend([say(key + " " + name), provider.image_block(image, 680)])
        if key not in self.seen:
            blocks.extend(review.vehicle_view(folder))
            blocks.append(say(review.REVISION_GUIDANCE))
            self.seen.add(key)
        return blocks

    def invoke(self, tool, args):
        if tool == "notes":
            self.notes.append(args[:800])
            write_json(self.path / "design-notes.json", self.notes)
            return "Saved"
        if tool == "find_examples":
            return str(
                {
                    n: domain
                    for n, domain in study_edits.sources().items()
                    if args.lower() in (n + " " + domain).lower()
                    and "reviewed-" + n not in getattr(self.design, "denied_references", ())
                }
            )
        if tool == "extract_assembly":
            sections = getattr(self.design, "section_fits", {})
            if args in getattr(self.design, "swivels", {}):
                return "\n".join(
                    f"{i} {p.line()}"
                    for i, p in enumerate(self.design.swivels[args].pieces[:80], 1)
                )
            if args in sections:
                return "\n".join(
                    f"{i} {p.line()}" for i, p in enumerate(sections[args][0][:80], 1)
                )
            if "reviewed-" + args.partition(" ")[0] in getattr(self.design, "denied_references", ()):
                raise ValueError("That example was declined")
            return inspect_assembly(args)
        if tool == "find_parts":
            return find_parts(args)
        if tool == "read_script":
            if not args:
                return self.code or "No script yet"
            if args not in self.records:
                raise ValueError("Unknown version")
            return (self.path / args / "design.lua").read_text()
        if tool == "restore":
            if not args:
                raise ValueError("Provide a version ID")
            self.code = self.invoke("read_script", args)
            self.current = args
            (self.path / "working.lua").write_text(self.code)
            return self.status()
        if tool in ("edit_script", "fit_section"):
            if tool == "fit_section":
                self.code = section_fit.append(self.code, args, self.design)
            else:
                self.code = edit(self.code, args)
            self.current = None
            (self.path / "working.lua").write_text(self.code)
            if tool == "fit_section":
                return f"Applied {args}. Run and check connections before accepting."
            return "Saved, run_script required"
        if tool == "run_script":
            if args not in ("", "probe"):
                raise ValueError("Use @run_script or @run_script probe")
            return self.run(probe=args == "probe")
        if tool in ("check_connections", "validate_assembly"):
            return self.status()
        if tool == "render_model":
            if not self.current or not self.drafts[self.current]:
                raise ValueError("Run the script first")
            if not args:
                return "Standard views ready"
            yaw, elevation = map(int, args.split())
            if abs(yaw) > 360 or abs(elevation) > 90:
                raise ValueError("Camera outside range")
            dest = self.path / self.current / "custom.png"
            render(self.drafts[self.current].parts, (yaw, elevation), size=720).save(
                dest
            )
            return "Use @view_image custom"
        if tool == "view_image":
            return self.inspect(args)
        if tool == "finish_model":
            key = args or self.current
            if key in self.probes:
                raise ValueError(
                    "Probe excluded. Restore and run a complete candidate."
                )
            if not self.verified(key):
                raise ValueError("Only a physically verified version can finish")
            self.finished = key
            return "Submitted for independent review"
        raise ValueError("Unknown tool")

    def batch(self, text, turn):
        blocks = []
        ran = False
        before = self.code, self.current
        for tool, args in commands(text):
            if ran and tool in ("edit_script", "restore", "fit_section"):
                blocks.append(
                    say("Paused before the next edit. Inspect the real result first.")
                )
                break
            ran |= tool == "run_script"
            try:
                result = self.invoke(tool, args)
            except (ValueError, KeyError, IndexError, OSError) as error:
                result = f"Error: {str(error)[:400]}"
                if tool in ("edit_script", "restore", "fit_section"):
                    self.code, self.current = before
                    (self.path / "working.lua").write_text(self.code)
                    blocks.append(
                        say(
                            result
                            + " Reverted this batch. Read the script before retrying."
                        )
                    )
                    self.log.append(
                        {
                            "turn": turn,
                            "tool": tool,
                            "version": self.current,
                            "result": result,
                        }
                    )
                    break
            self.log.append(
                {
                    "turn": turn,
                    "tool": tool,
                    "version": self.current,
                    "result": result[:700] if isinstance(result, str) else args[:100],
                    **(
                        {"target": args[:120]}
                        if tool in {
                            "find_examples", "extract_assembly", "find_parts",
                            "render_model", "read_script", "restore", "run_script",
                        } and args
                        else {}
                    ),
                }
            )
            blocks.extend(
                result if isinstance(result, list) else [say(tool + ": " + result)]
            )
            if self.finished or len(blocks) >= 20:
                break
        write_json(self.path / "tool-log.json", self.log)
        if (
            ran
            and self.current
            and self.verified(self.current)
            and self.drafts[self.current] is not None
            and self.current not in self.seen
            and not self.finished
        ):
            blocks.extend(self.inspect("rear side"))
        if ran and not self.finished:
            message = self.recover(turn)
            if message:
                blocks.append(say(message))
        blocks.append(say(self.progress()))
        return blocks


def prepare(design):
    from .opportunities import guide

    targets.prepare(design)
    body_study.prepare(design)
    design.assembly_guidance = guide(design, RUNS.parent / "assembly-library.json")
    name = study_edits.select(design)
    if name:
        items = targets.original(design) + targets.edit_goals(design)
        if hasattr(design, "approved_references"):
            from . import portfolio

            studies = design.feature_plan["studies"]
            items += portfolio.blocks(design, None, {"additional": studies.get("additional", []),
                                                     "sections": studies.get("sections", [])})
        items = study_edits.open_source(design, items, name)
        design.sys += "\n" + section_fit.prepare(design, name)
    else:
        items = design.input()
        if design.assembly_guidance:
            design.sys += "\n" + design.assembly_guidance
    design.sys += "\n" + review.PRESERVE_CONSTRUCTION + "\n" + TOOLS
    (design.path / "studio-system.txt").write_text(design.sys)
    return items


def generate(design):
    from .pipeline import summary

    start = time.monotonic()
    workspace = Workspace(design)
    items = prepare(design)
    errors = []
    history = []
    opts = design.o
    for turn in range(1, 13):
        remaining = opts.cap - provider.spend(opts.run) / provider.USD
        reserve = min(0.20, opts.cap / 5)
        if remaining <= reserve:
            break
        items.append(
            say(
                f"Turn {turn}/12. Approx. ${remaining - reserve:.2f} available before final review. "
                "Use @tool_name lines. Finish after verification, visual review and any affordable fit trial."
            )
        )
        try:
            text, status = design.call(
                f"studio-{turn}",
                items,
                context=history,
                effort="low",
                maximum=min(opts.max_tokens, 40000),
                limit=opts.cap - reserve,
            )
        except (provider.BudgetError, provider.ProviderError, ValueError) as error:
            errors.append({"phase": f"studio-{turn}", "error": str(error)[:250]})
            break
        history.extend(
            [{"role": "user", "content": items}, {"role": "assistant", "content": text}]
        )
        design.ctx = history
        if status != "ok":
            items = [
                say(
                    "Incomplete response was not executed. Issue a short complete batch."
                )
            ]
            continue
        try:
            items = workspace.batch(text, turn)
        except ValueError as error:
            items = [say(str(error))]
        if workspace.finished:
            break
    # A budget or turn limit can land between an edit and its run command.
    # Test this saved version once. Only eligible candidates enter the ballot.
    if workspace.code and not workspace.current:
        workspace.run()
    valid = workspace.candidates()
    if workspace.finished:
        valid.remove(workspace.finished)
        valid.append(workspace.finished)
    chosen = None
    if valid:
        # Independent visual selection and the normal export gate are outside the tool API.
        chosen = review.choose(design, valid, workspace.records)
        if chosen not in valid:
            chosen = valid[-1]
    else:
        errors.append({"phase": "studio", "error": "No verified version"})
    write_json(
        design.path / "studio-result.json",
        {
            "requested": workspace.finished,
            "probes": sorted(workspace.probes),
            "recoveries": workspace.recoveries,
            "verified": valid,
            "selected": chosen,
            "turns": len(history) // 2,
            "tools": len(workspace.log),
        },
    )
    return summary(
        design,
        workspace.records,
        chosen,
        workspace.drafts.get(chosen),
        time.monotonic() - start,
        errors,
    )
