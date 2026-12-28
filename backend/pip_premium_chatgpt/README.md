# Pip Premium ChatGPT

The signed-in administrator can choose **Pip Premium ChatGPT** under **Generation settings → Premium → Pip Premium version**. The version identifier is `pip-premium-chatgpt`. The name identifies the saved Studwork experiment. Its model calls use Anthropic Opus for planning, construction and visual refinement, and Sonnet for selection. It uses the normal Premium credit policy.

This snapshot supports builds and edits from text and up to four reference images. For edits, the adapter adds the current model to the prompt. Selected inventories and the separate larger-parts switch are unavailable. The site enforces an optional maximum part count on the result. An unfinished or mechanically ineligible draft fails the job. A successful build returns the checked LDraw steps, an editable placement script and a studio preview. Digital checks cannot verify real clutch strength or manual assembly.

## Runtime

Each generation runs in a private process and scratch directory. The worker receives the service key through stdin, reserves at most $2 across all model calls and reports usage through a job-local ledger. Its Lua subprocess uses the shared Pip sandbox account, a clean environment, a restricted Lua 5.4 library and limits on memory, instructions, output, CPU and elapsed time. It can only return construction commands with numeric and short string arguments. Cancellation stops the process group.

The deployment image precompiles the two C++ libraries and verifies they load. Local development needs a C++17 compiler and a current LDraw installation at `LDRAW_DIR`. From the backend directory, run `uv run --group dev pytest tests/test_pip_premium_chatgpt.py`. The [review notes](engine/visual-review.md) describe the unpainted car studies, targeted revisions and candidate selection. The car study recommends a starting layout. A finished build can still drift from its outline.

## Sources

- The [OMR index](reference/index.json) and [section index](reference/studies.json) identify the source model, author, section and licence for each derived placement record and preview. The excerpts and renders use the attributed [LDraw Official Model Repository](https://library.ldraw.org/omr) models under [CC BY 2.0](https://creativecommons.org/licenses/by/2.0/). Part geometry comes from the host's [official parts library](https://library.ldraw.org/documentation/licenses-and-legal/legal-information).
- The compressed search indexes are derived from [Rebrickable inventory and set data](https://rebrickable.com/downloads/). They record observed colors and example set IDs for the 215 supported designs, searchable set metadata and image links. No catalog photos, private prompts, customer files or benchmark outputs are distributed here.
