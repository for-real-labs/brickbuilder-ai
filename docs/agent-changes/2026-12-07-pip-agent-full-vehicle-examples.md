# Pip agent · Edit a complete vehicle example

**December 7, 2026** · Pip agent (`pip-agent`), default Sol model.

## What changed

Pip can find a named vehicle in the full-model example registry, load its nested assemblies and embedded parts, and edit individual source placements. The first two entries are the 1967 Ford Mustang and Volkswagen Beetle. Sol receives a render, a section inventory and installed part dimensions. It proposes a plan, sees front, rear and overhead renders of its edit, and can revise the plan using measured contacts and nearby hinge fittings. Pip applies the final plan to the original geometry.

A blank piece limit stays blank on the request. An explicit limit still constrains selection and output. The existing 5,000-piece worker ceiling applies.

## Why

The compact Mustang omitted details visible in an independently edited full-size convertible. Origin coordinates alone also made horizontal interior trim look like upright roof supports. Providing world-space extents and both sides of a proposed cut lets Sol distinguish the supports from the retained bulkhead and trunk hinges.

## What stayed the same

The existing `pip-agent` ID, explicit inventory constraints and assembly checks still apply. An edit with unresolved checks is available as a viewable, downloadable unverified draft.

## Results

The original experimental adapter reproduced the saved benchmark MPD byte for byte. The full set has 1,357 placements. In the final worktree trials, each fresh Sol plan removed the same 67 placements, repainted 340 and added zero. Comparing exported geometry at the benchmark's stored transform precision found all 1,290 placements, including the windshield, mirrors, interior, arches, grille, lights and stripes. The blue trial changed the body to LDraw blue 1.

| Request | Origins only | Installed dimensions | Dimensions and attachment evidence |
| --- | ---: | ---: | ---: |
| Red convertible Mustang | 8.30¢ | 5.75¢ | 4.24¢ |
| Red 1967 Ford Mustang convertible | 6.90¢ | 6.40¢ | 4.03¢ |
| Blue Mustang convertible with white stripes | 8.81¢ | 5.75¢ | 3.68¢ |

Three additional paid trials from a clean checkout also matched every expected placement. The short, spelled-out and blue requests cost 3.67¢, 3.99¢ and 4.40¢ respectively.

Each total uses recorded provider tokens and includes planning and visual review. Exact-name lookup and assembly checks run locally. Repeated source context received provider cache discounts on the final trials. The first two implementations lost rear trim or hinge details. The saved plan and finished reference live under test fixtures and are excluded from the backend image.

[Front, rear and interior comparisons](../assets/fable-agent/pip-full-mustang-comparison.jpg) · [Per-call usage and validation results](../assets/fable-agent/pip-full-vehicle-trials.json)

## Physical buildability

The checker flagged 87 unavailable part/color lots covering 338 placements on each red car and 89 lots covering 346 placements on the blue car. All three worktree reports listed overlap, unattached-group, material-interference and Technic findings. Physical buildability and instruction order remain unverified.

## Where it lives

- `backend/fable_agent/examples/full_vehicle.py` and `examples/vehicles/` hold the source lookup and geometry.
- `backend/fable_agent/vehicle_edit.py` runs the edit and visual review.
- `backend/tests/test_pip_full_vehicle.py` replays the reference, checks portable exports and includes opt-in paid trials through the web generation worker. With an OpenAI key set, run `PIP_LIVE_VEHICLE=1 pytest tests/test_pip_full_vehicle.py` from `backend/`.
