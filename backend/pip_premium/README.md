# Pip Premium design engine

Pip Premium uses Claude Opus 5.6 for every model call. New web builds use visual review by default. The designer can inspect set references, organize scripts, construct assemblies and revisit previews. The existing Premium option costs 100 credits per new generation. It retains its account restrictions and refund policy. Edits still use Standard. [The web adapter](generation.py) passes uploaded photos, explicit limits and selected inventories to the studio. It saves ordered LDraw steps and nested assemblies for the viewer, a parts list, a studio preview and a new Standard edit script derived from physical placements. The design workspace is temporary. A private recipe directory can retain verified builder functions separately.

The production [reference archive](../pip_agent/examples/archive/README.md) contains complete sets and their subassemblies. The CLI can use that catalog with `--refine --omr`, or a personal library with `--refine --library DIRECTORY`.

## Run locally

Use a trusted local LDraw installation containing `parts/`, `p/` and `LDConfig.ldr`. Set `ANTHROPIC_API_KEY` in the calling environment. From `backend/` run the following with an unused output directory.

```sh
uv run python -m pip_premium \
  "A mechanical heron fishing beside a rocky stream" \
  --ldraw ~/ldraw --library ~/reference-sets \
  --budget 1.25 --out ~/Desktop/heron-trial
```

- Use `--ref bird path/to/bird.mpd "Articulated bird with a long neck"` for each handpicked reference. This makes the full file available immediately as `refs/bird.mpd`.
- Optional `--library` indexes top-level MPDs and LDRs in a directory for on-demand retrieval. Share only references intended for this session. Set descriptions, selected geometry, script output and renders may be sent to Anthropic.
- The default CLI uses the entire local LDraw parts directory without filtering for availability.
- `events.jsonl` logs tool names, paths, elapsed time and token charges. A saved `draft.mpd` may be incomplete. Only a successful local publish produces the source `model.mpd`, the ordered guide `model.ldr` and `notes.txt`. The CLI then writes a preview, inspection report and parts CSV.

## Visual refinement

The web adapter uses `refine-v2` by default. Set `PIP_PREMIUM_METHOD=single-pass` to restore the earlier web method. Add `--refine` to the local command to reproduce the web method. Premium jobs use `claude-opus-5-6` with a $4.00 default model budget. Local refinement accepts budgets from $0.35. Add `--trial` to specify a larger finite local budget. Estimates include rejected work and exclude rendering and infrastructure.

### Research before construction

```sh
uv run python -m pip_premium \
  "A woodland cottage with a pitched roof and a spreading oak tree" \
  --ldraw ~/ldraw --refine --omr --recipe-library ~/.local/share/pip-builders \
  --budget 4 --out ~/Desktop/cottage-trial
```

