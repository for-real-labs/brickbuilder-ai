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

## License

BrickBuilder is released under the [MIT License](LICENSE). Third-party models, assets and dependencies retain their own licenses and attribution. The [Premium example archive](backend/pip_agent/examples/archive/README.md) carries separate CC BY-SA 4.0 terms and per-model credits.

LEGO® is a trademark of the LEGO Group, which does not sponsor, authorize, or endorse this project.
