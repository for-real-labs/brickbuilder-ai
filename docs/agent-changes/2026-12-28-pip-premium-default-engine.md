# Pip Premium · Default engine for builds and edits

- **Date** 2026-12-28
- **Agent** Pip Premium (`pip-premium`)
- **Pull request** [#655](https://github.com/for-real-labs/brickbuilder-ai/pull/655)

## What changed

- Selecting Premium runs the [Brickwith workshop](2026-12-28-pip-premium-chatgpt-brickwith-palette.md) for both new models and edits. The version menu calls it **Pip Premium**.
- Premium requests with no version, the default version or the old `pip-premium-chatgpt` identifier all run the same worker. New design files and tracking events record `pip-premium`. Historical files keep their original identifiers.
- The original studio workflow is no longer a web option. Its shared tools still support the viewer and the separate One-by-one subassemblies engine. Choose Standard or One-by-one when building from an inventory. Only One-by-one offers the larger-parts switch.

## Why

Previously, the same Premium request could run a different engine depending on whether the caller specified a version. The default now uses the reviewed examples, technique search, geometry checks and visual reviews that were available through a separate menu entry.

## What stayed the same

Standard remains the initial tier. Premium keeps its access checks and 100-credit price. The workshop keeps its model choices, spending limit, Brickwith catalog and saved review notes and images. Claude v1 and One-by-one remain separate options. Existing models can still be opened and edited.

## Results

Local tests covered the version menu, request bodies, routing, edit geometry, inventory rejection before billing and review storage. The frontend production build passed.

## Not verified

No paid generation was run for this change. There are no new quality, latency or model cost measurements.

## Where it lives

- [Premium menu](../../frontend/src/pages/LandingPage.tsx) and [request options](../../frontend/src/services/pipAgentApi.ts)
- [Version handling](../../backend/src/requests/pipModelCall.py) and [build dispatch](../../backend/src/requests/pipToBricks.py)
- [Pip Premium construction library](../../backend/pip_premium_chatgpt/README.md#construction-studies)
