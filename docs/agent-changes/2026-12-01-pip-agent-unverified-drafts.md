# Pip keeps failed drafts available for editing

- **Date** 2026-12-01
- **Agent** Pip agent (`pip-agent`)
- **Pull request** [#471](https://github.com/for-real-labs/brickbuilder-ai/pull/471)

## What changed

When Pip saves a draft that failed verification, its owner can reopen it in the
viewer and from model history. The viewer marks it as unverified. The notice
reports the refund when the credit ledger confirms it.

Owners can edit or export the draft, or restore an earlier verified revision.
The draft keeps its failed status and stays private. Verification still gates
published instructions, ordering, and community posts.

## Verification

Tests exercise opening and editing an archived draft, ownership and refunds,
exporting draft LDraw, and restoring a verified revision after a failed draft.
Live usage and build costs were not measured.

## Where it lives

[Pip draft storage](../../backend/src/utils/pip_drafts.py) and
[the model viewer](../../frontend/src/components/LandingModelWorkspace.tsx).
