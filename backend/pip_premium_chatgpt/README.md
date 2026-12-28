# Pip Premium ChatGPT

The signed-in administrator can choose **Pip Premium ChatGPT** under **Generation settings → Premium → Pip Premium version**. The version identifier is `pip-premium-chatgpt`. The name identifies the saved Studwork experiment. Its model calls use Anthropic Opus for planning, construction, visual refinement and candidate selection. Sonnet can extract a short public search query for a text-only request. It uses the normal Premium credit policy.

This snapshot supports builds and edits from text and up to four reference images. For edits, the adapter adds the current model to the prompt. Selected inventories and the separate larger-parts switch are unavailable. The site enforces an optional maximum part count on the result. An unfinished or mechanically ineligible draft fails the job. A successful build returns the checked LDraw steps, an editable placement script and a studio preview. Digital checks cannot verify real clutch strength or manual assembly.

## Runtime

When `OPENAI_API_KEY` is available, the workshop uses OpenAI embeddings alongside literal and part-number matching. Sonnet expands initial feature descriptions. Opus can select or decline a technique for each requirement. Detailed review findings go directly into search. Keys travel to the job on stdin and never enter the Lua environment or saved request. The [retrieval settings](engine/visual-review.md#independent-reference-and-technique-search) cover local keyword lookup, alternative search modes, compatibility checks and cache lifetime.

Each generation runs in a private process and scratch directory. The worker receives the service key through stdin, reserves at most $2 across all model calls and reports usage through a job-local ledger. Its Lua subprocess uses the shared Pip sandbox account, a clean environment, a restricted Lua 5.4 library and limits on memory, instructions, output, CPU and elapsed time. It can only return construction commands with numeric and short string arguments. Cancellation stops the process group.

The deployment image precompiles the two C++ libraries and verifies they load. Local development needs a C++17 compiler and a current LDraw installation at `LDRAW_DIR`. From the backend directory, run `uv run --group dev pytest tests/test_pip_premium_chatgpt.py`. The [review notes](engine/visual-review.md) describe the unpainted car studies, targeted revisions and candidate selection. Passenger builds with preserved outlines must satisfy their measured tolerances. Coupes can vary the visible panels on the fixed connections.

## Saved generation reviews

The adapter saves `generations.example_selection.visual_review` before disposing of the job directory. This uses the existing JSONB column. No schema migration is needed. The backend stores deduplicated private images in `generation-output/<generation-id>/review/`. Each permanent link opens a page that uses the current session to check ownership. Publishing a model does not publish its review images. The worker never receives a storage key. A failed upload marks the individual view unavailable. It does not trigger a new model call.

The review record includes why the selector chose or declined techniques, separate lookup costs, the rationale for each chosen section, the construction methods executed by the winning program and the scope of visual gains. See [technique discovery and evidence](engine/visual-review.md#independent-reference-and-technique-search) for the index format.

## Sources

- The [OMR index](reference/index.json) and [section index](reference/studies.json) identify the source model, author, section and licence for each derived placement record and preview. The excerpts and renders use the attributed [LDraw Official Model Repository](https://library.ldraw.org/omr) models under [CC BY 2.0](https://creativecommons.org/licenses/by/2.0/). Part geometry comes from the host's [official parts library](https://library.ldraw.org/documentation/licenses-and-legal/legal-information).
- The compressed search indexes are derived from [Rebrickable inventory and set data](https://rebrickable.com/downloads/). They record observed colors and example set IDs for the 219 supported designs, searchable set metadata and image links. No catalog photos, private prompts, customer files or benchmark outputs are distributed here.
