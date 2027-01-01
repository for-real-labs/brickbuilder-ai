# Pip and Pip Premium · Retire the paired wing recipe

- **Date** 2026-12-31
- **Agents** Pip and Pip Premium

## What changed

Removed the Standard skywings definition, search terms and mounting examples. Rebuilt the Premium index without the swept wings recipe, paired wing model, left and right wings, and shoulder beam section.

## Why

A bat trial cited this recipe and drew fixed panels without its hinges. Premium rejected the example's first tilted hinge at 60°, 70° and 75°. The reviewed Medieval Dragon provides an alternative with measured shoulder connections.

## What stayed the same

Agent IDs, pricing, physical checks, other recipes and the reviewed dragon are unchanged. Saved Standard scripts already contain the expanded definition.

## Results

One offline bat lookup still returned the dragon wing, jaw and foot lessons. The paired beam disappeared. The other 809 Standard portfolio entries were unchanged. A previously expanded script reproduced all 292 placements including the test plate.

## Not verified

No paid generation ran against the changed library. Removing this example does not guarantee articulated wings.

## Where it lives

See backend/pip_agent/recipes, backend/scripts/build_pip_portfolio.py and backend/pip_premium_chatgpt/reference/portfolio/standard.zip.
