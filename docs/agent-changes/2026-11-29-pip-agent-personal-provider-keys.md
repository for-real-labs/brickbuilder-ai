# Pip agent uses personal OpenAI and optional Jev keys

- **Date** 2026-11-29
- **Agent** Pip agent (`pip-agent`)
- **Pull request** [#448](https://github.com/for-real-labs/brickbuilder-ai/pull/448)

## What changed

- Setup on localhost accepts an OpenAI project key and an optional Jev key. Both can also be entered in Settings.
- Hosted subscribers can choose their own OpenAI key for Pip. In that billing mode Pip searches for examples using the account's Jev key when available.
- Pip can rank keyword matches through the TypeSafe API when the local Jev command is absent. Example search uses keyword ranking when the key is absent or Jev fails.

## Why

The standard local install starts with OpenAI alone. The optional ranking step can be enabled from the same setup screen or added later.

## What stayed the same

Pip keeps the same agent ID, default model, build tools and publication checks. Hosted managed builds continue to use the service's configured credentials.

## Results

Tests exercise request-scoped credentials, direct reranking with a simulated Jev response, 401 fallback, and saving OpenAI alone or both keys. Keyword search found five examples each for a truck, a fire station, and a race car. A direct request to Jev for a fire station returned five examples and reported 2,229 input tokens.

## Not verified

A complete hosted build on a personal OpenAI key remains unverified. Model quality and generation time were not measured.

## Where it lives

- [Pip example retrieval](../../backend/fable_agent/examples/retrieval.py)
- [Pip web generation](../../backend/src/requests/fableToBricks.py)
- [Encrypted account key storage](../../backend/src/utils/provider_keys.py)
