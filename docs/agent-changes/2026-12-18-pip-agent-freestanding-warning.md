# Pip agent warns when a finished model may tip

- **Date** 2026-12-18
- **Agent** Pip agent (`pip-agent`)
- **Pull request** [#593](https://github.com/for-real-labs/brickbuilder-ai/pull/593)

## What changed

Pip now runs the five-second MuJoCo gravity test automatically on the final assembly before delivery. This replaces the [manual experiment](2026-12-18-pip-agent-balance-and-repairs.md). A rotation of at least five degrees or a static tipping warning flags the saved model. Both model pages show “It was detected that this model may not stand on its own.”

## Why

People can plan a support or a wider base before ordering or assembling an unstable model.

## What stayed the same

Pip keeps its ID, generation budget and publication rules. Neither tipping nor a simulation failure blocks delivery. If the simulation is unavailable, the static check still applies. There is no extra model request.

## Results

Two simulated-provider runs produced a flagged overhang and an unflagged braced version. Both published. The viewer test switches between flagged and unflagged revisions.

## Not verified

The simulation approximates the model as a rigid assembly of boxes. It cannot predict whether an individual connection will fail. No paid generation was used.

## Where it lives

See [simulation](../../backend/pip_agent/gravity.py), [publication](../../backend/pip_agent/tools.py) and [warning](../../frontend/src/components/FreestandingNotice.tsx).
