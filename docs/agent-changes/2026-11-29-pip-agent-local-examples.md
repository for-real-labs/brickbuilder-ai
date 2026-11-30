# Pip agent searches for examples on local builds

- **Date** 2026-11-29
- **Agent** Pip agent (`pip-agent`)
- **Pull request** [#449](https://github.com/for-real-labs/brickbuilder-ai/pull/449)

## What changed

The local build form enables **Show example builds first** by default. A local user can turn it off in generation settings. TypeSafe reranks the matches when configured. Otherwise Pip uses keyword search.

## Why

The frontend waited for a signed-in account to discover example support. Standard local installs run without an account, so they never requested examples.

## What stayed the same

Pip keeps the same agent ID, model, and backend search. Hosted builds still use the options loaded for the signed-in account. Edits continue from the existing design and skip example search.

## Results

The UI tests check that an unsigned-in local build sends the example flag by default and honors turning it off.

## Not verified

Model quality and build cost were not measured.

## Where it lives

[Landing page](../../frontend/src/pages/LandingPage.tsx)
