# Pip Premium ChatGPT · Measured seated fisherman

- **Date** 2026-12-29
- **Agent** Pip Premium ChatGPT (`pip-premium-chatgpt`)
- **Pull request** [661](https://github.com/for-real-labs/brickbuilder-ai/pull/661)

## What changed

The reviewed Revision 22 of Nick Lever’s *Together by the Water’s Edge* replaces the [visual study](2026-12-28-pip-premium-chatgpt-visual-examples.md). Premium can retrieve a whole seated figure, neck support, pond plants and stool alongside the twelve existing subjects. Each section has measured placements, search terms and a construction lesson.

## Why

The visual registration omitted dimensions, stud locations and placement excerpts. Its placement numbers and part hints described an earlier reconstruction. The new seated figure includes the late neck bracket at placement 510. Overlapping sections intentionally share connecting parts.

## What stayed the same

The agent ID, prompts, selection, Lua commands, validation and pricing are unchanged. Pip chooses which examples to consult and constructs its own model. Only the full 516-piece scene passed independent replay as a complete build. Section excerpts can depend on parts outside the excerpt.

## Results

The full scene passed digital assembly replay with 515 verified connections. All 430 focused tests passed, including retrieval checks for a seated person, the body sections, scenery, tools, and unrelated subjects.

One local Premium run of “old man sitting on chair” used the regular worker with no supplied photo. The worker recorded 11 language model calls, four embedding calls, $1.74 estimated cost and 10 minutes 18 seconds before studio rendering. The designer saw the full study and the seated figure, leg, hip, forearm and head excerpts. The first draft had 15 disconnected groups. The second passed replay with 1,061 pieces and no weak links. The final revision reached its output limit, so the worker retained the second draft.

The result has a clear seated pose and a raised hand under the chin, with thicker limbs than the fisherman. The program cites four lessons, but no ball joints were used. During the run we narrowed search tags on the neck, figure, dog and rod after unrelated searches surfaced the wrong sections. The final tags passed the offline retrieval suite.

## Not verified

Digital replay cannot establish physical strength or motion. A single local run cannot establish average quality or production behavior.

## Where it lives

- [Registration and section definitions](../../backend/pip_premium_chatgpt/reference/portfolio/reviewed-waters-edge.json)
- [Revision 22](../../backend/tests/fixtures/waters-edge-r22.ldr)
- [Retrieval and placement tests](../../backend/tests/test_workshop_portfolio.py)
