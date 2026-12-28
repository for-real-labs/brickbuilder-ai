# Pip can reuse rounded ship hulls

- **Date** 2026-12-27
- **Agent** Pip (`pip-agent`)
- **Pull request** [#650](https://github.com/for-real-labs/brickbuilder-ai/pull/650)

## What changed

- With examples enabled, Pip can start a named USS Arizona or BB-39 build from a checked 1,705-piece ship when it fits the request.
- A separate 99-piece hull shows how to adapt the construction to other ships. Mirror inverted slopes across the keel, shorten the outer curves toward the bow, bridge seams with long plates at the waterline and repeat the same corner radius through the stern. Lay deck tiles lengthwise and use Technic holes for recessed ports.

## Why

Square stacks make the ends look blunt. On the full ship, stagger where the inverted slopes end. Bridge the joints with long plates and carry the taper through the red hull to avoid repeated dips along the keel. The smaller example isolates the hull geometry so Pip can use it without inheriting the battleship's weapons or superstructure.

## What stayed the same

Pip retains its ID, model, pricing, checks, retrieval rules and piece limits. The new original script uses the repository license. Imported examples still require their existing reuse checks.

## Results

Two local builds with scripted finish replies published the Arizona with identical part IDs, colors, positions and rotations and replayed instructions. One prompt requested the ship by name and the other allowed fewer than 1,800 pieces. The smaller example passed boat assembly and catalog checks. No paid model calls were made and generation time was not benchmarked.

## Not verified

Live model choices, signed-in generation and a physical build remain untested.

## Where it lives

See [the vehicle registry](../../backend/pip_agent/vehicle_models.py) and [the reusable hull](../../backend/pip_agent/examples/library/ships/rounded-hull.py).
