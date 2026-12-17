"""Manual recoloring of saved LDraw revisions, with catalog color validation."""

import asyncio
import logging
import re
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, Field

from fable_agent.kit import to_ldraw

from ..utils.auth import LOCAL_DB_ENABLED
from ..utils.authorization import get_owned_generation_or_403, require_generation_access
from ..utils.generation_storage import generation_storage
from ..utils.pack_ldraw_model import LDrawPacker
from ..utils.parts_catalog import normalize_part_id
from ..utils.pip_source_model import read_source_build
from ..utils.supplier_catalog import get_supplier_catalog

logger = logging.getLogger(__name__)
PLACEMENT = re.compile(r"^\s*1\s+(\d+)\s+((?:\S+\s+){12})(.+\.dat)\s*$", re.IGNORECASE)
SECTION = re.compile(r"^\s*0\s+FILE\s+(.+)$", re.IGNORECASE)
REFERENCE = re.compile(r"^\s*1\s+(\d+)\s+((?:\S+\s+){12})(.+?)\s*$")
GROUP = re.compile(r"^\s*0\s+//\s+(.{1,80})$")


class RecolorGroup(BaseModel):
    part: str
    name: str
    group: str
    color: int
    placements: list[int]
    colors: list[int]


class RecolorRequest(BaseModel):
    part: str = Field(min_length=1, max_length=80)
    group: str = Field(min_length=1, max_length=160)
    color: int = Field(ge=0)
    replacement: int = Field(ge=0)
    placement: int | None = Field(default=None, ge=0)


class RecolorChange(BaseModel):
    placement: int = Field(ge=0)
    replacement: int = Field(ge=0)


class RecolorBatch(BaseModel):
    changes: list[RecolorChange] = Field(min_length=1, max_length=100_000)


class RecolorPiece(BaseModel):
    part: str
    color: int


class RecolorEditor(BaseModel):
    content: str
    pieces: list[RecolorPiece]
    palette: dict[str, list[int]]


def _stocked_colors(part_ids: set[str]) -> dict[str, dict[int, str]]:
    available = defaultdict(dict)
    for (part, color), item in get_supplier_catalog().parts.items():
        if part in part_ids and item.max_quantity != 0:
            available[part][color] = item.name
    return available


class RecolorResult(BaseModel):
    generation_id: str


def recolor_groups(content: str) -> list[RecolorGroup]:
    rows = defaultdict(list)
    model_section, group = True, "Model"
    for index, line in enumerate(content.splitlines()):
        if section := SECTION.match(line):
            group = section[1].strip()[:160]
            model_section = not group.lower().endswith(".dat")
        elif line.strip().upper() == "0 NOFILE":
            model_section = False
        elif model_section and (label := GROUP.match(line)):
            group = label[1].strip() or "Model"
        elif model_section and (placement := PLACEMENT.match(line)):
            try:
                part = normalize_part_id(placement[3])
            except ValueError:
                continue
            rows[part, group, int(placement[1])].append(index)

    part_ids = {key[0] for key in rows}
    available = _stocked_colors(part_ids)
    return [
        RecolorGroup(part=part, group=group, color=color, placements=indices,
                     name=next(iter(available[part].values())),
                     colors=sorted(code for code in available[part] if code != color))
        for (part, group, color), indices in rows.items()
        if any(code != color for code in available[part])
    ]


def recolor_content(content: str, request: RecolorRequest) -> str:
    group = next((row for row in recolor_groups(content)
                  if (row.part, row.group, row.color) == (request.part, request.group, request.color)), None)
    if not group or request.replacement not in group.colors:
        raise ValueError("This part is unavailable in the selected color.")
    if request.placement is not None and request.placement not in group.placements:
        raise ValueError("This piece is unavailable in the selected version.")
    indices = group.placements if request.placement is None else [request.placement]
    lines = content.splitlines(keepends=True)
    for index in indices:
        lines[index] = re.sub(r"^(\s*1\s+)\d+", lambda match: match[1] + str(request.replacement), lines[index], count=1)
    return "".join(lines)


def recolor_editor(content: str) -> RecolorEditor:
    build = read_source_build(content, 100_000)
    pieces = [RecolorPiece(part=p.part, color=p.color) for p in build.placements]
    lines = ["0 FILE recolor-preview.ldr", "0 Recolor preview"]
    for p in build.placements:
        transform = " ".join(format(value, ".12g") for value in (*p.position, *p.matrix))
        lines.append(f"1 {p.color} {transform} {p.part}.dat")
    # Retain local color definitions and embedded part geometry for the preview.
    lines[1:1] = [line for line in content.splitlines() if line.lstrip().startswith("0 !COLOUR ")]
    embedded = False
    for line in content.splitlines():
        if section := SECTION.match(line):
            embedded = section[1].strip().lower().endswith(".dat")
        if embedded:
            lines.append(line)
    palette = {part: sorted(colors) for part, colors in _stocked_colors({p.part for p in pieces}).items()}
    return RecolorEditor(content="\n".join(lines), pieces=pieces, palette=palette)


