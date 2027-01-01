# Pip Premium · Try an alternative after a verified build

- **Date** 2027-01-01
- **Agent** Pip Premium (`pip-premium`)
- **Pull request** [#694](https://github.com/for-real-labs/brickbuilder-ai/pull/694)

## Change and rationale

A verified first draft often ended the search for useful movement. The persistent builder now gets a proposed set of commands to try a compatible alternative before cosmetic edits, inspect both builds and keep the stronger candidate. It can decline for a specific conflict or budget constraint. The reviewer considers useful mechanisms as part of part choice. Joint count alone earns no credit.

Rank fitted loads by how far their piece centers spread across the plane of rotation. This favors features that visibly change when turned. For inferred moving features, also consider donors with the same travel goal or a support that names the load. Screen up to two proposed scripts per suggestion pass through the physical compiler before offering one to the agent. The preflight checks a static build. Normal review and export checks still apply. The current tool handles turntable assemblies with flat seats.

## Live tests

Both fresh jobs used only “a dog” as the brief. The first job cost $1.20. It fitted all three hound sections, declined a tail swivel and selected a 421-piece dog. The second job used a reduced $0.80 cap and cost $0.43. The planner assigned the swivel only to the tail. The agent tried that option and other changes in one draft. The tail and the unrelated edits each failed independently in isolation. The verified 439-piece fallback passed. Neither agent attempted a head swivel.

## Follow-up and limits

After the second run, the shared travel goal and static preflight were added. On offline replay, the harness suggested the head swivel for both first verified builds. Executing those suggestions locally produced 447 and 442 pieces. Each moved all 39 head pieces with the rotor. Whole-model checks passed at 13 poses from −30° through +30°, with assembly replay at the center and endpoints. Inventory, ordered BrickBuilder reader comparisons, step directions and guide spot checks passed for both exports.

No fresh live job tested the final ranking and preflight together. The offline executions establish feasibility only. No physical brick tests, changes to Standard, production budget changes or deployment.

## Code

See `backend/pip_premium_chatgpt/engine/{studio,section_fit,review}.py` and `backend/tests/test_workshop_studio.py`.