1. The observer names up to three features, likely set subjects and part shapes. Pip ranks the local index by set and section, weighting distinctive terms more heavily. A secondary feature can come from a different set.
2. The web catalog and `--omr` can fetch the matching MPD from [LDraw OMR](https://library.ldraw.org/omr). Only indexed filenames on that host are eligible. No prompts, photos, inventory or generated code go to LDraw. Each job uses a short shared download window. Redirects, oversized responses, changes to placement rows, credits or licenses, missing links and network failures fall back to the reviewed local copy. The guest never receives network access. Personal directories stay offline for lookup.
3. Pip expands each selected section and measures contacts across all stocked parts with measurable connectors. Opus selects connected geometry and writes an original Python `build(m, size, color)` function using it. The selection can contain a single part, a joint or a large connected section. Model context, cost, file, expansion and inventory protections still apply.
4. The host runs each size and color combination in a separate confined guest. It checks that the measured geometry survives, resizing changes both extent and part count, and changing color preserves geometry. It checks stock, connectivity, interference and insertion order. The same path must clear both 0.8 and 0.4 mm grids. Pip tries an additional 1×1 plate at an exposed socket or stud to prove a mount, then omits that test plate from the output.
5. The designer sees instructions, a preview, dimensions and the interface. In the guest, `m.component("1", x, y, z, rot=I)` seats the complete assembly at that mount. Complete designs go directly to visual review. An unfinished new function can receive one detail pass, with both versions compared before replacement. The reviewer sees the request, observations and renders of the actual models. It never sees the set pictures or the builder proposal. If engineering fails, freeform design can continue with the remaining funds.

### Private reuse

- Use the same `--recipe-library` directory on future local runs. For the web worker set `PIP_PREMIUM_RECIPE_DIR` to a private persistent filesystem that supports SQLite locking. The server derives a directory per authenticated account. There is no shared or anonymous collection. Jobs with explicit inventory or part limits bypass the private library.
- On a new request, Opus sees short catalog descriptions before any search. It may choose a tested size and a requested color, use the assembly as part of another model, or specialize the saved Python with targeted edits. New colors are checked against the original geometry. A rejected reuse can also be repaired using the visual feedback. Successful edits get a new record. A missing or incompatible record allows normal research.
- Storage is opt-in. The database contains generated Python, measured reference data, credit lines and test results. Treat it as private, including any details of a request reflected in the function. No stored Python is imported by the service. The studio rechecks every instantiation. A function enters the library only when the accepted model retains its complete geometry.
- Local outputs include `research.json` on a search, `builder.json` for a tested function and its source, `recipes.json` for the chosen assembly, `recipe-1.ldr`, and `recipe-1.png`. The final `model.ldr` has ordered instructions. Events distinguish exact geometry retention, edits and partial reference matches. Geometric matching permits rotation, translation and recoloring. A matching common joint can occur by coincidence.

### Removable swords

| Text request | Starting design |
| --- | --- |
| Master sword from Zelda | 885 pieces, 78 cm, crossed green grip, silver blade |
| Master Sword from Zelda with a four-sided grip | 1,008 pieces, 80.88 cm, turquoise wrap, 20 raised diamonds, conical pommel, longer beveled tip |

Both sword lengths exclude the stand. Both piece counts include it. Each sword has a swept guard, three gold triangles on each face and a two-stud mount. The stand repeats the three triangles.

These text-only presets supply the construction parameters directly. They still need the supplier, assembly, clearance and two-view visual checks. After Opus approves a preset, Pip keeps that exact build and skips optional polish. A reference photo, custom request, piece limit or selected inventory bypasses preset selection. The observer can still choose a compatible sword frame for an unrestricted custom request.

### Other builds and revisions

1. Opus identifies the subject, shape, palette, landmarks and display type. Each stage receives the original prompt and any reference photos. Every call uses the same job ledger.
2. The designer builds in the isolated workspace. It can use relief tiles and bearing caps from [details.py](details.py). A straight double-edged sword with a complete compatible profile can start from [a measured frame](blade.py). The profile selects the proportions, fittings, wrap, metal, gem and emblem. Explicit inventories, piece caps and other categories use freeform construction. The supplied inventory takes precedence over the configured supplier catalog.
3. Physical checks run on each proposal. A removable display needs separate plans for the stand and object, two to four vertical retaining studs and a clear upward path. The studio checks plastic overlaps and vertical clearance on both 0.8 mm and 0.4 mm grids. Port detection and the instruction planner keep the standard grid.
4. Opus compares front and reverse renders to the request. Up to two further passes may revise the design. The first approved object or a measured frame anchors subsequent checks. A local edit must retain 75% overlap in color counts and, for objects of ten or more pieces, half the exact colored placements. Both fractions use the larger piece count. A stand cannot mask a replaced object. A marked frame must keep its three triangle tiles on each face and on the stand. If a later candidate fails, the last approved model and its own instructions win. Without an approved model, the job stays unpublished.

The filter can reject a good redesign. It cannot establish subject fidelity on its own. Check the actual render and prototype long spans, pivots and release forces in real bricks. The refined studio lighting in the web adapter changes the presentation of the approved geometry only.

## How the studio works

The studio offers 22 commands. Exact part lookup includes geometric bounds. Descriptive lookup uses word matches and synonyms. Blueprints are searchable MPD sections. Building memory is a short construction reference. The shell tool implements a few text commands without invoking a host shell. Step previews show the first requested pieces in planned insertion order.

Each script starts a fresh interpreter in an isolated temporary directory with a cleared environment and resource limits. The local CLI uses the macOS sandbox. The Linux service starts an isolated bootstrap, restricts the filesystem to a per-run workspace, drops all groups and switches to the dedicated unprivileged script account. A seccomp allowlist blocks networking, subprocesses and execution of other programs. Only a bounded set of validated text files persists between actions. The container tests its isolation and reference library before becoming ready.

The model has the same tools on every turn. It can use the optional `kit.py` transform helpers, write its own helpers or emit plain MPD placements directly. Previews resolve real part triangles and use an orthographic software renderer.

## From a joint to an instruction

1. Call `measure_joints` on the parts in a tricky mount. The studio writes measured locations and axes to `refs/joints.json`. `Model.snap` aligns a socket to a stud and can position a rigid section using a foot piece. Use `try_sections` to test up to 20 named sections totaling at most 1,200 pieces. A trial checks geometry in isolation, with a temporary color for inherited parts.
2. Call `check_model` on the complete draft. The studio checks part and color IDs, poses, job limits, selected inventory, intersections, joints and assembly order. If the geometry needs work, `refs/fit.json` gives zero-based expanded part indices, conflicting pairs, loose groups, possible translations and any unresolved core. Large reports may be summarized. `fit_groups` tries small rigid translations on a copy and writes a new candidate only if it connects more pieces without increasing conflicts. Review the new file and publish that path explicitly.
3. `publish_model` requires a plan for the exact current file. The guide contains physical placements, STEP boundaries and, when necessary, separate FILE sections to build on the bench before mounting them. The web adapter creates a separate placement-only script for later edits.

For example, after measuring `3005,3024`, this script fits a 1×1 plate on a 1×1 brick in the sandbox.

```python
from kit import Model

m = Model()
base = m.add("3005", 4, 0, 0, 0)
m.snap("3024", 15, base)
m.save()
```

[The Premium planner](assembly/) samples raw LDraw triangles at 2 LDU along three axes. It uses the resulting material and cavities plus transformed library primitives to infer stud seats and selected pin, hole, bar and clip contacts. The planner tries removing parts along compatible joint axes, checking for obstructions and preserving a connected remainder. It can remove a small group together or split the model into independently planned assemblies. Reversing a successful sequence yields the steps.

For a large tilted panel, use two spaced studs. After measuring the parts, pass `brace=(second_support, second_foot, stud_index, socket_index)` to `m.snap` along with the first support and foot. It solves the twist from the two parallel pairs. The supports must be in the same parent section, with both feet in the section being mounted. The stud spacing and axial offset must match the sockets. Run the full check to catch any interference elsewhere.

A failed search can list `blockers` in `refs/fit.json` as moving part and obstacle indices. A successful check may include `mount_warnings` for a large module held on one stud or `display_warning` when the estimated center of mass misses the footprint. These are prompts to examine strength and stance.

To print the guide, open Instructions, choose Export, then PDF booklet. The Premium header selects the illustrated layout. A separate build is followed by a numbered attachment step with a preview and the source step range. The optional `0 !BRICKBUILDER APPROACH` vector points outward from the final seat in model space. The printed arrow points inward. Ordinary LDraw readers can ignore this comment.

Sampling can miss thin features or report false conflicts. The bounded search can reject valid designs. It models straight translations and a subset of connectors. It cannot certify clutch strength, balance, hand clearance, flexible or articulated motion, or commercial availability of a part in a given color.

## Cost controls

Single-pass and refined jobs each share a $4.00 default budget across all calls. Every call can request the [Opus 5.6 output maximum of 128,000 tokens](https://platform.claude.com/docs/en/models/opus-5-6/overview) when remaining context and funds allow. That much output costs $2.56 plus input at the configured rates. The agent counts tokens before each request, reserves for the whole context at the 5-minute cache-write rate plus a margin, and limits output using the remaining budget. It uses the standard service tier with automatic retries disabled. When a large transcript would leave too little for another turn, the agent can replace it with the prompt, saved scripts, two fresh views and the current inspection. A final smaller snapshot can omit script text when there is only enough budget for a short response. The original spending limit still applies. Each freeform design stage allows 60 responses. Builder authoring can save Python sections across calls and resume after truncation from the last available lines while funds remain. An unfinished section never enters the permanent library. An unpriced model or failed request stops paid work. Check recorded usage before considering a new run.

Estimated cost uses the configured Opus 5.6 rates per million tokens of $4 input, $5 cache writes, $0.20 cache reads and $20 output. The cap applies to these API estimates and excludes local compute. Verify pricing when changing provider or model. There is no minimum spend.

## Offline tests

```sh
uv run --group dev pytest -q tests/test_pip_premium*.py tests/test_pip_web.py
```
