# Pip verifies requested edits before completing them

- **Date** 2026-12-03
- **Agent** Pip agent (`pip-agent`)

Pip compares the selected revision with the repaired candidate. It compares each part, color, position and rotation, including repeated placements. A duplicate fails on both explicit finish and the final round. Failed generations use the existing credit refund path.

A separate model call checks the requested feature using the measured difference and matched before-and-after views. Pip can use the reviewer's feedback during the remaining rounds of the same edit. Accepted revisions store the observed change and finish reason. The next edit receives that evidence alongside earlier requests.

The change addresses edits that previously completed with a copy of the starting model or a superficial change to the requested feature. Automated tests exercise duplicate geometry, reordered exports, repeated parts, recolors, structural edits, reviewer feedback, round limits and the backend failure path.

See the [edit comparison](../../backend/fable_agent/edit_review.py) and [Pip's edit loop](../../backend/fable_agent/lean.py).
