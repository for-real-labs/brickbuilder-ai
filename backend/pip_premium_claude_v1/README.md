# Pip Premium: Claude version 1

`pip-premium-claude-v1` is a separate build engine offered as a Pip Premium version. It was developed and
judged outside this repository, in an experiment that compared its models with real LEGO sets, and is kept here
as it was saved. Only the administrator account is offered it; the choice appears in Generation settings under
**Pip Premium version**.

## What it does

A prompt (and optional reference photos) becomes a buildable LDraw model:

1. A short art director's brief sets the subject's proportions and defining features.
2. The model writes a construction script. Large bodies are drawn as outlines and turned into bricks by the
   engine; details are placed by hand on real connection points.
3. Each draft is run in an isolated process, checked for collisions, loose parts and stability, drawn from six
   sides, and scored by an independent reviewer. The model repairs the draft until the review passes or the
   budget is used.
4. The best draft is made buildable, split into steps and returned.

`generation.build` gives the job the same three things every Premium build stores: the LDraw model, the
placement script the editor reopens it with, and the studio preview.

## Layout

| Path | Purpose |
| --- | --- |
| `generation.py` | The adapter a generation job calls. Starts the worker, relays progress and usage. |
| `worker.py` | One build in a process of its own. Receives the job, including the API key, on a pipe. |
| `runtime.py` | Places the engine's files in Pip's cache and sets up script isolation. |
| `warm.py` | Measures parts ahead of the scripts that name them, since a script cannot write the cache. |
| `brickforge/` | The engine. |
| `data/` | Connection-point library, parts index and palette text (see Third-party data). |
| `render/` | The page that draws a model for review, with the three.js files it loads. |

## Limits of this version

- Approved on one subject: a large display car of about 650 parts. Other subjects and sizes run, but are
  untested.
- Builds and edits use a prompt and optional photos. For edits, the adapter adds the current model to the prompt. It refuses a selected parts list and "Use larger parts".
- A build spends at most $2.00 on model calls and normally $1.30 to $1.75, and takes about nine minutes.
- Without a maximum part count it builds to a 900-part budget. A maximum is honoured, and budgets above 1,500
  parts are capped there.
- The first build after a deployment is slower, because the measured-parts cache starts empty. The worker
  measures the parts the engine's own tables name (about four minutes on three processors) while the first
  model calls are in flight.
- The site's viewer steps through the model's own `0 STEP` lines. The engine's booklet writer
  (`brickforge/instructions.py`) needs `reportlab`, which this service does not install, and is switched off.

## Safety

Construction scripts are written by a model, so they are treated as untrusted:

- A script must pass a syntax allow-list before it runs: no imports beyond `math`, `random`, `itertools`,
  `functools` and `collections`, no names or attributes that reach interpreter internals.
- It runs in a child process with an empty environment, in a directory of its own. On a server the child runs
  under the shared script account (`PIP_SANDBOX_USER`), refuses to start under any other account, lowers its
  own limits, and gives up the network, running programs and starting processes before it reads the script.
  On a Mac the child runs under `sandbox-exec`.
- A script gets 300 seconds of processor time, 4 GiB of memory and 64 MiB per file. It can write to its own
  directory and to the machine's shared temporary directory, as Standard Pip's scripts can, and to nothing
  else: the parts cache and this package are read-only to it.
- Before any paid model call, the worker builds one brick through this whole path. If the isolation cannot be
  applied on the host, the build stops there.
- What the child returns is checked field by field before the service uses it.
- The worker runs at low priority and asks to be the first process stopped if the machine runs out of memory,
  so a build cannot take the API down with it. Measuring a part holds a bounded number of surface samples at
  a time: about half a gigabyte for the largest plates.
- The worker sees a short list of environment variables and none of the service's secrets. The API key reaches
  it on a pipe and reaches nothing it starts. The engine never reads a key from a file or from the environment.

## Third-party data

| File | Source | Licence |
| --- | --- | --- |
| `data/ldcad-shadow.zip` | [LDCad Shadow Library](https://github.com/RolandMelkert/LDCadShadowLibrary) by Roland Melkert and contributors: the `.dat` files under `parts/` and `p/`, unchanged, with its `LICENSE.md` and `README.md` | CC BY-SA 4.0 |
| `brickforge/shadow_extra/` | Connection points for two parts the library above does not cover, written for this engine in the same format | This repository's licence |
| `data/rebrickable_index.json.gz` | How often each part and colour appears in sets, summed from the [Rebrickable](https://rebrickable.com/downloads/) database files | Rebrickable's terms for its downloads |
| `render/three/` | [three.js](https://threejs.org) 0.188.0: the module build and three add-ons | MIT (`render/three/LICENSE`) |

Part geometry comes from the LDraw library the service already installs.

## Running it locally

`LDRAW_DIR` must point at a complete LDraw library. On a Mac the review pictures are drawn by the installed
Google Chrome; set `BRICKFORGE_BROWSER=bundled` to use the browser Playwright installs instead.
