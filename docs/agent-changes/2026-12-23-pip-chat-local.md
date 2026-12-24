# Pip Chat · Independent LDraw design experiment

- **Date** 2026-12-23
- **Agent** Pip Chat (`pip-chat`, local CLI)
- **Pull request** [#632](https://github.com/for-real-labs/brickbuilder-ai/pull/632)

## What changed

- Opus 5.6 chooses when to inspect complete MPDs, use standard-library Python, build subassemblies, see renders, check geometry and export a model.
- The CLI accepts selected sets or searches a folder of local sets. It uses the entire installed LDraw parts directory without shopping or color-availability filters.
- The conversation uses low reasoning effort, prefix caching and a maximum estimated API spend of $1.50. Before a call with too little space for useful output, the agent can replace the long transcript with the current design, views and inspection. A smaller snapshot can omit source text for a final decision.

## Why

The aim was to test whether giving one designer direct access to references and files can improve a detailed display build within a small budget. The tools approximate public BricksChat observations. The underlying service implementation is unknown.

## What stayed the same

This is a separate local experiment. Existing Pip, Premium, web options, cloud workers, pricing and user accounts are untouched.

## Results

One owl trial with three supplied references produced a 1,469-piece first draft in 5m 55s and a 1,604-piece local export. Eight Opus responses cost an estimated $1.457448 in total. Active generation took 8m 28s and elapsed time was 10m 06s. A revision script failed, the first context ran out of budget headroom and a later response was truncated. The operator resumed twice from saved files with only the unspent budget. These interruptions motivated the automatic context changes above.

The final script reproduced the exported MPD byte for byte without hand edits. The amber gear rims and layered breast came through well. The head stayed boxy and the shoulders and straight branch were less convincing than the comparison model. The checker found no unknown IDs, exact duplicates, isolated bounds or overlaps among 727 simple rectangular pieces.

## Not verified

No second paid run of the fully automated recovery path. The budget transitions have offline tests. The owl trial used preselected sets. It does not measure automatic retrieval quality. The checker cannot prove legal connections, collision freedom for other shapes, part availability, wing strength or stability. The macOS sandbox has not been validated as a multi-user service.

## Where it lives

- [Usage and limitations](../../backend/pip_premium/README.md)
- [Conversation and budget](../../backend/pip_premium/agent.py)
- [Workspace tools](../../backend/pip_premium/tools.py)
- [Offline tests](../../backend/tests/test_pip_premium.py)
