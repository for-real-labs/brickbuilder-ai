# Pip Premium ChatGPT · Automatic mounts across the Brickwith catalog

- **Date** 2026-12-28
- **Agent** Pip Premium ChatGPT (`pip-premium-chatgpt`)
- **Pull request** [661](https://github.com/for-real-labs/brickbuilder-ai/pull/661)

## What changed

- Pip can request standalone shafts, a half bush and an axle pin. It can also request a wheel assembly, an inverted detail, a hinge, a turntable or paired lattice panes by part number.
- When a part needs a mate, suggestions describe the required support. A second pass added twelve related requests, including the receiving halves of joints, a claw and a dish.
- Twenty-six supplier designs retain their search IDs and gain provisional local models. Visor 11269 has a local mesh. Advice and validation reports flag provisional geometry.
- The shared catalog and preview assets include the additional models. The new placement behavior is confined to Premium.

## Why

The previous automatic placement command expected an underside socket even for parts that require an axle, an upper stud or a companion part. A second gap was missing geometry for searchable products.

## What stayed the same

The agent ID, pricing, shortlist limit and failed-fit reporting are unchanged. Structural support, clearance, palette and assembly replay checks still apply. Unmapped future products remain searchable and cannot be inserted without geometry and a mounting rule.

## Results

One local audit of the December 28 snapshot resolved 41,657 part and finish requests without replacing the selected design or color. All 1,713 designs replayed at least one supported configuration. The original 44 and twelve additional cases each passed a scripted preference request, export and saved replay. The extra test builds use raised bearings, open undersides and support columns to provide the necessary clearance.

## Not verified

The audit did not test every placement, every finish in full assemblies, physical strength, or live AI selection. The provisional models have no confirmed exact fit. Printed sets use a sample tile. No generation cost or model latency was measured.

## Where it lives

- [Mount selection](../../backend/pip_premium_chatgpt/engine/stock_assemblies.py)
- [Placement and replay tests](../../backend/tests/test_workshop_remaining_parts.py)
- [Geometry sources and limitations](../../backend/supplier_parts/README.md)
