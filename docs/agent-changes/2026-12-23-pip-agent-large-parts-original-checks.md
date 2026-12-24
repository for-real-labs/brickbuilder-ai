# Pip Premium · Larger parts with original checks

- **Date** 2026-12-23
- **Agent** Pip Premium (`pip-agent`, `claude-opus-5-6-premium`)
- **Branch** `pip-premium-large-parts`

## What changed

The [larger parts experiment](2026-12-23-pip-agent-larger-parts.md) now uses the original Premium diagnostics, prompts for tool use, and spending limit from main at `9918d3ad4`. The only generation change from that baseline is the preference for larger parts in continuous regions in place of the suggested piece range. The experimental Standard feedback from [PR #634](https://github.com/for-real-labs/brickbuilder-ai/pull/634) was withdrawn before merging.

## Why

Keeping the original checks makes it possible to study part selection independently of changes to the validation and revision process.

## What stayed the same

The Premium ID, full LDraw library, model, UI and 100-credit price stay the same. Standard continues to check its own builds.

## Results

All 33 Premium tests passed on this branch, including the prompt and explicit piece limit test. The previous experiment’s results include Standard feedback and describe the earlier version only.

## Not verified

No paid model generation or live deployment was performed for this rollback.

## Where it lives

- [Design brief](../../backend/pip_premium/agent.py)
- [Original overlap checks](../../backend/pip_premium/diagnostics.py)
- [Tests](../../backend/tests/test_pip_premium.py)
