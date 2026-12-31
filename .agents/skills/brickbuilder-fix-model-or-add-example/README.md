# BrickBuilder Fix Model or Add Example

In a BrickBuilder chat, say **“fix model”** or start directly with **“add as example”** or **“add this as an example.”** You can also select `$brickbuilder-fix-model-or-add-example` in Codex. No earlier generation or edit is required.

- **“Fix model. Smooth the hood and keep the wheel arches.”** Share a generation link or ID, a model file, a local run or a screenshot. The [skill](SKILL.md) reads available generation notes, checks what Pip chose and actually used, and shows comparable views as you iterate. It flags missing evidence and preserves what worked.
- **“Add this as an example.”** Share a model page, LDraw file, instructions or image. Codex looks for a buildable 3D file first. It briefly reports which existing examples, sections and techniques are similar, what differs and what could be reused or added.
- **New reviewed Premium examples** become candidates for direct construction edits. Codex checks the original assembly, section boundaries and available mounting points. A related prompt can then test what Pip preserves, changes and verifies. See [the editable example checklist](../../../backend/pip_premium_chatgpt/README.md#editable-premium-examples).
- **When only instructions are available**, Codex works through the steps to reconstruct a private model. It checks part IDs, colors, quantities, repeated subassemblies and attachment points against the checked export. It uses the subassembly boundaries and installation order to identify techniques. [How the skill handles sources and steps](references/add-example.md) explains the evidence and checks.
- **When only images are available**, Codex explains what it could access and asks before starting a reconstruction. A yes authorizes a draft. Codex identifies inferred details and shows you the result for review.

| What you say | What Codex does |
| --- | --- |
| “Add as example” with a new source | Checks the source and library, shows the proposed model and asks you to approve and save the exact revision. |
| “Looks good except for the roof.” | Revises the model and shows it again. |
| “Looks good.” | Lists the proposed additions and asks whether to update learnings. Nothing is saved yet. |
| “It’s good, add as example.” | Saves the approved build, sections, parts, techniques and lessons. “Update learnings” or “add learnings” after approval also works. |
| “Yes” to a specific approval and save proposal | Saves the revision and scope in that proposal. |

Before saving, Codex [expands search terms](references/add-example.md#expand-and-test-search-terms) separately for the example, sections, parts and techniques. It tests alternate wording, exact part IDs and incompatible requests. A guitarist’s hand can find a compatible grip from a seated angler without searching for fishing.

Physical assembly validation is optional for examples. Codex can save an approved [visual example](references/registration.md#visual-examples) with its LDraw model, section images and searchable lessons even when connections or assembly order are unverified. For replay-verified examples such as the [seated fisherman](../../../backend/pip_premium_chatgpt/reference/portfolio/reviewed-waters-edge.json), Pip can also retrieve measured section geometry and stud locations. Generated builds retain their normal checks. Changes to the reviewed model need fresh approval. You can limit a save to one section or just the example. Codex checks for duplicates, preserves a proven method when a linked alternative fits a different shape, and tests retrieval for the approved changes. It reports what it added or reused, remaining limitations and where the changes are available. The [Pip Premium library](../../../backend/pip_premium_chatgpt/README.md#construction-studies) supplies the records to future builds and edits after deployment.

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

## Automatic assembly fitting

[Check the mounting interface](references/registration.md#check-automatic-fitting) when adding replay-verified examples. Premium can reuse a bearing and attach a different payload. Separate section labels, a measured interface and a tested alternate pose make that lesson easier to verify across unrelated subjects. Visual-only records stay available as visual studies. Saved candidates remain private until separately approved for shared reuse.
