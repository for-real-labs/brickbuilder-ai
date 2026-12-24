# Pip Premium uses the Pip Chat studio for 100 credits

- **Date** 2026-12-23
- **Agent** Pip Premium (`pip-agent`, `claude-opus-5-6-premium`)
- **Pull request** [#632](https://github.com/for-real-labs/brickbuilder-ai/pull/632)

## What changed

- New Premium builds use the [Pip Chat experiment](2026-12-23-pip-chat-local.md). Opus 5.6 controls a single conversation with 19 tools, full LDraw part lookup, Python files, visual inspection and an estimated $1.50 model budget.
- The former Premium research and construction loop has been removed. The studio can inspect 1,525 complete reference MPDs and 17,162 sections. Inline part definitions are omitted so the designer can inspect the assemblies with the installed part meshes.
- The service checks explicit piece limits, selected inventory, known parts, transforms and edit compatibility. Rectangular intersections, duplicate placements and isolated bounds are advisory. Premium no longer requires the Standard physical checker to approve a finished build.
- The worker flattens the finished geometry for the viewer, inventory and future edits. It generates an edit script from physical placements only. Linux isolates the guest scripts and checks the sandbox at startup.
- Premium now costs 100 credits per new generation. Older charges retain their original refund amounts.

## Why

The goal was to bring the experimental designer's control over research, detail and revision to Premium at a lower customer price.

## What stayed the same

The existing Premium selection, agent ID, permissions, progress UI, photo inputs, wallet types, cancellation and refund flow remain in place. Standard builds and edits still cost 20 credits. The Premium identifier stays the same for existing clients and saved models.

## Results

Twelve local experimental builds took a median 6m 51s. Eleven new runs averaged an estimated $1.08–$1.10. One interrupted request had incomplete usage. The earlier owl used two manual restarts. Four models had rectangular overlap warnings. Two reference imports encountered inline part definitions, now covered by regression tests. All twelve exports retained their placements, transformations, colors and quantities when converted to the web edit format.

## Not verified

The trials used different reference selections and did not exercise a paid production request. The checks cannot establish physical stability, connectivity or availability of every part in a chosen color.

## Where it lives

- [Premium adapter](../../backend/pip_premium/generation.py) and [conversation](../../backend/pip_premium/agent.py)
- [Generation worker](../../backend/src/requests/pipToBricks.py)
- [Billing migration](../../supabase/migrations/20261223190000_pip_premium_100_credits.sql) and [Premium selector](../../frontend/src/pages/LandingPage.tsx)
