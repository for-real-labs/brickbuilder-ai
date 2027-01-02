# Pip Premium · Find the Ultimate Human Frame across categories

- **Date** 2027-01-01
- **Agent** Pip Premium (`pip-premium`)
- **Pull request** [#703](https://github.com/for-real-labs/brickbuilder-ai/pull/703)

## What changed

When the subject, inspected family and anatomy leave the category unknown, Pip searches model titles and keywords across categories. The most specific matching phrase wins. A tie between categories leaves the category open. Size words alone cannot select a section. Eligible techniques linked to the selected section take priority for that feature.

Chipsqueak’s Ultimate Human Frame joins the figure examples as a GoBricks adaptation. Eight sections teach the neck, shoulders, waist, hips, elbow, grip, knee and ankle. Five assemblies can be loaded individually.

## Why

Pip skipped model retrieval for uncategorized prompts such as “android” even when a study listed the exact keyword. The new frame and the existing seated fisherman also share anatomy terms.

## What stayed the same

Existing subject and family matches take precedence. The search uses local data. No extra model calls, changes to pricing or changes to physical checks are involved.

## Results

Offline searches found the frame for android, small mech, robot skeleton, human, person and character. All eight sections and their lessons reached the designer. Seated person and fisherman retained their measured examples. All five assemblies resolved. The saved model replayed 33 placements in 24 viewer steps.

## Not verified

Physical travel, durability and paid generation quality remain untested.

## Where it lives

See `backend/pip_premium_chatgpt/engine/portfolio.py`, `reference/portfolio/reviewed-ultimate-human-frame.json` in the same package and `backend/tests/test_workshop_portfolio.py`.
