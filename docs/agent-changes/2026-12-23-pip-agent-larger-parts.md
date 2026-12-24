# Pip Premium · Larger parts experiment

- **Date** 2026-12-23
- **Agent** Pip Premium (`pip-agent`, `claude-opus-5-6-premium`)
- **Branch** `codex/pip-premium-larger-parts`, isolated from the physical review work at `a31e3d441`

## What changed

The trial removes the suggestion to use 1,000–2,000 pieces for a detailed display. It asks the designer to choose scale from the subject and focal details, then use the largest part that fits each uninterrupted region while preserving connections and the insertion path. It suggests long plates, full-height bricks, curved panels and braced hollow cores. Small parts remain available for shaping, color, texture and motion.

## Why

A suggested piece range can reward extra seams. We wanted to see whether the designer could cover a comparable shape with fewer pieces and retain visual detail.

## What stayed the same

This experiment keeps the agent ID and the existing Standard feedback in its separate checkout. No additional pass, automatic merging of parts, minimum piece size or piece cap was introduced. The model, tools, reference search, LDraw library, cost targets, UI and 100-credit price are unchanged. The main branch and the physical review pull request are unaffected.

## Results

The three local text-only runs used the original prompts. The previous lighthouse and toucan predate Standard feedback. The elephant baseline is the later 918-piece build with feedback. Each percentage compares a new model with its own baseline.

| Model | Previous → new | Visible area | Area per piece | Broad parts | AI estimate | Time | Paid responses | Standard |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Lighthouse | 1,950 → 485 | −48.5% | +106.9% | 18.4% → 26.0% | $1.21 | 7m 45s | 13 | Pass, 143 steps |
| Toucan | 2,042 → 337 | −48.6% | +211.2% | 8.6% → 30.0% | $1.16 | 9m 03s | 10 | Pass, 209 steps |
| Elephant draft | 918 → 373 | −24.2% | +86.6% | 30.8% → 51.5% | $1.37–$1.50 | 7m 47s | 12 confirmed | Two clearance flags and no complete order |

All three designs used a higher proportion of broad parts and all three shrank. The lighthouse has a clean stepped tower and a simpler shoreline. The toucan has a strong beak profile and angular wings and foliage. Both independently passed Standard. Their exported build sequences replayed successfully. The elephant retains a curved back and prominent gears. Two possible conflicts involve the trunk axle and the order search left 30 parts unplaced.

The elephant lost its connection during the final request. Its last saved primary MPD was recovered unchanged for analysis. No reply or usage arrived for that request. The upper estimate includes all remaining allowance. Elephant time ends at the disconnect. The other two times include the normal render. Combined estimated AI usage was $3.73–$3.86, above the $0.80 goal for each model.

We measured visible area from the LDraw triangles in 12 views spaced 30 degrees apart at 20 degrees elevation. At 16 pixels per stud each covered pixel counts once. Area per piece is the average silhouette area divided by the piece count. A broad part covers at least eight square studs in its largest unrotated front, top or side view. Local measurements and Standard checks incur no model calls.

## Not verified

One independent generation per prompt cannot isolate the effect of the prompt. A larger silhouette can also come from a thinner shell or a wider stance. We did not test physical stability, parts supply or a deployed service.

## Where it lives

- [Premium design instructions](../../backend/pip_premium/agent.py)
- [Prompt and constraint tests](../../backend/tests/test_pip_premium.py)
