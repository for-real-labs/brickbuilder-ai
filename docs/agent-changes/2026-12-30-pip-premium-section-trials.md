# Pip Premium · Experimental section trials

- **Date** 2026-12-30
- **Pull request** [#667](https://github.com/for-real-labs/brickbuilder-ai/pull/667)
- **Agent** Pip Premium (`pip-premium`)

## What changed

- An opt-in local experiment asks Sonnet to invent three small sections, then refine each from renders or fit errors in a second call. Opus sees the passing constructions from both rounds.
- A catalog part can now support another part through a specific stud, including a side-facing or tilted stud. The full assembly planner checks the result. Loose-detail cleanup cannot discard these connections.
- The police car comparison uncovered a separate bug. A search result for a complete example could be treated as a body region and stop generation. Region ranking now considers only known regions.

## Why

The standard mounting study asks whether one part fits a test plate. Optional details are installed after the core passes. This experiment asks whether the chosen pieces can carry a section themselves.

## What stayed the same

Premium keeps its ID, default invention pass and site behavior. The experiment is a local option recorded in the job request. Optional details, the supplier palette, assembly checks and the per-job spending limit are unchanged.

## Results

The paired runs use the same photo analysis within each pair. Each model received a $2 ceiling including its share of photo analysis. Individual parts, complete builds and isolated tests have different acceptance checks.

| Subject | Initial tests passed | Refined tests passed |
|---|---:|---:|
| Northern cardinal | 1/3 | 2/3 |
| Periodical cicada | 3/3 | 0/3 |
| Police car | 2/3 | 3/3 |

The revised bird face and feet passed after the first proposals requested an unavailable part or color. The revised cicada proposals failed on a disconnection, an unavailable color and an unknown part. The original wing technique remained available.

| Photo | Version | Model cost | Time | Calls¹ | Pieces | Ordinary rectangles | Result |
|---|---|---:|---:|---:|---:|---:|---|
| Cardinal | Before | $1.60 | 9m 32s | 15 | 595 | 65% | Verified |
| Cardinal | After | $1.70 | 9m 59s | 18 | 438 | 62% | Verified |
| Cicada | Before | $1.78 | 11m 22s | 13 | 594 | 51% | Verified |
| Cicada | After | $1.76 | 12m 13s | 13 | 515 | 86% | Verified |
| Police car | Before | $1.81 | 12m 00s | 16 | 1,417 | 75% | Rejected draft |
| Police car | After | $1.71 | 12m 08s | 17 | 1,460 | 76% | Rejected draft |

¹ Provider ledger entries include search and embeddings. Each time combines saved inspection and generation, including local checks. The same inspection cost and time count in each version. Parallel runs share machine resources. Setup runs and interrupted drafts are excluded. The first miniature pilot exhausted its output allowance on reasoning. The comparison uses two Sonnet calls with a larger allowance under the same job cap.

All 11 successful studies passed independent assembly replay. None of the three experimental models shown called growPart. Comparing connected part IDs, relative offsets and rotations found no matching specialty joint from the miniature chains. The only match was stacked ordinary 1×1 plates on both cars. An assembly can use a related idea without an exact joint match.

The experimental cardinal had a slimmer body and simpler perch. The cicada lost the continuous wing outline. Both police cars missed the reference tolerances. Their second drafts had the fewest mechanical issues among full revisions. The experimental car passed isolated assembly replay, while the baseline had two weak links. The later experimental revision introduced collisions. Neither car was accepted by Premium.

## Not verified

One pair per subject cannot establish repeatability. No physical bricks, clutch forces or live website sessions were tested.

## Where it lives

- [Workshop option and Lua example](../../backend/pip_premium_chatgpt/README.md#experimental-section-trials)
- [Trial orchestration](../../backend/pip_premium_chatgpt/engine/section_trials.py)
- [Stud transforms](../../backend/pip_premium_chatgpt/engine/structural.py)
