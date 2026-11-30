# Pip agent searches for examples on local builds

- **Date** 2026-11-29
- **Agent** Pip agent (`pip-agent`)

## What changed

The local build form enables **Show example builds first** by default. A local user can turn it off in generation settings. TypeSafe reranks the matches when configured. Otherwise Pip uses keyword search.

## Why

The frontend waited for a signed-in account to discover example support. Standard local installs run without an account, so they never requested examples.

## What stayed the same

Pip keeps the same agent ID, model, and backend search. Hosted builds still use the options loaded for the signed-in account.

## Results

The UI tests check that an unsigned-in local build sends the example flag by default and honors turning it off.

## Not verified

Model quality and build cost were not measured.

## Where it lives

[Landing page](../../frontend/src/pages/LandingPage.tsx)
