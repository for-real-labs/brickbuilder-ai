# Pip Premium plans the construction sequence before publishing

- **Date** 2026-12-23
- **Agent** Pip Premium (`pip-agent`, `claude-opus-5-6-premium`)
- **Pull request** [#636](https://github.com/for-real-labs/brickbuilder-ai/pull/636)

## What changed

- The designer measures attachment points, positions parts or rigid sections by those points and tests difficult connections before repeating them. It can try moving loose groups intact into a separate candidate file.
- Premium derives joint locations and sampled material from LDraw geometry. It checks intersections and connections, then tries taking the model apart along clear paths. The sequence runs backwards to produce instructions, including separate builds for assemblies that must go in as a unit.
- A successful publish returns the guide for that exact geometry. Failed checks identify affected parts for the next design pass. An unfinished draft stays separate from a published model.

## Why

The [original Premium studio](2026-12-23-pip-agent-premium-studio.md) could deliver detailed models with disconnected trim or inaccessible connections. Testing a mount early gives the designer a chance to keep the surrounding detail.

## What stayed the same

The Premium ID stays the same so existing selections and saved builds retain their meaning. The provider, budget, billing, inventory constraints, script isolation, reference library and Standard generation and edit paths remain unchanged. Saved models keep their existing instructions.

## Results

The new planner did not accept any of 12 original benchmark models totaling 17,581 pieces. It found orders for 49 of 189 named sections tested separately. Automatic translation connected 19 groups across five models. All 12 still needed design work.

A separate, manually adapted 2,904-piece study yielded 1,094 steps and 26 subassemblies. The viewer parser preserved every part, color and transform. The packed viewer scene resolved all placements. The Premium and web test suites passed locally.

## Not verified

No new paid generations, live requests or physical builds were performed. Sampling and inferred joints can miss or misclassify contacts. The bounded search only tries straight insertion paths. A passing guide does not guarantee strength, stability, hand clearance or availability of the requested colors. Visual quality and completion rates for fresh generations remain unmeasured.

## Where it lives

- [Studio tools](../../backend/pip_premium/tools.py), [design brief](../../backend/pip_premium/agent.py) and [placement helpers](../../backend/pip_premium/kit.py)
- [Measurements](../../backend/pip_premium/assembly/profiles.py), [fit](../../backend/pip_premium/assembly/fit.py) and [ordering](../../backend/pip_premium/assembly/order.py)
- [Web adapter](../../backend/pip_premium/generation.py) and [assembly tests](../../backend/tests/test_pip_premium_assembly.py)
