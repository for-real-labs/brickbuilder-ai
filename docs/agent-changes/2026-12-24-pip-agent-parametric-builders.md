# Pip Premium writes and reuses validated Python assemblies

- **Date** 2026-12-24
- **Agent** Pip Premium (`pip-agent`, `claude-opus-5-6-premium`)
- **Pull request** [#639](https://github.com/for-real-labs/brickbuilder-ai/pull/639)

## What changed

- Opus studies full measured sections, chooses source geometry and writes an adjustable builder. This supersedes the small fragment experiment earlier in this PR. Each builder must pass two sizes crossed with two colors. The same insertion order must clear both sample grids. A test plate verifies an exposed attachment point.
- A private library can reuse a builder, edit it into a new variant, or integrate it into another design. Only visually accepted builds retaining the function’s geometry qualify. Cached functions run in fresh isolated guests.
- All Premium calls can request the [Opus 5.6 limit of 128,000 output tokens](https://platform.claude.com/docs/en/models/opus-5-6/overview) subject to remaining context and spend. Builder sections can span responses. At $20 per million output tokens, a full response costs $2.56 before input. The default job allowance rises to $4 for both methods. Local trials accept a larger explicit finite dollar budget.

## Why

The earlier joint suggestions survived intact in one of 17 cases. A saved construction function lets Pip vary dimensions, change colors and edit details without designing the same object again.

## What stayed the same

Premium still uses Opus 5.6, independent visual approval, supplier checks, the two removable sword presets and the existing credit price. Standard and edits are unchanged. The web library requires a configured private volume and isolates authenticated owners.

## Results

Five local requests produced a flatbed truck, oak, butterfly, station and lighthouse. All 20 test variants passed a separate 0.4 mm collision scan and insertion replay. The five originals cost $5.14 in estimated model calls including early output truncations. Four direct size and color reuses averaged $0.041. A separate 966-piece viaduct retained a 13-piece joint from set 10214.

For the same five prompts, the previous fragment workflow cost $7.69. A blinded Opus comparison preferred its renders on all five in both presentation orders. Three of those older builds raised finer fit or insertion warnings. An extra builder detail pass improved four designs over their first version. The fifth failed the retention threshold. The earlier workflow still won the four follow-up comparisons.

On a longer empty-bed pickup, fresh generation cost $0.61. Editing a placed model cost $1.02 and improved the wheels and windows. Editing the Python directly cost $0.091 and preserved the original version. Separate new requests selected the loaded and empty versions for under $0.05 each.

## Not verified

These are development trials across several iterations, including a staged authoring run, with an automated reviewer. They do not establish human preference, parity with another service, physical strength or production reliability. A 0.4 mm scan can miss interference or flag a valid connection. The benchmark used local storage and no production traffic.

## Where it lives

[Studio and configuration](../../backend/pip_premium/README.md) · [Authoring](../../backend/pip_premium/engineering.py) · [Physical tests](../../backend/pip_premium/builders.py) · [Library](../../backend/pip_premium/builder_store.py) · [Review](../../backend/pip_premium/refinement.py)
