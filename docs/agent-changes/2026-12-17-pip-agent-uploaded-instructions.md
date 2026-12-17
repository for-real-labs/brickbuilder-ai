# Pip agent: suggested steps for uploaded Technic models

- **Date:** 2026-12-17
- **Agent:** Pip agent (`pip-agent`)
- **Pull request:** [#588](https://github.com/for-real-labs/brickbuilder-ai/pull/588)

## What changed

- Instruction uploads recognize both pins on one face of Technic cross block 48989 when they align with holes in a standard straight beam, allowing 1.3 LDraw units of radial play.
- Studio imports skip the alternate modelv2.ldr export. Instruction jobs use library parts for Studio's bundled copies.
- With “Generate anyway” selected, Pip first runs its usual review. If it cannot confirm the connections or order, it follows measured joints and uses proximity across gaps. The viewer asks users to check these steps before printing. The booklet has no warning.

## Why

An imported pin can sit slightly off a hole’s center. Other joints may lack enough connector data to verify a complete order.

## What stayed the same

The agent ID, AI-generated model checks, default strict planning and 20-credit price stay the same. Missing parts, exact duplicates and confirmed solid collisions still block instructions.

## Results

Four local plans across LDraw and Studio files preserved every placement, color and transform. Suggested orders had 111 to 150 steps. No paid AI runs.

## Not verified

Physical assembly and live caption generation were not tested.

## Where it lives

See `backend/pip_agent/upload_sequence.py`, `backend/src/utils/instruction_generator.py`, `backend/src/utils/ldraw_upload.py` and the instruction generator and viewer in `frontend/src/pages`.
