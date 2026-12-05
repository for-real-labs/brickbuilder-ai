# Pip agent finishes with deterministic build checks

- **Date** 2026-12-03
- **Agent** Pip agent (`fable-lean-v2-gpt-6.2-sol` and its variants)
- **Pull request** [#473](https://github.com/for-real-labs/brickbuilder-ai/pull/473)

## What changed

- Pip uses the existing connection, collision, assembly-order, and piece-limit checks to determine whether a model can be delivered.
- An edit also needs a measurable change in part, color, position, or orientation relative to the starting model.
- Pip can use renders while building. Preview generation can fail without blocking a model that passes the build checks.
- Pip uses the existing agent IDs. Customers can refine the delivered design with another prompt.

## Why

An image-based review could block an otherwise buildable model based on the reviewer's interpretation of the customer's preferences.

## Results

Local tests exercise clean changed edits, unchanged edits, physical failures, failed previews, and routed builds. This change removes the paid delivery-review call. No paid replays were run for this change.

## Where it lives

- [Pip's build loop](../../backend/fable_agent/lean.py)
- [Shared build checks and publishing](../../backend/fable_agent/tools.py)
