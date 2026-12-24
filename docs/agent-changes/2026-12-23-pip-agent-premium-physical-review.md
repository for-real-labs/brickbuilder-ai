# Pip Premium uses Standard physical checks while designing

- **Date** 2026-12-23
- **Agent** Pip Premium (`pip-agent`, `claude-opus-5-6-premium`)
- **Pull request** [#634](https://github.com/for-real-labs/brickbuilder-ai/pull/634)

## What changed

- The existing inspection and publication tools now run Standard’s collision, clearance, connection and assembly checks on expanded LDraw geometry. They use the full library without supplier filters.
- The designer is asked to inspect a draft before finishing, resolve solid collisions and duplicates first, then support large disconnected groups. Examples include part IDs, section names and world coordinates. A clearance flag alone does not establish a solid collision.
- The studio reuses a report only for identical model text in the same job. Publication checks the final contents even when the designer skipped inspection. A direct publish can end the conversation before the designer sees those findings.
- Physical findings are advisory. The CLI includes the review in its JSON report. The web worker logs summary counts without the design or prompt.

## Why

The previous rectangular test missed five solid intersections in a 1,604-piece model. Nearby bounding boxes could also hide large assemblies with no measured connection. Strictly requiring an assembly order would reject designs that use intentional separate structures or unsupported joint types.

## What stayed the same

Premium retains its ID because existing builds remain compatible. It still uses a single conversation, 19 tools, the $1.50 estimated spending ceiling and 100 credits per new build. Explicit inventory and piece constraints, safe geometry export, refunds and the UI are unchanged. Standard’s approval criteria are unchanged. No new provider call or automatic repair phase is required.

## Results

Replaying the 12 saved Premium builds reproduced the independent Standard results for solid collision counts, unsupported pieces and unresolved clearances. Ten had reported solid collisions and none passed the complete review. The median local check took about 7.6 seconds across those 12 builds. The same tests matched the independent reports for 12 additional comparison models, including a model with a complete assembly order and ten unresolved clearances. The replay used no generation credits or model calls.

## Not verified

No paid generation or physical build was attempted. These replays assess detection only. They do not measure how often the designer resolves a finding.

## Where it lives

- [Inspection and publication](../../backend/pip_premium/tools.py)
- [Standard checker adapter](../../backend/pip_premium/physical.py)
- [Design instructions](../../backend/pip_premium/agent.py)
- [Tests](../../backend/tests/test_pip_premium.py)
