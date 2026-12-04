# Pip agent adds a private Amazon Ergo 1.0 model option

- **Date** 2026-12-04
- **Agent** Pip agent (`pip-agent`)
- [Pull request #479](https://github.com/for-real-labs/brickbuilder-ai/pull/479)

## What changed

- Pip can use Amazon Ergo 1.0 on Bedrock for build decisions. Generation settings offers the option to the email configured in `PIP_ERGO_ALLOWED_EMAIL` when that account already has access to the private model picker.
- Ergo accepts text. GPT-6.2 Sol describes the original references and intermediate renders for Ergo. Pip records each provider's usage and pays for both from the same build budget. The design model uses BrickBuilder billing.

## Why

This gives the owner a way to compare Ergo's design decisions with GPT-6.2 Sol's on the same build brief and reference photos.

## What stayed the same

GPT-6.2 Sol remains the default design model. Pip uses the same toolset, build checks, repair, and round limit.

## Results

The mocked run published a model through Pip and verified that Ergo received text observations from both the reference photo and intermediate renders. It also checked that the build recorded both providers' usage. Live AI cost, model turns, time, part count, and visual quality are pending a real Bedrock run.

## Not verified

Live Bedrock access and a signed-in production build require `AWS_BEARER_TOKEN_BEDROCK`, an existing OpenAI key, and the configured account email. The first comparison build is pending a Bedrock credential.

## Where it lives

- [Pip model configuration](../../backend/src/utils/building_agents.py)
- [Bedrock adapter](../../backend/fable_agent/bedrock_provider.py)
- [Pip round loop](../../backend/fable_agent/lean.py)
- [AWS model card](https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-amazon-ergo-1-0.html)
