"""Manual recoloring of saved LDraw revisions, with catalog color validation."""

import logging
import re
from collections import defaultdict
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, Field

from fable_agent.kit import to_ldraw

from ..utils.authorization import get_owned_generation_or_403
from ..utils.generation_storage import generation_storage
from ..utils.parts_catalog import normalize_part_id
from ..utils.pip_source_model import read_source_build
from ..utils.supplier_catalog import get_supplier_catalog

logger = logging.getLogger(__name__)
PLACEMENT = re.compile(r"^\s*1\s+(\d+)\s+((?:\S+\s+){12})(.+\.dat)\s*$", re.IGNORECASE)
SECTION = re.compile(r"^\s*0\s+FILE\s+(.+)$", re.IGNORECASE)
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
    available = defaultdict(dict)
    for (part, color), item in get_supplier_catalog().parts.items():
        if part in part_ids and item.max_quantity != 0:
            available[part][color] = item.name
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


async def _owned_model(generation_id: UUID, auth_info: dict) -> tuple[dict, str]:
    if generation_storage is None:
        raise HTTPException(503, "Generation storage is unavailable.")
    source = await get_owned_generation_or_403(str(generation_id), auth_info)
    if source.get("status") != "completed" or not source.get("ldr_url"):
        raise HTTPException(409, "Open a completed LDraw model to recolor it.")
    content = await generation_storage.download_file_from_storage(source["ldr_url"])
    return source, content.decode("utf-8")


async def get_recolor_options(generation_id: UUID, auth_info: dict) -> list[RecolorGroup]:
    _, content = await _owned_model(generation_id, auth_info)
    return recolor_groups(content)


async def recolor_model(generation_id: UUID, request: RecolorRequest, auth_info: dict) -> RecolorResult:
    source, content = await _owned_model(generation_id, auth_info)
    try:
        updated = recolor_content(content, request)
        # The viewer keeps the original instructions and submodel hierarchy.
        # Parts-list storage requires expanded, world-space part placements.
        parts_ldraw = to_ldraw(read_source_build(updated, 100_000))
    except ValueError as error:
        raise HTTPException(422, str(error)) from None

    new_id = await generation_storage.create_generation(
        user_id=source["user_id"], user_type="authenticated", endpoint="updateModel",
        prompt=f"Recolor {request.part} in {request.group}", detail_level=source.get("detail_level") or 40,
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
