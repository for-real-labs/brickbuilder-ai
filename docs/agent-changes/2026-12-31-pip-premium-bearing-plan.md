# Pip Premium · Plan moving sections before drafting

- **Date** 2026-12-31
- **Agent** Pip Premium (`pip-premium`)
- **Pull request** [684](https://github.com/for-real-labs/brickbuilder-ai/pull/684)

## What changed

- Infer central mechanical actions from ordinary descriptions and test donor joints with sample loads before drafting.
- Allow rigid details on compatible moving sections. Repair loose seams in the local frame and remove unsupported square trim when necessary.
- Check nearby hinge stops, match the most specific section names and include bearing choices in owner reports.

## Why

[Earlier fitting](2026-12-31-pip-premium-section-motion.md) could find an appropriate bearing after drafting but leave too little space to install it.

## What stayed the same

The existing Premium agent ID, $2 ceiling and assembly eligibility rules remain. Functional checks remain separate. Other agents are unchanged.

## Results

[Eight fresh generations](../pip-generic-motion-trials.md) cost $12.20 total. Seven passed digital assembly replay and guide checks. Two of five initial models demonstrated the primary motion. The robot and truck retries also demonstrated it, including a recheck of the unchanged truck export. The laptop could tilt but failed to close and the retry had no valid export.

## Not verified

No physical build or signed-in production generation was tested. Later repair fixes were tested on fixtures. The runs used successive versions.

## Where it lives

Start in `backend/pip_premium_chatgpt/engine/` with `bearing_plan.py`, `section_motion.py`, `functional.py` and `notes.py`.
