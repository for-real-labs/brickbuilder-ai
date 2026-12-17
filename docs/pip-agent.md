# Pip building agent

Pip turns a brief and optional reference photos into a build made from the BrickBuilder parts catalog. It writes a build script, checks the physical placements, and produces LDraw geometry, building instructions, and a parts list. The engine lives in [`backend/pip_agent`](../backend/pip_agent/).

## Running it

Use **All parts** on the website or in the local app. GPT-6.2 Sol is the default. The local app and allowlisted accounts can choose GPT-6.2 Astra, Claude Opus 5.5, Claude Sonnet 5.5, or Claude Fable 5.2 in **Generation settings**. These are models that run Pip.

To build from the command line, install the backend dependencies and the LDraw parts library. Set `OPENAI_API_KEY` for GPT models or `ANTHROPIC_API_KEY` for Claude models.

```sh
cd backend
python -m pip_agent build "A red fishing boat" --out ./boat-build
python -m pip_agent edit ./boat-build "Change the roof to dark red"
```

Use `python -m pip_agent build --help` for model, size, and budget options. The `script` subcommand checks and renders a build script without a model call.

## On the website

The website and the BrickBuilder connector start and edit builds through [`pipModelCall`](../backend/src/requests/pipModelCall.py). Pip can edit the saved geometry of completed models from the previous All parts agents. Published instructions for earlier revisions are read from their saved artifacts.

