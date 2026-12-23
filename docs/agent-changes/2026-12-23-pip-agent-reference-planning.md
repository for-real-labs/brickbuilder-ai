# Pip agent Premium plans from rendered construction examples

- **Date** 2026-12-23
- **Agent** Pip agent (`pip-agent`)
- **Pull request** [#631](https://github.com/for-real-labs/brickbuilder-ai/pull/631)

## What changed

- Premium shows Opus up to three relevant examples from two sides, with common shapes and relative placements from each model. It reads literal placements from the local archive without executing the scripts. If a model cannot be rendered, a short excerpt remains available. The existing extraction tool can open the full example directly. Construction studies drop out after the first draft.
- The finder considers related forms from different sets for birds, dragons, cats, dogs and boats. Explicit set numbers and curated aliases retain priority.
- Opus chooses whether to research, test a joint or build immediately. Short helper signatures leave space for the design. Local repairs use the smaller patch prompt.
- Premium uses low effort on Opus 5.6, a shared $1 estimated provider budget, at most 12 builder rounds and a 20-minute cutoff for starting new rounds. A running call, validation or studio render can finish later.
- Standard and Premium Pip use the installed LDraw library and its placeable colors by default. A combination can be valid in LDraw without having been manufactured or stocked.

## Why

The earlier workflow could spend several turns on research and preparation before producing any geometry. Some opening examples shared only incidental details with the request. Opening with geometry and views lets the builder make design decisions in the existing turn.

## What stayed the same

The existing agent ID and Premium option remain in place. No new paid stage or customer credit change. Explicit inventories and piece limits, sandbox restrictions, physical checks and publication rules remain in effect. Golden Gate retains its dedicated references.

## Results

One intermediate owl trial used three local MPDs and the original text prompt. Medium effort consumed $0.6085 before the second builder round, including ranking. The run stopped at $0.8761 after 347 seconds without a complete script. It used a $1.20 ceiling with conservative input reservations. This led to lower effort, a shorter prompt and a $1 ceiling. On this machine the full library exposed 23,313 part files and 315 placeable color codes. The built-in owl search produced six views of three models without provider calls.

## Not verified

No production rollout, paid benchmark of the final settings or physical build. The local comparison files are not bundled with the app.

## Where it lives

See [options](../../backend/pip_agent/app.py), [selection](../../backend/pip_agent/examples/premium_library.py), [construction views](../../backend/pip_agent/reference_views.py), [builder](../../backend/pip_agent/lean.py) and [tests](../../backend/tests/test_pip_premium_research.py).
