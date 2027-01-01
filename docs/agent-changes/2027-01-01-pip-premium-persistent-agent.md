# Pip Premium · Persistent building agent experiment

- **Date** 2027-01-01
- **Agent** Pip Premium (`pip-premium`)
- **Pull request** [#691](https://github.com/for-real-labs/brickbuilder-ai/pull/691)

## What changed

The opt-in builder uses a private workspace, design notes and a continuing conversation for one job. It can inspect examples and catalog parts, read and change the working script, run the Lua sandbox, request camera angles, see renders, inspect connections and propose a verified model. The planner and independent visual selection remain separate. The service flag is `PIP_PERSISTENT_AGENT=1`.

## Why

The staged pipeline gives each revision a compact snapshot. This experiment tests whether keeping earlier edits, tool results and design decisions helps the builder adapt an articulated assembly.

## What stayed the same

The staged builder is the default. Both routes use the existing model, $2 per-job cap, reviewed construction library, stock checks, mandatory physical validation, assembly replay and export audit. No species-specific conversion or generated examples were added.

## Results

One live dog and one live cat were generated per configuration. The baseline was b578ae2d6 with automatic web image search disabled. Each selected the same reviewed dragon. Each exported model passed digital replay, inventory checks and ordered placement and step-direction checks through the BrickBuilder reader. The first, middle and last guide steps were opened. Costs below use the unrounded ledger for each pair.

| Configuration | Dog pieces | Cat pieces | Pair cost | Observation |
|---|---:|---:|---:|---|
| Baseline | 446 | 452 | $2.62 | Both recognizable. Long donor proportions remain. |
| Rendered review without general silhouette matching | 479 | 448 | $2.40 | Distinctive cat whiskers. Long tail and green details on dog. |
| Persistent builder with previous silhouette policy | 395 | 496 | $2.50 | Shorter neck and clean dog face. Cat retained the original dragon head. |
| Both changes | 429 | 474 | $2.03 | Expressive cat. Dog submitted a partial head assembly. |

All eight jobs cost $9.55 in total. Neither text prompt had a scored photo trace, so the comparison measures the change in guidance and visual evidence rather than the old uploaded-photo score.

The initial eight-version limit blocked pending edits in two jobs. Replaying the unmodified final dog workspace offline produced a separate 430-piece model with head and paws, verified through the same reader and guide checks. The unsubmitted cat revision had disconnected parts. Neither replaced a live result. The current implementation waits for feedback before accepting another edit, uses the existing turn and spend limits, and checks a pending script before selection. A duplicate socket now reports both piece IDs so the fit error can be serialized.

## Not verified

The follow-up safeguards have offline coverage only. This small sample cannot establish typical cost, reliability or visual quality. Physical strength and real assembly remain unverified.

## Where it lives

See `studio.py`, `study_edits.py`, `pipeline.py` and `articulated.py` in `backend/pip_premium_chatgpt/engine`. The service adapter and worker propagate the opt-in flag. Tests live in `backend/tests/test_workshop_studio.py`.
