<p align="center">
  <img src="frontend/public/pets/pip.webp" alt="Pip, the BrickBuilder building buddy" width="160" />
</p>

# BrickBuilder AI: A LEGO® Building AI Agent and Web Application

**Pip** is an AI agent that takes text and image prompts and generates a buildable LEGO® set. The agent uses an LLM to design the model, checks the build, and gives you a 3D preview, building instructions, a parts list, and downloadable LDraw files. You can ask for changes and keep building from the result.

## Live Application

You can purchase credits to build with Pip in the cloud-hosted version at [BrickBuilder.ai](https://brickbuilder.ai/).

BrickBuilder is free to run locally with your own API key. Your model provider may charge for usage. [Run locally](#run-locally)

## Examples

| Lakehouse | Tiger | Red Mustang |
| :---: | :---: | :---: |
| [![Lakehouse](docs/assets/readme-examples/lakehouse.webp)](https://brickbuilder.ai/?id=ae910b6e-6854-49a8-978b-1a50ec737eff&exact=1) | [![Tiger](docs/assets/readme-examples/tiger.webp)](https://brickbuilder.ai/?id=126a7995-3bfe-4744-8008-c9eb39d386f5&exact=1) | [![Red Mustang](docs/assets/readme-examples/red-mustang.webp)](https://brickbuilder.ai/?id=84167665-0dc7-4088-a76f-96007dc98373&exact=1) |
| 478 pieces | 1,989 pieces | 1,326 pieces |

## Run locally

Install **Node.js 18+**, **Python 3.10+**, and **Git**.

```bash
npm install
npm start
```

`npm install` downloads the official LDraw parts library to `~/ldraw` if needed. To use a different library folder, set `LDRAW_DIR`. Open the local URL printed by the frontend server. The app saves models on your computer and runs without a BrickBuilder account by default. If Pip needs an OpenAI project key, the app prompts you to save one locally in `backend/.env`. You can also set `OPENAI_API_KEY` in that file yourself and then restart the app. Describe a model and press **Create** to build with Pip on GPT-6.2 Sol. To choose a Pip model, open **Generation settings**. The local app offers model selection without signing in. GPT models use an OpenAI API key and Claude models use an Anthropic API key. Text-only chat requests also use Jev or OpenAI for message routing.

The setup prompt also accepts an optional Jev API key. Jev helps Pip find more relevant build examples. Pip uses keyword search when you skip it. Add or change your keys in **Generation settings**, or set `TYPESAFE_API_KEY` in `backend/.env` for Jev. [Get an OpenAI key](https://platform.openai.com/api-keys) · [Get a Jev key](https://console.typesafe.ai/api-keys)

See the [backend setup guide](backend/README.md) for local API details.

## Pip lab

Run `npm start` and choose **Pip lab** in the local header, or open `/pip-lab` on the frontend URL. **Run offline sample** builds a scripted lighthouse with the Standard sandbox, checks and renderer. It needs the parts library and makes no provider calls.

For a new text build, set the model, budget and limits in **Brief & setup**. Adjust retrieval under **Find references** and add instructions under **Design** or **Review & revise**. **Save harness** stores your edits in this checkout. **Save & generate** runs Standard or the default Premium workshop with your local API keys and can incur provider charges. Lab settings only affect generations launched here. Each run uses a fresh interpreter so edits to the agent source also take effect on the next run.

Select a timeline entry to inspect the stage, its prompts, tool inputs, results and any provider-returned reasoning summaries. Images are represented by placeholders in prompt text. Source hints identify implementation files. The file list records first Python read attempts per stage for the engine, catalog, LDraw and run directories. It excludes native and sandbox subprocess I/O. **Load settings into harness** restores the selected run's inputs for another experiment.

The local server keeps prompts, traces and generated files under the ignored `backend/.pip-lab/` directory. Treat this directory as private. Lab builds stay separate from normal app history.

## BrickBuilder Fix Model or Add Example

In a BrickBuilder chat, say **“fix model”** or start directly with **“add as example”** or **“add this as an example.”** You can also select `$brickbuilder-fix-model-or-add-example` in Codex. No earlier generation or edit is required.

- **“Fix model. Smooth the hood and keep the wheel arches.”** Share a generation link or ID, a model file, a local run or a screenshot. The [skill](.agents/skills/brickbuilder-fix-model-or-add-example/SKILL.md) reads available generation notes, checks what Pip chose and actually used, and shows comparable views as you iterate. It flags missing evidence and preserves what worked.
- **“Add this as an example.”** Share a model page, LDraw file, instructions or image. Codex looks for a buildable 3D file first. It briefly reports which existing examples, sections and techniques are similar, what differs and what could be reused or added.
- **New reviewed Premium examples** become candidates for direct construction edits. Codex checks the original assembly, section boundaries and available mounting points. A related prompt can then test what Pip preserves, changes and verifies. See [the editable example checklist](backend/pip_premium_chatgpt/README.md#editable-premium-examples).
- **When only instructions are available**, Codex works through the steps to reconstruct a private model. It checks part IDs, colors, quantities, repeated subassemblies and attachment points against the checked export. It uses the subassembly boundaries and installation order to identify techniques. [How the skill handles sources and steps](.agents/skills/brickbuilder-fix-model-or-add-example/references/add-example.md) explains the evidence and checks.
- **When only images are available**, Codex explains what it could access and asks before starting a reconstruction. A yes authorizes a draft. Codex identifies inferred details and shows you the result for review.

| What you say | What Codex does |
| --- | --- |
| “Add as example” with a new source | Checks the source and library, shows the proposed model and asks you to approve and save the exact revision. |
| “Looks good except for the roof.” | Revises the model and shows it again. |
| “Looks good.” | Lists the proposed additions and asks whether to update learnings. Nothing is saved yet. |
| “Upload to Pip” or “add example to Pip” after approving a revision | Registers the approved 3D drawing for Premium edits when replay passes, indexes its useful sections and techniques and checks retrieval. Visual-only entries stay advisory. |
| “It’s good, add as example.” | Saves the approved build, sections, parts, techniques and lessons. “Update learnings” or “add learnings” after approval also works. |
| “Yes” to a specific approval and save proposal | Saves the revision and scope in that proposal. |

Before saving, Codex [expands search terms](.agents/skills/brickbuilder-fix-model-or-add-example/references/add-example.md#expand-and-test-search-terms) separately for the example, sections, parts and techniques. It tests alternate wording, exact part IDs and incompatible requests. A guitarist’s hand can find a compatible grip from a seated angler without searching for fishing.

Physical assembly validation is optional for examples. Codex can save an approved [visual example](.agents/skills/brickbuilder-fix-model-or-add-example/references/registration.md#visual-examples) with its LDraw model, section images and searchable lessons even when connections or assembly order are unverified. For replay-verified examples such as the [seated fisherman](backend/pip_premium_chatgpt/reference/portfolio/reviewed-waters-edge.json), Pip can also retrieve measured section geometry and stud locations. Generated builds retain their normal checks. Changes to the reviewed model need fresh approval. You can limit a save to one section or just the example. Codex checks for duplicates, preserves a proven method when a linked alternative fits a different shape, and tests retrieval for the approved changes. It reports what it added or reused, remaining limitations and where the changes are available. The [Pip Premium library](backend/pip_premium_chatgpt/README.md#construction-studies) supplies the records to future builds and edits after deployment.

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

The link follows local edits and Git updates in that checkout. Open a new Codex chat and check the skills menu for **BrickBuilder Fix Model or Add Example**. If discovery is stale, restart Codex. Maintainers update this section whenever the skill, its scripts, metadata or guides change.

## License

BrickBuilder is released under the [MIT License](LICENSE). Third-party models, assets and dependencies retain their own licenses and attribution. The [Premium example archive](backend/pip_agent/examples/archive/README.md) carries separate CC BY-SA 4.0 terms and per-model credits.

LEGO® is a trademark of the LEGO Group, which does not sponsor, authorize, or endorse this project.
