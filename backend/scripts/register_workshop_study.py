"""Register the exact, digitally checked LDraw revision named in an approved study brief."""

import argparse
import json
import re
from pathlib import Path

from pip_premium_chatgpt.engine import features, ldraw, physical
from pip_premium_chatgpt.engine.paths import REF
from pip_premium_chatgpt.engine.portfolio import fingerprint
from pip_premium_chatgpt.engine.study_keywords import expanded
from scripts.build_pip_portfolio import Book


def manifest(brief):
    """Keep one-based selection lists compact in the reviewable metadata."""
    return (
        re.sub(
            r"\[\s*(?:\d+,\s*)*\d+\s*\]",
            lambda m: json.dumps(json.loads(m[0])),
            json.dumps(brief, indent=2),
        )
        + "\n"
    )


def variant(entry, kind, domain, key):
    """Link to a stable original. Distinct examples keep independent geometry and history."""
    if "variant_of" not in entry and "use_when" not in entry:
        return {}
    from pip_premium_chatgpt.engine import portfolio, techniques

    parent = entry.get("variant_of")
    condition = entry.get("use_when")
    if not isinstance(condition, str) or not condition.strip() or not isinstance(parent, str):
        raise ValueError("A variant needs an original ID and a fit condition")
    library = portfolio.catalog() if kind == "section" else techniques.choices()
    base = library.get(parent)
    if not base or parent == key or base.get("variant_of"):
        raise ValueError("Link a variant directly to an existing original")
    if kind == "section" and base["kind"] != "section":
        raise ValueError("A section needs an original section")
    if base.get("domains") and domain not in base["domains"]:
        raise ValueError("Variant and original must have compatible domains")
    return {"variant_of": parent, "use_when": condition.strip()}


def register(parts, brief, *, directory=REF / "portfolio"):
    key = brief["id"]
    if not re.fullmatch("[a-z][a-z0-9-]{1,55}", key) or brief["domain"] not in features.DOMAINS:
        raise ValueError("Use a safe slug and a known domain")
    if not all(
        isinstance(brief.get(k), str) and brief[k].strip()
        for k in ("title", "shape", "lesson", "author", "license")
    ):
        raise ValueError("Missing study metadata")
    identity = fingerprint(parts)
    if identity != brief.get("placement_sha256"):
        raise ValueError("Geometry differs from the reviewed build")
    if fingerprint(parts, ordered=True) != brief.get("ordered_sha256"):
        raise ValueError("Section numbers refer to another ordering of these parts")
    mode = brief.get("mode", "reviewed")
    if mode not in ("visual", "reviewed") or not parts:
        raise ValueError("Use visual or reviewed mode and a nonempty model")
    visual = mode == "visual"
    if not visual:
        report, _, order, _ = physical.analyze(parts)
        if not (
            report["valid"]
            and report["exportable"]
            and not report["weak_links"]
            and len(order) == len(parts)
            and report["assembly"]["replay_verified"]
        ):
            raise ValueError("This build does not pass workshop assembly checks")
    name = mode + "-" + key
    advisory = "Visual reference only. Connections and assembly unverified. " if visual else ""
    flags = {"visual_only": True, "replay_verified": False} if visual else {}
    book = Book(name)
    credit = {
        "author": brief["author"],
        "license": brief["license"],
        "source": "Visual study" if visual else "Workshop assembly",
        "placement_sha256": identity,
        "replay_verified": not visual,
    }
    # A verified host can document attachments without becoming a body candidate.
    sections_only = brief.get("sections_only", False)
    if not isinstance(sections_only, bool) or (sections_only and (visual or not brief["sections"])):
        raise ValueError("Section-only registration needs reviewed sections")
    if not sections_only:
        book.add(
            name,
            "model",
            brief["domain"],
            brief["title"],
            expanded(
                brief["domain"], brief, brief["shape"], {p.part for p in parts}, title=brief["title"]
            ),
            advisory + brief["lesson"],
            "Study the silhouette."
            if visual
            else "Reuse the mounting principles at the subject's proportions.",
            parts=parts,
            visual_only=visual,
            **credit,
        )
    if sections_only:
        # Retain the evidence for each published placement without storing
        # geometry for unrelated or private parts of the source.
        flags = {
            "sections_only": True,
            "host_ordered_sha256": brief["ordered_sha256"],
            "host_replay_verified": True,
        }
    for section in brief["sections"]:
        indices = section["placements"]
        if (
            not indices
            or any(type(i) is not int or not 1 <= i <= len(parts) for i in indices)
            or len(set(indices)) != len(indices)
            or not section["lesson"].strip()
            or not section["feature"].strip()
        ):
            raise ValueError("A section needs an exact placement selection and a lesson")
        source = name + "-" + section["id"]
        selected = [parts[i - 1] for i in indices]
        if sections_only and fingerprint(selected, ordered=True) != section.get("ordered_sha256"):
            raise ValueError("Section does not match its approved placements")
        book.add(
            source,
            "section",
            brief["domain"],
            expanded(brief["domain"], section, section["feature"], {p.part for p in selected}),
            brief["title"],
            advisory + section["lesson"],
            "Study proportions." if visual else "Study the connection to the host.",
            parts=selected,
            **flags,
            key_parts=list(section.get("part_keywords", {})),
            section=section["id"],
            parent=name,
            source=name,
            author=brief["author"],
            license=brief["license"],
            **variant(section, "section", brief["domain"], source),
        )
        # Reusable, measured assembly lessons are independently searchable
        # even when they need no new Lua command. Never report them as executed.
        inventory = list(dict.fromkeys(p.part for p in selected))
        for technique in section.get("techniques", []):
            if not all(
                isinstance(technique.get(field), str) and technique[field].strip()
                for field in ("id", "feature", "shape", "how", "benefit")
            ):
                raise ValueError("A technique needs an identifier, cues, steps and benefit")
            used = technique.get("parts", inventory)
            if not used or not isinstance(used, list) or set(used) - set(inventory):
                raise ValueError("Technique cites parts outside its section")
            method = f"lesson-{key}-{technique['id']}"
            book.add(
                method,
                "lesson",
                brief["domain"],
                expanded(brief["domain"], technique, technique["feature"], used),
                technique["shape"],
                advisory + technique["how"],
                technique["benefit"],
                parts_list=[part for part in used if part in book.records[source]["parts"]],
                **flags,
                studies=[source],
                **variant(technique, "technique", brief["domain"], method),
                source=source,
                author=brief["author"],
                license=brief["license"],
            )
    if (directory / f"{name}.zip").exists():
        raise FileExistsError(
            "Use a new revision ID or explicitly compare the replacement in a separate directory"
        )
    if visual:
        directory.mkdir(parents=True, exist_ok=True)
        with (directory / f"{name}.ldr").open("x") as model:
            for label in (brief["title"], "Author: " + brief["author"], brief["license"]):
                model.write("0 " + " ".join(label.split()) + "\n")
            model.write("0 Visual reconstruction. Assembly unverified.\n")
            model.writelines(p.line() + "\n" for p in parts)
    book.save(directory)
    (directory / f"{name}.json").write_text(manifest(brief))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    parser.add_argument("brief", type=Path)
    args = parser.parse_args()
    brief = json.loads(args.brief.read_text())
    register(ldraw.load(args.model), brief)
    if brief.get("mode", "reviewed") == "reviewed":
        from pip_premium_chatgpt.engine.opportunities import refresh

        print(f"Indexed {refresh()} verified mounting options across Premium examples")
