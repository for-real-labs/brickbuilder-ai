# Pip agent: find relevant examples within the piece limit

- **Date:** 2026-12-12
- **Agent:** Pip agent (`pip-agent`)
- **Pull request:** [#560](https://github.com/for-real-labs/brickbuilder-ai/pull/560)

## What changed

- Pip first looks for relevant references at or below the requested or configured piece cap. Subject keywords determine whether a match is strong enough, and the same inputs give the same first-pass order. Weak or missing matches lead to the regular search, which can include larger references.
- Pip's example library now includes the 183-piece red Brickwith Vintage Car, adapted from LEGO set 40448. Search terms include vintage, small, classic, convertible, roadster, cabriolet, and open top.
- Pip can now fit up to 7,000 characters of examples in the starting prompt.

## Why

An appropriately sized reference gives Pip useful proportions and construction techniques for a smaller build. Larger references can still help with uncommon subjects.

## Results

The registered Vintage Car passed Pip's Brickwith inventory, road vehicle assembly, and building-order checks. Retrieval tests cover an exact budget boundary, keyword discovery, and expanded search when the affordable references are weak.

## Not verified

Physical construction and a paid production build were outside this check.

## Where it lives

[Example script](../../backend/fable_agent/examples/library/40448-1/brickwith.py) · [Retrieval](../../backend/fable_agent/examples/retrieval.py) · [Tests](../../backend/tests/test_fable_examples.py)
