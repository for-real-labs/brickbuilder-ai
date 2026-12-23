# Pip agent Premium light aircraft construction and studio materials

- **Date** 2026-12-22
- **Agent** Pip agent (`pip-agent`)
- **Pull request** [#629](https://github.com/for-real-labs/brickbuilder-ai/pull/629)

## What changed

- Premium recognizes bush planes and aircraft with floats during initial retrieval and [mid-build research](2026-12-22-pip-agent-premium-research.md). A direct search for a Technic axle bush still works.
- Pip can test and combine a round motor with a two-blade propeller, braced twin floats and a high wing with adjustable span, colors, braces and optional tiled markings. Each component includes mounting dimensions and an original test render. Pip designs the body, cockpit and tail.
- Eligible display aircraft get scale and mounting guidance. The automatic suggestion skips explicit piece budgets, restricted inventories and small models.
- Premium studio previews use the LDraw palette to render transparent parts and silver finishes across subjects.

## Why

In three local floatplane builds, the wing spanned only 32–44 studs. Initial results included a helicopter and a small axle assembly because “bush” also matched a mechanical part. The builder found aircraft during later searches but still struggled with the nose, wing and float supports. Opaque studio glazing also hid cabin detail.

## What stayed the same

Premium keeps the Pip agent ID, Opus 5.6, settings, pricing and checks. The new components use existing kit calls and expand into saved scripts for edits. Standard generation and editing keep their existing models and tools.

## Results

Six local generations used the same display aircraft brief. Costs are estimated model usage. Times exclude studio rendering. Three earlier builds provide the baseline. Each new trial used a successive version of the changes.

| Build | Pieces | Span in studs | Turns | Cost | Time |
|---|---:|---:|---:|---:|---:|
| Earlier 1 | 299 | 40 | 10 | $2.09 | 9m 39s |
| Earlier 2 | 334 | 44 | 9 | $2.39 | 10m 13s |
| Earlier 3 | 205 | 32 | 12 | $2.53 | 10m 39s |
| Component prototype | 508 | 56 | 6 | $1.24 | 4m 45s |
| Revised search and wing | 495 | 64 | 6 | $1.03 | 4m 18s |
| Updated cabin guidance and optional markings | 501 | 64 | 10 | $1.86 | 7m 10s |

The first prototype passed script replay. Importing its LDraw file exposed a steering wheel clearance problem. A separate manual cabin repair passed both checks. The two subsequent models passed replay and reimport with identical placements, no warnings and a valid assembly order without manual changes. Both had curved wing edges, a round engine and diagonal supports. The last build also reshaped the float bows. It left the optional wing markings off.

Fixture tests cover 48-, 56-, 64- and 72-stud spans, a shifted origin, different paint, optional braces and markings, and an isolated motor mount.

## Not verified

No physical assembly or signed-in production build. The three iterations changed multiple variables together. They cannot establish typical savings or separate the effect of search from component design.

## Where it lives

- [Premium guidance](../../backend/pip_agent/premium.py) and [reference search](../../backend/pip_agent/examples/premium_library.py)
- [Aircraft components](../../backend/pip_agent/recipes/light_aircraft.py) and [construction memory](../../backend/pip_agent/recipes/memory/README.md)
- [Studio materials](../../backend/pip_agent/_studio_scene.py) and [construction tests](../../backend/tests/test_pip_premium_research.py)
