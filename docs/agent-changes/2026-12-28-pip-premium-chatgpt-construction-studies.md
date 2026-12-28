# Pip Premium ChatGPT · Searchable construction studies and approved chat fixes

- **Date** 2026-12-28
- **Agent** Pip Premium ChatGPT (`pip-premium-chatgpt`)
- **Pull request** [#653](https://github.com/for-real-labs/brickbuilder-ai/pull/653)

## What changed

- Pip can retrieve Pip Standard examples, component studies, helper styles and recipe guidance through its existing search. It ranks whole models and sections separately and uses new observations from visual review to revisit a choice.
- The designer sees selected renders, local placements, supporting studs and relevant part names. Some Standard samples also have equivalent workshop Lua commands. The runtime never loads Standard scripts from the example archives.
- The library includes a brown lakehouse, a glass A-frame, two tree studies, two toucans, a pheasant and a repaired display peacock. Fifteen additional native construction choices report execution. Nine measured lessons are searchable without adding new commands.
- The Codex skill requests the owner's saved review with the opt-in BrickBuilder model lookup. It records parts, contacts, changes and sections privately while editing. Linked variants retain independent fit conditions. Visual review may surface one close alternative for a flagged feature within the existing shortlist. The two toucan bills demonstrate this choice. Saving requires approval of the exact build and a request to add it. The resulting studies join the same search after release.

## Why

The earlier search could select examples for different car sections. It had a few foliage, bird and building methods but lacked comparable access to complete workshop builds and their parts. Standard contained reusable knowledge in a different format.

## What stayed the same

This extends the existing agent ID. Pricing, generation limits, physical profiles and assembly checks are unchanged. Pip Standard and the other Premium variants retain their own engines. A retrieved assembly does not count as an executed technique.

## Results

The importer measured 397 styles from 19 helpers, all 16 recipes, 63 models and component fixtures, and 338 sections including 17 vehicle fittings. Seventy-six styles reproduced the sampled placements in workshop Lua. All eight additional workshop builds passed digital assembly replay. The previous 355-piece peacock export had a collision. Its repaired study has 363 pieces.

Offline checks exercised the ranking, actual prompt content and review evidence. They caught and corrected an irrelevant driver selection for a generic bird and a motor that outranked a requested float repair. The checks used no paid generation turns.

## Not verified

No physical models were assembled. No new end-to-end paid generation was used to measure final visual quality, latency or the incremental retrieval cost.

## Where it lives

Start with the [workshop guide](../../backend/pip_premium_chatgpt/README.md#construction-studies), [catalog and selection](../../backend/pip_premium_chatgpt/engine/portfolio.py), [importer](../../backend/scripts/build_pip_portfolio.py), [registration checks](../../backend/scripts/register_workshop_study.py) and [Codex workflow](../../.agents/skills/fix-model-and-update-learnings/SKILL.md).
