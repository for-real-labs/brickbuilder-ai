# Pip Premium uses complete set inventories when choosing parts

- **Date** 2026-12-25
- **Agent** Pip Premium (`pip-agent`, `claude-opus-5-6-premium`)
- **Pull request** [#640](https://github.com/for-real-labs/brickbuilder-ai/pull/640)

## What changed

- Each selected catalog set has a read-only list of parts, colors and quantities. The inventory works independently of the set photo and LDraw file. Larger lists remain searchable in the workspace when an inline copy would cost too much.
- Pip can look up reference shapes with `find_set_parts`. It shows source colors and quantities separately from supplier colors. Stocked suggestions for each system and `search_parts_semantic` favor relevant shapes used in real sets. Other stocked parts remain eligible.
- A study of a specific mechanism can use the full inventory of its own parent set. The extra suggestions stay local to that system.

## Why

The [discovery index](2026-12-25-pip-agent-whole-set-search.md) highlights 18 characteristic shapes. On set 76920, that list missed windshield 65632 and side panels 87552. The engineer needs a way to find those even if only the inventory is available.

## What stayed the same

The Premium ID stays the same because this extends the same search and design workflow. Pricing, Opus 5.6 High, stock constraints, physical checks, visual approval and Pip Standard are unchanged. Reference counts do not constrain the build. Personal libraries, uploaded images, explicit inventories, piece limits and preset paths continue to skip whole-set selection.

## Results

The local archive contains inventories for all 17,900 indexed sets. The prompt “blue sports car” returned 95 part and color combinations for 76902, 122 for 76920 and 36 for 30343. Two related LDraw files supplied additional lists. A planner using all three primary CSVs cited both 65632 and 87552. It also proposed some unavailable parts. Engineering still has to find stocked alternatives.

Replaying part selection on this plan's 16 systems resolved all 16 parent inventories. Across the entire request there were 18 distinct sets and 2,347 part and color entries. Of 96 candidate positions, 70 had a reference match. These counts measure retrieval. They do not measure visual quality or use in the finished assembly.

## Not verified

Catalog numbers, alternate builds and printed variants can use different identifiers from LDraw. A matching item does not establish an attachment. No physical build or production rollout was performed.

## Where it lives

- [Catalog builder](../../backend/scripts/build_premium_set_index.py), [inventory lookup](../../backend/pip_premium/set_parts.py) and [discovery](../../backend/pip_premium/whole_sets.py)
- [Part ranking](../../backend/pip_premium/catalog.py), [system suggestions](../../backend/pip_premium/systems.py) and [tests](../../backend/tests/test_pip_premium_whole_sets.py)
