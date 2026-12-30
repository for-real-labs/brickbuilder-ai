"""Sequence an uploaded model using Pip's assembly checks, then describe its steps."""
import json

import httpx
import numpy as np
from pip_agent.app import Workbench
from pip_agent.authored_guide import has_routes
from pip_agent.kit import to_ldraw
from pip_agent.upload_sequence import suggested_order

from .generation_budget import GenerationBudget, input_token_bound
from .llm_tool_conversation import OPENAI_URL, post_json
from .pip_source_model import read_source_build

MAX_PARTS = 5_000
CAPTION_PREFIX = "0 !BRICKBUILDER DIRECTION "
MODEL = "gpt-6.1-sol"


def plan_instructions(model, title, *, allow_approximate=False):
    supplied = has_routes(model)
    build = read_source_build(model, MAX_PARTS, instruction_upload=True)
    for part in build.placements:
        matrix = np.reshape(part.matrix, (3, 3))
        if max(map(abs, part.position)) > 1e6 or not np.allclose(matrix.T @ matrix, np.eye(3), atol=0.01):
            raise ValueError("Use standard, unscaled LEGO parts in your model.")
        if np.linalg.det(matrix) <= 0 or np.max(np.abs(matrix.T @ matrix - np.eye(3))) > 1e-5:
            raise ValueError("invalid_transform: Use a rotation without reflection or shear.")
    settings = {"assembly_rules": True, "open_palette": True, "software_rendering": True,
                "max_parts": MAX_PARTS, "pip_recovery": supplied}
    bench = Workbench.open(settings)
    report = bench.checker.check(build, instruction_upload=True)
    # A coarse box can span an empty bracket corner. Require a complete surface
    # review and a verified order before replacing the original diagnosis.
    if (not supplied and report.errors and report.overlap_pairs
            and all(e.kind in {"overlap", "sequence"} for e in report.errors)):
        detailed = Workbench.open({**settings, "pip_recovery": True})
        checked = detailed.checker.check(build, instruction_upload=True)
        if checked.ok and checked.plan:
            bench, report = detailed, checked
    plan = report.plan
    approximate = not report.ok or not plan
    recoverable = all(e.kind in {"overlap", "floating", "separate", "technic", "sequence", "fit"}
                      for e in report.errors)
    if approximate and allow_approximate and recoverable:
        plan = suggested_order(build.placements, report.upload_pairs)
    elif approximate:
        reason = report.errors[0].message if report.errors else "No connected building order was found."
        if not allow_approximate and recoverable:
            reason = "Try uploading again with “Generate anyway” selected. " + reason
        raise ValueError(f"Pip could not verify these instructions. {reason}")
    if plan.source:
        return plan.source, None  # the checked MPD already carries the instructions for each scope
    groups = [[] for _ in range(plan.step_count)]
    for position, (index, step) in enumerate(zip(plan.order, plan.steps)):
        part = build.placements[index]
        shade = bench.library.colors().get(part.color)
        groups[step - 1].append({
            "part": bench.library.description(part.part), "color": shade.name if shade else str(part.color),
            "position": [round(v, 2) for v in part.position], "build_together": position in plan.together,
        })
    content = to_ldraw(build, title, plan)
    if approximate:
        content = content.replace("0 !LDRAW_ORG Unofficial_Model", "0 !LDRAW_ORG Unofficial_Model\r\n0 !BRICKBUILDER SUGGESTED_ORDER", 1)
    return content, groups


async def describe_steps(steps, key, on_batch):
    budget = GenerationBudget(MODEL)
    directions = []
    async with httpx.AsyncClient(timeout=90) as client:
        for start in range(0, len(steps), 24):
            await on_batch(start + 1)
            batch = steps[start:start + 24]
            payload = {
                "model": MODEL, "reasoning": {"effort": "low"}, "store": False,
                "instructions": "Write one short building direction in English for each supplied LEGO step, in order. "
                                "Use its colors, part names and relative positions. Y increases downward. For a "
                                "build_together group, assemble it before attaching it. Avoid invented connections "
                                "or viewpoints. Each direction must be a single plain-text sentence under 200 characters.",
                "input": json.dumps({"first_step": start + 1, "steps": batch}),
                "text": {"format": {"type": "json_schema", "name": "directions", "strict": True, "schema": {
                    "type": "object", "properties": {"directions": {"type": "array", "items": {"type": "string"}}},
                    "required": ["directions"], "additionalProperties": False}}},
            }
            payload["max_output_tokens"] = budget.output_limit(input_token_bound(payload), 3600)
            response = await post_json(client, OPENAI_URL, {"Authorization": f"Bearer {key}"}, payload, "OpenAI")
            budget.record_usage(response.get("usage"), "openai")
            content = "".join(item["text"] for message in response.get("output", []) for item in message.get("content", [])
                              if item.get("type") == "output_text")
            captions = json.loads(content)["directions"]
            if not isinstance(captions, list) or len(captions) != len(batch) or not all(
                    isinstance(line, str) and 0 < len(line.strip()) <= 240 and line.isprintable() for line in captions):
                raise ValueError("The AI could not finish writing the step directions.")
            directions.extend(captions)
    return directions


def add_directions(ldraw, captions):
    lines = []
    step = 0
    for line in ldraw.splitlines():
        if line == "0 STEP":
            if step >= len(captions):
                raise ValueError("The directions do not match the building steps.")
            lines.append(CAPTION_PREFIX + captions[step])
            step += 1
        lines.append(line)
    if step != len(captions):
        raise ValueError("The directions do not match the building steps.")
    return "\r\n".join(lines) + "\r\n"
