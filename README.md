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

## Fix Model and Update Learnings

In Codex, say **“fix model”** and share a BrickBuilder generation link or ID, an LDraw file, a local run or a screenshot. For example, “Fix model. The hood has a step above the headlights. Keep the wheel arches.” You can also select `$fix-model-and-update-learnings` directly.

The [skill](.agents/skills/fix-model-and-update-learnings/SKILL.md) keeps each revision separate, shows comparable angles and checks parts, connections and assembly order. For an accessible generation it requests the owner's stored build notes from BrickBuilder and checks what Pip considered, chose and actually used. If notes are unavailable it works from the model and identifies inferred details. Before each edit it looks up relevant sections and techniques in Pip and revisits what worked in earlier revisions. It tracks which ideas it used, adapted or rejected and why. Screenshots can guide a critique. An exact build check needs the model file or a generation that Codex can access.

| What you say | What Codex does |
| --- | --- |
| “Looks good except for the roof.” | Revises the model and shows it again. |
| “Looks good.” | Lists what it would add and asks whether to update learnings. Nothing is saved to Pip yet. |
| “Looks good, update learnings.” | Saves the approved revision and its reusable lessons. “Add learnings” and “add example” also work after approval. A yes to the specific proposal confirms it. |

**“It’s good, add as example”** saves the whole approved build and its useful sections, parts, techniques and lessons. Codex tracks successful fixes as you iterate. It extracts the sections and their connections, checks the pieces against the exported geometry and tests whether Pip can find the new knowledge. If a proven design needs a different fit, the skill can test both versions privately and save the approved alternative with its own name, a link to the original and a rule for when to use it. Pip ranks them independently and can reconsider a close alternative during visual review. You can narrow the request to one section or just the example. Changes to the model need fresh approval. Codex summarizes the examples, sections and techniques it added or reused, reports verification results and says where the changes are available. The [Pip Premium library](backend/pip_premium_chatgpt/README.md#construction-studies) supplies these records to future searches after deployment. The default Premium engine uses this library for new builds and edits.

Codex discovers the skill in this checkout. To use it across projects, run the following once from the repository root in a stable checkout.

```sh
mkdir -p "$HOME/.agents/skills"
skill=fix-model-and-update-learnings
dest="$HOME/.agents/skills/$skill"
if [ ! -e "$dest" ] && [ ! -L "$dest" ]; then
  ln -s "$PWD/.agents/skills/$skill" "$dest"
fi
```

The link follows local edits and Git updates in that checkout. Open a new Codex chat and check the skills menu for **Fix Model and Update Learnings**. If discovery is stale, restart Codex. Maintainers update this section whenever the skill, its scripts, metadata or registration guide changes.

## License

BrickBuilder is released under the [MIT License](LICENSE). Third-party models, assets and dependencies retain their own licenses and attribution. The [Premium example archive](backend/pip_agent/examples/archive/README.md) carries separate CC BY-SA 4.0 terms and per-model credits.

LEGO® is a trademark of the LEGO Group, which does not sponsor, authorize, or endorse this project.
