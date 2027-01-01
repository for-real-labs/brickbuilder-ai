# Pip Premium · Remove automatic web image search

- **Date** 2027-01-01
- **Agent** Pip Premium (`pip-premium`)
- **Pull request** [#691](https://github.com/for-real-labs/brickbuilder-ai/pull/691)

## What changed

Premium no longer generates a web image query or downloads subject photos and LEGO set images. Text-only builds start from the brief and reviewed construction library. The planner can use images the user supplies. Pip Lab no longer offers a Premium image search switch. Old request files can still be read, but their search flag cannot enable web lookup.

## Why

An incidental pose in a search photo influenced both planning and review. The review proposed replacing a usable articulated frame to match a pose the user never requested.

## What stayed the same

Reviewed examples, sections, techniques, local renders, uploaded photos and Pip Standard remain available. Pricing and the spending limit are unchanged. Historical records were left intact.

## Results

Offline planner tests checked text and uploaded photo inputs with the legacy flag enabled. Both went directly to target planning. The Pip Lab test checked the Premium explanation and Standard controls.

## Not verified

No paid generation or production rollout was performed. The effect on recognition quality and total generation cost has not been measured.

## Where it lives

See `backend/pip_premium_chatgpt/engine/targets.py`, `backend/pip_lab/worker.py` and `frontend/src/pages/PipLab.tsx`.
