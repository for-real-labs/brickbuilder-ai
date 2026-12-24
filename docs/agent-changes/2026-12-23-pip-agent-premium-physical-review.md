# Pip Premium uses Standard physical checks while designing

- **Date** 2026-12-23
- **Agent** Pip Premium (`pip-agent`, `claude-opus-5-6-premium`)
- **Pull request** [#634](https://github.com/for-real-labs/brickbuilder-ai/pull/634)

## What changed

- The existing inspection and publication tools now run Standard’s collision, clearance, connection and assembly checks on expanded LDraw geometry. They use the full library without supplier filters.
- The designer is asked to inspect a draft before finishing, resolve solid collisions and duplicates first, then support large disconnected groups. Examples include part IDs, section names and world coordinates. A clearance flag alone does not establish a solid collision.
- The prompt asks the designer to place modules from known connectors and leave insertion room. A full preview of a changed draft can share feedback in the regular tool result before the next revision. An unsupported group includes its nearest pair of placement origins across the gap to a grounded group.
- The cost goal is $0.80. The default $1.50 upper target allows one small finishing response on an existing draft when the normal reserve would otherwise halt the job. Explicit budgets remain strict. Token counting can retry a dropped connection once. A truncated edit is discarded and can leave one short decision on the last checked draft.
- The studio reuses a report only for identical model text in the same job. Publication checks the final contents even when the designer skipped inspection. A direct publish can end the conversation before the designer sees those findings.
- Physical findings are advisory. The CLI includes the review in its JSON report. The web worker logs summary counts without the design or prompt.

## Why

The previous rectangular test missed five solid intersections in a 1,604-piece model. Nearby bounding boxes could also hide large assemblies with no measured connection. Strictly requiring an assembly order would reject designs that use intentional separate structures or unsupported joint types.

## What stayed the same

Premium retains its ID because existing builds remain compatible. It still uses a single conversation, 19 tools and 100 credits per new build. Explicit inventory and piece constraints, safe geometry export, refunds and the UI are unchanged. Standard’s approval criteria are unchanged. Normal checks use local compute and require no extra model turn.

## Results

Replaying the 12 saved Premium builds reproduced the independent Standard results for solid collision counts, unsupported pieces and unresolved clearances. Ten had reported solid collisions and none passed the complete review. The median local check took about 7.6 seconds across those 12 builds. The same tests matched the independent reports for 12 additional comparison models, including a model with a complete assembly order and ten unresolved clearances. The replay used no generation credits or model calls.

Two new text-only trials used connector guidance, feedback on previews and a strict $1.50 allowance each. Both exceeded the $0.80 goal. Independent checks of both exports confirmed the findings.

- Owl, one run. Estimated $1.40 across 8 turns in 12m 09s, including two manual resumptions of the same files after a token-count connection failure and a truncated edit. The 1,364-piece owl has a squared face and widely spaced wing feathers. Revisions reduced solid collisions from 26 to 6 but increased pieces without a ground path from 142 to 492. Both wings need attention. Standard stopped before planning.
- Elephant, one run. Estimated $1.37 across 13 turns in 9m 31s. The segmented trunk and side gears are prominent. The first full draft had 56 unsupported pieces and eight unresolved clearances. All 918 final pieces formed one group with zero detected solid collisions and no unresolved clearances. Only the assembly order failed.

## Not verified

Neither trial passed the full review. These two runs do not establish a typical success rate or cost. The default spending exception, interruption handling, updated budget reminders and refinements to feedback about blocked placements, loose copies, joint preservation and colors came after or during the trials. The final revision has offline coverage only. No physical build or signed-in production test was attempted.

## Where it lives

- [Inspection and publication](../../backend/pip_premium/tools.py)
- [Standard checker adapter](../../backend/pip_premium/physical.py)
- [Design instructions](../../backend/pip_premium/agent.py)
- [Tests](../../backend/tests/test_pip_premium.py)
