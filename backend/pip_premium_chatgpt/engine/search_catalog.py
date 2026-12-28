"""Searchable descriptions of reviewed records, kept separate from construction code."""

from dataclasses import dataclass

from .car_library import REGIONS


@dataclass(frozen=True)
class Record:
    kind: str
    key: str
    feature: str
    details: str
    parts: tuple = ()

    @property
    def id(self):
        return f"{self.kind}:{self.key}"

    @property
    def text(self):
        text = f"{self.feature}. {self.details}"
        if self.parts:
            text += " Parts " + " ".join(self.parts[:18])
        # A single index entry must fit the bounded batched embedding request.
        return " ".join(text.split()).encode()[:2000].decode(errors="ignore")


def section_text(meta, name):
    sections = meta.get("sections")
    if sections is None:
        return meta["technique"]
    if isinstance(sections, dict):
        value = sections.get(name)
        if isinstance(value, str):
            return value.strip()
    return ""


def records(methods, cars, references):
    for key, item in methods.items():
        yield Record(
            "technique",
            key,
            item["feature"],
            f"{item['shape']}. {item['benefit']} {item['how']}",
            tuple(item.get("parts", ())),
        )
    for name, meta in cars.items():
        yield Record(
            "body",
            name,
            meta["title"],
            f"{meta['layout']} {meta.get('profile', '')} {meta['technique']}",
        )
        for region in REGIONS:
            description = section_text(meta, region)
            if description:
                yield Record("section", f"{name}/{region}", region, description)
    for row in references:
        inventory = tuple(row.get("inventory", {}))
        # Titles on older reference rows describe the complete set. Only give
        # local labels and inventory terms the weight of an exact part match.
        location = row["section"].split(" - ")[-1].split(".")[0]
        tags = row["techniques"] if inventory else ""
        yield Record(
            "catalog",
            row["id"],
            f"{location} {tags}".strip(),
            f"{row['title']}. {row['study_note']}",
            inventory,
        )


def registered_records():
    from . import car_library, coupe_examples, portfolio, references, techniques

    return list(
        records(
            techniques.choices(), car_library.registered(coupe_examples.LIBRARY), references.index()
        )
    ) + list(portfolio.documents())