Pip uses [building helpers](pip-helpers.md) and [worked recipes](../backend/pip_agent/recipes/README.md) for common assemblies. The [public README](../README.md#examples) links to actual saved builds.

## Example builds

Pip can look up finished reference builds before it starts. Use the checkbox in Generation settings,
`use_examples` in an API request, or `--examples` from the command line.

1. The request is matched against a plain-English description of every example
   (`pip_agent/examples/retrieval.py`). A keyword search shortlists up to 300 descriptions
   that share words with the request, and [Jev](https://docs.typesafe.ai/models), a semantic
   reranker, scores how well each matches. This is how the Nova toolkit finds its references.
2. The best five that fit are added to the end of the prompt, at most two from one set, up
   to 40,000 characters (about 11,000 tokens). A whole model shows proportions and colors; a
   submodel, such as a bogie or a roof, shows how one piece is built.

Jev is a paid service reached through the `jev-rerank` command (installed in the API image)
and needs `TYPESAFE_API_KEY`. One search costs about half a cent ($0.042 per million input
tokens) and takes about five seconds; the cost is charged to the build and listed with its
model calls. When the command, the key or the service is missing, the keyword ranking is used
alone and the build's record says so (`settings.example_search` in `session.json`). A search
never stops a build.

The examples are in `backend/pip_agent/examples/library/`, one script per example and
`index.jsonl` with the descriptions:

- **Official sets** from the [LDraw Official Model Repository](https://library.ldraw.org/omr),
  each model and each described submodel on its own, with the descriptions written for the
  annotated copies in ldraw-nova.
- **The example atlases** of ldraw-nova: buildings, vehicles, spaceships and mechanisms.

An example keeps the parts its set uses, whether or not BrickBuilder stocks them, and only its
minifigures are left out. Examples are references, not builds Pip may copy: many use joints Pip's
checks cannot follow (clips, hinges, Technic parts that were not measured, parts set at an angle),
and those are marked in the prompt as using joints its report cannot verify. The prompt says the
build itself may use catalog parts only and is held to every check. `index.jsonl` records which
examples also pass the checks (`checked`). Technic models are included. Sections of fewer than 3
pieces and models of more than 1,200 pieces are left out, the first as too small to teach
anything and the second because they would not fit a prompt; a large model's sections are kept.
Files licensed for non-commercial use only are never used.

`backend/scripts/build_pip_examples.py --source <checkout>` rebuilds the library from a
local checkout of the annotated models. `NOTICE.md` and `SOURCES.md` in the folder give the
licences and credit every file, and each script repeats its own credit in its first lines.
`tests/test_pip_examples.py` checks the credits of every script and builds a spread of the
examples with the real parts under the publication rules.

## How a build works

1. The model receives the request, the reference photo, a frozen system prompt and
   a parts sheet generated from the catalog: the most widely stocked parts in each
   category and every available color.
2. It writes a **build script**. The script is the model's source of truth; every
   change to the model is a change to the script.
3. Each `write_script` or `edit_script` call runs the script, then returns a
   **build report**: part count, size, overlapping parts, unattached parts,
   unavailable part/color pairs and an estimated parts cost.
4. It calls `render` to look at the build from any side, or zoomed on a region.
5. `finish` publishes. The harness refuses it while the report has errors or the
   current revision has not been rendered.

If a run hits its step or budget limit first, the last error-free revision is saved
as a **draft** rather than lost. A model refusal ends the run without publishing.

### Tools

`search_parts`, `inspect_part`, `view_parts`, `write_script`, `edit_script`,
`read_script`, `render`, `finish`. There is no shell, no file access and no network
tool.

`inspect_part` answers from measured geometry rather than from memory: footprint,
height, a height map that shows which way a slope faces, stud positions and
available colors.

### The build script

Scripts use a stud grid: `x` to the right and `z` to the back in studs, `y` up in
plates. A placement names the min corner of the part's footprint and the height of
its base. The kit works out the LDraw origin and matrix.

```python
module("walls")
door = rect(5, 0, 7, 1)
for course in range(5):
    cells = ring(0, 0, 12, 8) - (door if course < 4 else set())
    fill(cells, 1 + 3 * course, "Sand_Blue")          # bonded brick courses
frame = place("60592", "White", 2, 4, 0)              # a window
inset("60601", "Trans_Clear", frame)                  # its glass
row("3039", "Dark_Bluish_Grey", 0, 16, 0, 6, facing="front")   # a course of roof slopes
```

`fill` packs cells with the largest available bricks, plates or tiles in that color
and staggers seams between layers so walls bond and ring corners interlock.
`facing` aims a slope's low edge without the model reasoning about rotation
matrices. The full list is in `SYSTEM` in `backend/pip_agent/prompts.py`; the v2
methods add the helpers, whose descriptions are generated from
`backend/pip_agent/helpers`.

The steps above describe the thorough method. In the lean method steps 3 and 4 are
one: `build` and `patch` return the report and pictures together.

## What a session contains

```
session.json      frozen system prompt and tool list, settings, usage, status
transcript.json   the append-only conversation (pictures are file references)
reference.jpg     bounded, re-encoded copy of the customer's picture
build.py          current script;  scripts/NNN.py holds every revision
model.ldr         current build;   report.json holds its checks
renders/          every picture the model looked at
published/001/    model.ldr, build.py, bom.csv, report.json, preview.png, four views
rejected/         only when no revision passed: model.ldr, parts.csv, verification.json, README.txt
```

The transcript is never edited. A model's reasoning is valid only against the exact
system prompt, tool list and history that produced it, so a session keeps its own
copy of the prompt and tools and only ever appends. This also keeps the provider's
prompt cache warm from one step to the next.

A lean session keeps the same files. Its transcript is a record of each round and is
never sent back to the model; what carries over is in `session.json` under `lean`:
the brief, the model's note, looked-up part facts and the latest pictures.

## What the checks prove

The report covers part availability and quantity limits, overlapping parts,
stud-to-part connections, parts that float, and separate free-standing assemblies.
Part shapes are sampled from library geometry in half-stud columns, so slopes,
inverted slopes, arches and panels are checked against their real profile.

In the v2 methods the automatic repair runs first and the checks then judge the
repaired build, so a repair cannot make an invalid model pass.

In the first-version methods the report does not cover clips, bars, hinges, balance, or
whether a hand can reach a part, and parts on rotations that are not multiples of 90
degrees are not overlap-checked. Reports say this, and every report carries
`physical_validity: not_proven`.

### Publication rules

Pip checks physical connections and assembly order before publishing. These checks began as
Nova's publication checks and are part of Pip's own code: nothing is loaded from
`backend/nova-service`, and the two can change apart.

| Rule | What it refuses | Code |
|---|---|---|
| Solid plastic | Two plain bricks, plates or tiles in the same place at any rotation, and anything that cuts into a seat back, dish rim, curved tile or side stud. `allow_overlap` does not excuse it. | `material.py`, `solids.py` |
| Duplicate placements | The same part at the same position and rotation, across colors and modules. | `assembly.py` |
| Measured joints | Nothing: these are found, not refused. A connector of one part seated in a connector of another counts as attached without `connect()`, and the space the two share is not called an overlap: a Technic pin or axle in a hole, a bar in a clip or a hollow stud, hinge halves, a wheel on its pin or axle, a tyre on its rim, a pane or door in its frame. | `connectors.py`, `fits.py` |
| Fit | A tyre on a rim of another size and a pane in a frame it was not made for, however well it is centred (`[fit]`). | `connectors.py` |
| Technic seating | A pin that is not centred in its holes, an axle that does not reach through a hole, two parts in one hole (`[technic]`). An axle with no stop at both ends and a single pin that leaves a pivot are warnings. | `toolkit/technic.py`, `toolkit/technic_review.py` |
| Vehicles | A tyre off the ground the others stand on and bodywork below the tyres: errors when the request is a car, truck or other wheeled vehicle, warnings otherwise (`[vehicle]`). Warnings: a part inside the space a tyre turns in (measured on the part's real surface), an axle that is not a mirrored pair, and a plane or boat that is not a mirror image left to right. The kind of vehicle is read from the request's words. | `vehicle.py`, `toolkit/vehicle_review.py` |
| Declared joints | A `connect()` between parts that do not touch, between parts whose seats do not fit, or a Technic pin or axle that is in none of the other part's holes. | `joints.py` |
| One model | Free-standing pieces. They were a warning; a model needs one building order. | `assembly.py` |
| Building order | A model that cannot be built one piece at a time: each piece must attach to what is already built, must not be closed in first, and must go onto an axle before parts sit on both sides of its place. | `sequence.py` |

A build that passes gets its instructions from the planner: the pieces on the ground first,
then upward, in steps of at most five connected pieces. A piece that hangs under its support is
shown as built together with it (`0 !BRICKBUILDER BUILD_TOGETHER`, which the instruction viewer
already reads). `step()` and `module()` only suggest where steps break.

Joints are measured from connector data first. `backend/pip_agent/data/shadow/` is Pip's own
copy of the LDCad shadow library, which names the connectors of about 4,600 parts: studs, clips
and bars, pins and axles with their holes, hinge fingers, and the seats of tyres, panes and
doors with the groups that say which fits which. `connectors.py` reads it with the
[pyldraw3](https://github.com/hbmartin/pyldraw3) library. For 51 Technic parts the holes and
grips were measured by hand (`toolkit/data/technic-parts.json`); those are used instead, and
each is tied to the geometry they were measured on. A part a later release of the parts library
redraws is still recognised when its outline (within 0.6 LDU) and its holes match what was
recorded in `toolkit/data/technic-sizes.json`; otherwise its checks are off and the report says
how many parts that is. `Kit.inset()` puts a
pane or door on the seat the data gives (`data/shadow/seats.json`).

Only seats prove a misfit: a tyre whose rim is not the size of any rim it is sold on, a pane
whose group is not the frame's. A pin or bar beside a hole it could fit is left to the other
checks. Where the data knows nothing about a part, `fits.py` still measures the joint from the
part's shape, as before: a peg and a hole of the same radius on one line.

The code in `toolkit/` was copied from the Nova toolkit and is licensed AGPL-3.0; the connector
data is CC BY-SA 4.0. See the [README](../README.md#license). Pip imports nothing from the Nova
service or its toolkit, and a test keeps it that way.

A declared joint needs measured support to carry the next piece in a plan. For example, the
trolley wheel's spindle fits the clip in its holder, and a wheel can rest on the road. A
frame whose seat cannot be measured may need an alternate attachment. The checks leave
strength, balance and hand clearance to physical testing.

When no revision passes, the last build is kept in `rejected/` with its failed checks, and the
website offers it as an unverified draft.

## Safety

A build script is code the model wrote from a customer's request, so it is treated as
untrusted. Three barriers stand between it and the rest of the system.

- **A restricted dialect.** Imports other than `math` and `random`, classes,
  underscore and frame attributes, `str.format`, and builtins that reach files or the
  interpreter are rejected before execution.
- **A separate process** with a scrubbed environment (no API keys), an empty working
  directory, and limits it places on itself before it reads the script: CPU time,
  memory, file size, open files and process count, plus a wall-clock timeout.
- **A separate operating-system account.** On a server the process runs as an
  unprivileged account that owns nothing. It can read the parts library and the shape
  cache and cannot read the API's environment or write
  anywhere the API trusts. The API image creates this account (`pip-sandbox`) and
  names it in `PIP_SANDBOX_USER`.

The third barrier fails closed. Root never runs a script itself; if the named account
is missing or the process cannot switch to it, no script runs. The API checks each
result came from that account and discards it otherwise. On the website Pip answers
"temporarily unavailable" unless scripts run under a separate account; only an offline
local checkout, whose one user is the developer, may run them as the caller. From the
command line on your own machine, scripts run as you.

The worker shares the API container’s CPU, memory and network. Its process limits bound resource use.

- **Spending is capped per run.** Before each call the remaining budget must cover
  the whole context at the highest input rate; the rest bounds output tokens.
  Unknown models and missing usage fail closed.
- **Reference pictures** are re-encoded, which drops EXIF such as GPS position.
  They are sent to the model provider, as with the other generation modes.
- **API keys** are read from the environment, sent only to their own provider, and
  never written to a session, a log or an error message.
- Supplier prices and SKUs never reach the model: it sees only which part/color
  pairs exist.

## Tests

```sh
cd backend
uv run --group dev pytest tests/test_pip_agent_*.py tests/test_pip_assembly.py tests/test_pip_helpers*.py tests/test_pip_web.py
```

The real-part tests use the official LDraw library, also installed by the physical regression job. The website's model settings are tested in `frontend/tests/landing-page.test.tsx`.
