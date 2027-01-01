# Pip Premium · Try a swivel from another example

- **Date** 2027-01-01
- **Agent** Pip Premium (`pip-premium`)
- **Pull request** [#694](https://github.com/for-real-labs/brickbuilder-ai/pull/694)

## What changed

The persistent builder considers appearance, structural support and movement separately. After a verified fit, the workspace can suggest one optional experiment with a bearing from another example. The builder can inspect the offered swivel by ID, try it on an unchanged fitted section and restore its previous version.

The fitter looks for two complete underside seats and a plate from the donor that can span them. It checks the moving section against the retained supports in five-degree increments from −30° to +30°. It emits editable local placements. Other parts of the model still require a separate clearance check. The ordinary build, replay and export gates still apply.

## Why

Planning alone left a working inherited joint in place. When explicitly asked to install a suggested swivel, the agent could not inspect its ID. The compound validator also routed a model with a turntable through the wrong checker and reported a rotation error on an unrelated part. The compound checker now recognizes a unique, coaxial 3680 and 3679 pair in its local frame. Missing, shared and misaligned pairs fail validation.

## Results

Two live runs used the planning change before the tool and validator fixes. The short prompt cost $0.68. It selected the reviewed head, paws and tail and kept the existing ball joint in a 438-piece dog. The explicit diagnostic cost $1.64. It attempted two complete swivels and a probe, then selected the verified 434-piece fallback.

After the validator fix, an unchanged agent-authored swivel draft assembled with 439 pieces. Its head still collided in wider turns. Offline, the workspace proposed a matching donor for each recorded build. Executing those suggestions moved the 39-piece head as a unit on the rotor and added three pieces. Both 441- and 437-piece models passed inventory, replay, ordered BrickBuilder reader and step-direction comparisons. The first, middle and last guide steps opened in a browser. Both models passed whole-model checks at 13 poses from −30° to +30°, with assembly checks at the endpoints and center.

## Limits

No fresh agent run tested acceptance of the new suggestion. Both tests used the same body and measured section. The tool handles compatible turntables and flat seats. It cannot adapt arbitrary joint families. The samples do not establish continuous clearance, friction or load capacity in physical bricks. No change to Standard, job budget or production deployment.

## Where it lives

See `backend/pip_premium_chatgpt/engine/{articulated,section_fit,section_swivel,studio}.py` and the workshop articulated and studio tests.
