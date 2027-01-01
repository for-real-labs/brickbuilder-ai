# Pip Premium · Decisions alongside version pictures

- **Date** 2027-01-01
- **Agent** Pip Premium (`pip-premium`)
- **Pull request** [#694](https://github.com/for-real-labs/brickbuilder-ai/pull/694)

## What changed

Owner build notes link each candidate to its images, tool calls, explicit design decisions and review when available. A candidate with no captured evidence can use its rendered angle view. The chronological history distinguishes fitting a section from validating the resulting version.

## Why

A valid experiment can lose the final comparison. The previous archive retained pictures but left the builder's explanation in temporary files.

## What stayed the same

The agent ID, spend cap, construction tools, physical checks and image authorization stay the same. The owner must request build notes. Raw tool results and programs stay private.

## Results

Re-exported one five-turn, $0.60 test job locally. All 27 calls and four versions were present. The 487-piece trial linked to its turntable fit, pictures, the builder's decision about the visible plate and the independent visual critique. The 431-piece selected build kept its ball joint.

## Not verified

No new paid run or signed-in production generation for this reporting change. Old jobs cannot recover discarded temporary files.

## Where it lives

See `backend/pip_premium_chatgpt/engine/notes.py`, `studio.py`, `backend/src/mcp_server.py` and the visual review and MCP tests.