def recolor_placements(content: str, request: RecolorBatch) -> str:
    """Recolor physical occurrences, preserving steps and cloning only changed assemblies."""
    build = read_source_build(content, 100_000)
    colors = _stocked_colors({p.part for p in build.placements})
    replacements = {}
    for change in request.changes:
        if change.placement in replacements or change.placement >= len(build.placements):
            raise ValueError("This piece is unavailable in the selected version.")
        piece = build.placements[change.placement]
        if change.replacement not in colors[piece.part] or change.replacement == piece.color:
            raise ValueError("This part is unavailable in the selected color.")
        replacements[change.placement] = change.replacement

    blocks = {"": []}
    name = ""
    for line in content.splitlines():
        if section := SECTION.match(line):
            name = section[1].strip().lower()
            if name in blocks:
                raise ValueError("This model has duplicate submodel names.")
            blocks[name] = []
        blocks[name].append(line)
    root = "" if any(REFERENCE.match(line) for line in blocks[""]) else next(iter(list(blocks)[1:]), "")
    copies = {}
    piece_index = 0

    def rewrite(name: str) -> list[str] | None:
        nonlocal piece_index
        lines = blocks[name]
        updated = None
        for index, line in enumerate(lines):
            if not (reference := REFERENCE.match(line)):
                continue
            target = reference[3].lower().replace("\\", "/")
            if target.endswith(".dat"):
                if piece_index >= len(build.placements) or normalize_part_id(target) != build.placements[piece_index].part:
                    raise ValueError("Could not match this model's pieces.")
                replacement = replacements.get(piece_index)
                piece_index += 1
                if replacement is None:
                    continue
                line = line[:reference.start(1)] + str(replacement) + line[reference.end(1):]
            elif target in blocks:
                revised = rewrite(target)
                if revised is None:
                    continue
                number = len(copies) + 1
                copy = f"recolor-{number}.ldr"
                while copy in blocks or copy in copies:
                    number += 1
                    copy = f"recolor-{number}.ldr"
                copies[copy] = [f"0 FILE {copy}", *revised[1:]]
                line = line[:reference.start(3)] + copy
            else:
                continue
            if updated is None:
                updated = list(lines)
            updated[index] = line
        return updated

    rewritten = rewrite(root)
    if piece_index != len(build.placements) or rewritten is None:
        raise ValueError("Could not match this model's pieces.")
    blocks[root] = rewritten
    return "\n".join(line for block in (*blocks.values(), *copies.values()) for line in block)


async def _owned_model(generation_id: UUID, auth_info: dict) -> tuple[dict, str]:
    if generation_storage is None:
        raise HTTPException(503, "Generation storage is unavailable.")
    if LOCAL_DB_ENABLED and not auth_info.get("authenticated"):
        source = await generation_storage.get_generation(str(generation_id))
        if not source:
            raise HTTPException(404, "Generation not found")
        require_generation_access(source, auth_info)
    else:
        source = await get_owned_generation_or_403(str(generation_id), auth_info)
    if source.get("status") != "completed" or not source.get("ldr_url"):
        raise HTTPException(409, "Open a completed LDraw model to recolor it.")
    content = await generation_storage.download_file_from_storage(source["ldr_url"])
    return source, content.decode("utf-8")


async def get_recolor_options(generation_id: UUID, auth_info: dict) -> list[RecolorGroup]:
    _, content = await _owned_model(generation_id, auth_info)
    return recolor_groups(content)


def _pack_editor(content: str) -> RecolorEditor:
    editor = recolor_editor(content)
    with TemporaryDirectory() as directory:
        source = Path(directory) / "recolor.ldr"
        source.write_text(editor.content, encoding="utf-8")
        packed = LDrawPacker().pack_ldraw_model(str(source))
        editor.content = Path(packed).read_text(encoding="utf-8")
    return editor


async def get_recolor_editor(generation_id: UUID, auth_info: dict) -> RecolorEditor:
    _, content = await _owned_model(generation_id, auth_info)
    try:
        return await asyncio.to_thread(_pack_editor, content)
    except ValueError as error:
        raise HTTPException(422, str(error)) from None


async def recolor_model(generation_id: UUID, request: RecolorRequest | RecolorBatch, auth_info: dict) -> RecolorResult:
    source, content = await _owned_model(generation_id, auth_info)
    try:
        updated = recolor_placements(content, request) if isinstance(request, RecolorBatch) else recolor_content(content, request)
        # The viewer keeps the original instructions and submodel hierarchy.
        # Parts-list storage requires expanded, world-space part placements.
        parts_ldraw = to_ldraw(read_source_build(updated, 100_000))
    except ValueError as error:
        raise HTTPException(422, str(error)) from None

    prompt = "Recolor pieces" if isinstance(request, RecolorBatch) else f"Recolor {request.part} in {request.group}"
    user_type = source.get("user_type", "authenticated")
    new_id = await generation_storage.create_generation(
        user_id=source["user_id"], user_type=user_type, endpoint="updateModel",
        local_recolor=LOCAL_DB_ENABLED,
        prompt=prompt, detail_level=source.get("detail_level") or 40,
        model_3d=source.get("model_used_3d"), edit_generation_id=str(generation_id),
    )
    try:
        await generation_storage.store_model_file(new_id, updated, "ldr", raise_on_error=True)
        await generation_storage.store_parts_list_csv(new_id, parts_ldraw, raise_on_error=True, supplier_parts=True)
        await generation_storage.update_status(new_id, "completed")
    except Exception:
        logger.exception("Failed to save recolored revision %s", new_id)
        await generation_storage.update_status(new_id, "failed", "The recolored version could not be saved.")
        raise HTTPException(503, "The recolored version could not be saved.") from None
    return RecolorResult(generation_id=new_id)
