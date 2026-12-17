<p align="center">
  <img src="frontend/public/pets/pip.webp" alt="Pip, the BrickBuilder building buddy" width="160" />
</p>

# BrickBuilder AI: A LEGO® Building AI Agent and Web Application

**Pip** is an AI agent that takes text and image prompts and generates a buildable LEGO® set. BrickBuilder uses an LLM to design the model, checks the build, and gives you a 3D preview, building instructions, a parts list, and downloadable LDraw files. You can ask for changes and keep building from the result.

## Examples

- [Lakehouse](https://brickbuilder.ai/?id=ae910b6e-6854-49a8-978b-1a50ec737eff&exact=1) · 478 pieces
- [Tiger](https://brickbuilder.ai/?id=126a7995-3bfe-4744-8008-c9eb39d386f5) · 1,989 pieces
- [Red 1967 Ford Mustang Convertible](https://brickbuilder.ai/?id=84167665-0dc7-4088-a76f-96007dc98373&exact=1) · 1,326 pieces

## Run locally

Install **Node.js 18+**, **Python 3.10+**, and **Git**.

```bash
npm install
npm start
```

`npm install` downloads the official LDraw parts library to `~/ldraw` if needed. To use a different library folder, set `LDRAW_DIR`. Open the local URL printed by the frontend server. The app saves models on your computer and runs without a BrickBuilder account by default. If Pip needs an OpenAI project key, the app prompts you to save one locally in `backend/.env`. You can also set `OPENAI_API_KEY` in that file yourself and then restart the app. Describe a model and press **Create** to build with Pip on GPT-6.2 Sol. To choose another building agent or Pip model, open **Generation settings**. The local app offers the full selection without signing in. GPT models use an OpenAI API key and Claude models use an Anthropic API key. Text-only chat requests also use Jev or OpenAI for message routing.

The setup prompt also accepts an optional Jev API key. Jev helps Pip find more relevant build examples. Pip uses keyword search when you skip it. Add or change your keys in **Generation settings**, or set `TYPESAFE_API_KEY` in `backend/.env` for Jev. [Get an OpenAI key](https://platform.openai.com/api-keys) · [Get a Jev key](https://console.typesafe.ai/api-keys)

See the [backend setup guide](backend/README.md) for local API details. For explicit Nova testing, see the [Nova setup guide](docs/nova-agent-builder.md).

## License

BrickBuilder is open source. Different parts of it carry different licences:

| What | Licence |
|---|---|
| Everything not listed below: the website, the iOS app, the API and the building agents | [MIT](LICENSE), Copyright (c) 2026 Jake Johnson |
| `backend/fable_agent/toolkit/`: connector, Technic and vehicle review code copied from [ldraw-nova](https://github.com/anteloc/ldraw-nova) by Carlos Antelo and contributors | [AGPL-3.0](LICENSE-AGPL-3.0); see its [NOTICE](backend/fable_agent/toolkit/NOTICE.md) |
| The data folders under "Third-party data" | CC BY-SA 4.0 |

**The backend as a whole is offered under AGPL-3.0.** It runs the AGPL-3.0 code above and uses the
[pyldraw3](https://github.com/hbmartin/pyldraw3) library (GPL-3.0-or-later), so when you run it, or a modified
version of it, as a service, you must offer your users its source under AGPL-3.0, as BrickBuilder does: the service at
brickbuilder.ai is built from the `main` branch of this repository. Commercial use is allowed. The MIT files stay
MIT: you may reuse any of them on their own under MIT.

The optional Nova agent runs as its own service, built from two pinned forks whose source is public:
[jjohnson5253/ldraw-nova](https://github.com/jjohnson5253/ldraw-nova) (AGPL-3.0 code, CC BY-SA 4.0 material) and
[jjohnson5253/ldraw-nova-docker](https://github.com/jjohnson5253/ldraw-nova-docker). The exact commits are in
[`backend/setup_nova.cjs`](backend/setup_nova.cjs).

### Third-party data

These folders hold material adapted from other projects. Each has the licence text, a `NOTICE.md` that names the
authors, the source and what was changed, and a list of its files. They are licensed CC BY-SA 4.0, and nothing in
this repository restricts reusing them under that licence. Everything else stays under the licences above.

| Folder | What it is |
|---|---|
| `backend/fable_agent/data/shadow/` | The LDCad shadow library: connector data for LEGO parts, and a seat table derived from it |
| `backend/fable_agent/examples/library/` | Example build scripts converted from official-set models of the LDraw Official Model Repository and from ldraw-nova's example atlases |
| `backend/fable_agent/guides/` | Building guides adapted from ldraw-nova's agent guides |

LEGO® is a trademark of the LEGO Group, which does not sponsor, authorize, or endorse this project.
