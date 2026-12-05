# Pip: One validation attempt per unverified draft

- **Date:** 2026-12-05
- **Agent:** Pip (`pip-agent`)
- **Pull request:** [#492](https://github.com/for-real-labs/brickbuilder-ai/pull/492)

## What changed

- The model viewer opens the exact draft produced by a build or edit. It keeps a new candidate when Pip cannot verify the edit or validation changes.
- A build or edit that leaves an unverified draft queues one customer email. The email describes the build issues and links directly to that revision.
- The owner or a signed-in viewer can start one validation per draft. After a failure, anyone opening the draft sees the team review notice. The requester also sees confirmation when the 20-credit refund posts.
- A failed validation refunds its credits to the original allowance. If the monthly allowance has expired, those credits go to the bonus balance.

## Why

A model can be viewable while its build checks have failed. Customers need to see the draft that failed and know what happens next. A shared draft needs one validation result for everyone who opens it.

## What stayed the same

Pip keeps the same agent ID, build checks, six-round limit and 20-credit validation price. The reviewer alert and the 24-hour review target still apply when validation fails.

## Results

Automated tests cover an exact draft preview, the single email queued for a failed build, simultaneous requests from two accounts, and refunds in the same billing period and after its allowance changes.

## Not verified

The tests use simulated builds and delivery. They do not send email to a real customer or measure build quality.

## Where it lives

- `backend/src/requests/fableToBricks.py`
- `frontend/src/components/LandingModelWorkspace.tsx`
- `supabase/migrations/20261205210000_pip_draft_notifications_and_validation.sql`
