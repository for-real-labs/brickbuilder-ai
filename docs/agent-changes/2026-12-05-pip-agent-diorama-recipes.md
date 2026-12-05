# Pip agent adds recipes for diorama repairs and figure detail

- **Date** December 5, 2026
- **Agent** Pip agent (`pip-agent` and its recovery-enabled Lean v2 variants)
- **Pull request** [#494](https://github.com/for-real-labs/brickbuilder-ai/pull/494)

## What changed

Pip searches the recipe catalogue using a draft's physical findings during validation. Photo-only generations can use a short description of the reference to find recipes. The catalogue now includes a stud-mounted seat for decorative effects and a worked side-stud detail for faces, with guidance on distinguishing character silhouettes.

When validation retrieves the attachment recipe, Pip tries moving small floating groups as intact units. The search stays within one stud per horizontal axis and one brick vertically. A candidate has to improve measured connectivity, preserve unaffected sections, and introduce zero other checker errors. The validation builder gets the current check and one preview. Single-model Sol requests use a 40¢ AI budget.

## Why

One large scene contained isolated hair, costume, and effects pieces. Its saved report summarized most loose groups, so repairs spent several rounds on individual pieces. The user also asked for a less simplified interpretation of the input.

## What stayed the same

The agent ID, six-round limit, physical check required for delivery, and existing validation credit policy still apply.

## Results

On the archived 836-piece scene, the automatic pass moved 38 placements and left one loose two-piece group. Three direct local Pip replays selected the attachment recipe. A four-round endpoint replay
spent 30.4¢. It connected the remaining detail and stopped on a building-order error in the
reactor. The prior live validation spent 72.1¢ and stopped with floating pieces.

The validation endpoint completed a two-piece control for 1.3¢. A photo-only Pip generation
retrieved both recipes for 16.2¢ and still had six floating placements after six rounds.
Validation repaired that new draft for 7.3¢ and its reopened 366-piece export passed with 125
instruction steps. A Pip edit added eight hair placements to a 487-piece model without removing or moving other parts
and passed the full checker for 26.3¢.

A separate local rebuild using direct model calls for design and local geometry tools passed the checker at 487 pieces with 186 instruction steps. It included distinct face details, layered hair, armor and coat relief, two blade profiles, tapered feathers, and rooted effects.

## Not verified

The exact archived scene still needs an assembly-order repair. The original photo was unavailable in the saved draft, so the rebuild used the draft's geometry and renders as its reference. Production validation and physical assembly were outside this local test.

## Where it lives

- [Recipe catalogue and contribution guide](../../backend/fable_agent/recipes/README.md)
- [Loose detail repair](../../backend/fable_agent/detail_seating.py)
- [Validation worker](../../backend/src/requests/fableToBricks.py)
