# BrickBuilder Fix Model or Add Example

In a BrickBuilder chat, say **“fix model”** or start directly with **“add as example”** or **“add this as an example.”** You can also select `$brickbuilder-fix-model-or-add-example` in Codex. No earlier generation or edit is required.

- **“Fix model. Smooth the hood and keep the wheel arches.”** Share a generation link or ID, a model file, or a local run. The [skill](SKILL.md) reads available generation notes, checks what Pip chose and actually used, and shows comparable views as you iterate. It flags missing evidence and preserves what worked.
- **“Add this as an example.”** Share an editable model or its download page. Codex checks Studio `.io`, LDraw `.ldr` or `.mpd`, and other files such as `.mod` for usable brick placements. It briefly reports which existing examples, sections and techniques are similar, what differs and what could be reused or added.
- **New reviewed Premium examples** become candidates for direct construction edits. Codex checks the final adapted assembly, section boundaries and available mounting points. A related prompt can then test what Pip preserves, changes and verifies. See [the editable example checklist](../../../backend/pip_premium_chatgpt/README.md#editable-premium-examples).
- **If the model is missing**, Codex [checks available downloads](references/add-example.md#identify-what-the-user-has) and asks for the exact file or a direct link. Instructions, photos and inventories cannot supply the geometry. An existing adaptation requires your choice before it can stand in for the original.

## First pause after conversion

Codex checks Brickwith stock, runs BrickBuilder’s physical checks, replays the saved assembly and verifies the guide in BrickBuilder’s instruction reader before showing a conversion for approval. This also applies when no substitutions are needed. If a check fails, Codex repairs the draft and reruns the checks or reports the blocker.

Compare the verified result with the source, review substitutions and try the instructions. Say **“Continue”** to proceed to section extraction or request changes. Each revision goes through the same checks. You still decide separately whether to save the example.

## What the illustrated review looks like

Send a link or file and say **“Add this as an example to Pip.”** After editing a build together, **“Upload this version to Pip”** uses the latest approved revision. You can start from a generic request without naming sections, parts or joints.

1. **Whole model.** You see the current model from useful angles, the closest existing example and what makes this one worth adding.
2. **Sections and techniques.** Pictures beside each finding show how distinctive shapes, hidden supports, joints and unusual part combinations work. Codex explains what should stay together, what Pip can change and where the method might help another subject.
3. **Movement.** Where the model supports it, you see the real joint, the complete moving section and a tested second pose. Blue and red on joint diagrams distinguish the fixed and moving halves. Assembly checks and functional checks are reported separately.
4. **Proposed metadata.** Before saving, Codex shows the actual search terms, part roles and lessons for the example, every selected section and each construction technique, including how they link together.
5. **Your input.** Expect a few short questions based on what the inspection found. For a tipper, Codex might ask “Which details should stay recognizable?”, “The bed and hoist move separately. Is that intentional?” and “What else should I add or leave out before saving?” You can correct a finding, nominate a hidden detail, narrow the scope or approve the proposal. Already answered questions and approvals carry forward for the same revision.

## What reaches Pip Premium

An approved, verified 3D example can enter several searches independently. The editable model gives Pip a starting point. Named sections, specialist parts and methods let Pip borrow individual ideas. Verified detachable assemblies can supply mounting options even for unrelated subjects. For example, Pip can use a car’s turntable under a radar antenna without copying the car.

Codex checks the approved model against the editable source list, searches the sections and techniques, refreshes the mounting index for verified models and checks the new source’s entries. The final illustrated summary lists what was added, reused, excluded or still needs support. Zero usable joints is a valid result. Some unusual connections need new engine support. A fixture check alone cannot prove that a later generation will choose a joint or achieve its intended action.

See [joint inspection](references/add-example.md#inspect-the-checked-joints) for the offline image tool and [registration checks](references/registration.md#check-assembly-fitting) for the Premium pipeline. Paid trial generations and production deployment are separate from saving an example.

One save normally makes the **whole model selectable** and publishes its useful sections and construction techniques together. “Only save the head” keeps the host out of body selection. “Model only” skips the sections. The [private preview](references/registration.md#choose-what-to-publish) lists exactly which records would be written before approval.

The [reuse review](references/reuse.md) checks five things separately. Can Pip find the section, extract it, fit it automatically to another model, move the installed load and keep it in an actual generation? It includes short prompts, fitting without indexed mounts, and illustrated comparisons of attempted and retained versions when authorized evidence exists.

## Approval and saving

| What you say | What Codex does |
| --- | --- |
| “Add as example” with a new source | Verifies the conversion and instructions before pausing. After you continue, it inspects sections and asks for final approval to save. |
| “Looks good except for the roof.” | Revises the model and shows it again. |
| “Looks good.” | Lists the proposed additions and asks whether to update learnings. Nothing is saved yet. |
| “It’s good, add as example.” | Saves the approved build, sections, parts, techniques and lessons. “Update learnings” or “add learnings” after approval also works. |
| “Yes” to a specific approval and save proposal | Saves the revision and scope in that proposal. |

Before saving, Codex [expands search terms](references/add-example.md#expand-and-test-search-terms) separately for the example, sections, parts and techniques. It tests alternate wording, exact part IDs and incompatible requests. A guitarist’s hand can find a compatible grip from a seated angler without searching for fishing.

## Required for every new example

Codex keeps **one approved, buildable revision**. It uses the source temporarily and retains the attribution and license. It leaves your own files alone. It does not save an original copy or a visual-only fallback.

- Every placement must use a supported Brickwith part and color within the catalog’s quantity limits. Codex shows important replacements and asks you to approve any changed design.
- The saved assembly must replay without weak links. The inventory and guide must agree with the final model. The [verifier](references/registration.md#mandatory-verification) runs BrickBuilder’s actual LDraw reader and checks the ordered placements, directions and preassembly steps.
- If anything fails, Codex tries to repair it and repeats the checks. If still blocked, it explains why and saves nothing. Digital assembly verification does not prove physical strength. Motion is reported independently.
- You receive the final model, parts list and instructions. Only that checked geometry supplies new reusable sections and mounting examples.

For replay-verified examples such as the [seated fisherman](../../../backend/pip_premium_chatgpt/reference/portfolio/reviewed-waters-edge.json), Pip can also retrieve measured section geometry and stud locations. Generated builds retain their normal checks. Changes to the reviewed model need fresh approval. You can limit a save to one section or just the example. Codex checks for duplicates, preserves a proven method when a linked alternative fits a different shape, and tests retrieval for the approved changes. It reports what it added or reused, remaining limitations and where the changes are available. The [Pip Premium library](../../../backend/pip_premium_chatgpt/README.md#construction-studies) supplies the records to future builds and edits after deployment.

## Setup

Codex discovers the skill in this checkout. To use it across projects, run the following once from the repository root in a stable checkout. This also removes the old skill link if it points to this checkout.

```sh
mkdir -p "$HOME/.agents/skills"
skill=brickbuilder-fix-model-or-add-example
dest="$HOME/.agents/skills/$skill"
if [ ! -e "$dest" ] && [ ! -L "$dest" ]; then
  ln -s "$PWD/.agents/skills/$skill" "$dest"
fi
old="$HOME/.agents/skills/fix-model-and-update-learnings"
if [ -f "$dest/SKILL.md" ] && [ -L "$old" ] && [ "$(readlink "$old")" = "$PWD/.agents/skills/fix-model-and-update-learnings" ]; then
  unlink "$old"
fi
```

The link follows local edits and Git updates in that checkout. Open a new Codex chat and check the skills menu for **BrickBuilder Fix Model or Add Example**. If discovery is stale, restart Codex. Maintainers update this README whenever the skill, its scripts, metadata or guides change.
