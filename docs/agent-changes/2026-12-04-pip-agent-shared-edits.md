# Pip keeps build structure on shared edits

- **Date** 2026-12-04
- **Agent** Pip agent
- **Pull request** [#480](https://github.com/for-real-labs/brickbuilder-ai/pull/480)

## What changed

Editing a shared Pip revision or a saved profile copy can reuse its construction functions, loops and named sections. Pip starts a fresh edit history for the new builder. It reads the exact selected revision, following save or restore links only while they refer to the same model file. A subsequent edit has its own script.

If the script is unavailable or contains quoted private requests, Pip imports the visible pieces and retains section markers from flat LDraw exports.

## Why

Importing every piece as a separate placement discarded useful section names and made the builder input longer. In particular, recipe search could lose the names of the components being edited.

## Verification

An offline check loaded a 642-piece shared bridge through the saved-copy path. Before the first model call, Pip reproduced every placement in the selected model and retained its six sections. The check used no model calls. Automated tests cover direct shares, profile copies, restores, subsequent revisions and geometry fallback.

In one isolated edit asking for more realistic beams, both cable recipes appeared in the first builder prompt. Pip added girders under the deck and kept the existing cables and hangers. Its final draft had overlaps. It reached 12 Sol calls and spent $0.6955 including recipe search, with no published edit. Preserving the script addresses lost context, but a broad request can still describe several components.

The agent ID, routing and cache settings are unchanged. Production edit cost and delivery quality have not been measured for this change.

## Where it lives

The [Pip edit loader](../../backend/src/requests/fableToBricks.py) selects the saved construction. The [geometry importer](../../backend/src/utils/pip_source_model.py) reads named groups when a script is unavailable.
