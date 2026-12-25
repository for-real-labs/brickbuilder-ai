# Pip Premium design engine

Pip Premium uses Claude Opus 5.6 for every model call. New web builds use visual review by default. The designer can inspect set references, organize scripts, construct assemblies and revisit previews. The existing Premium option costs 100 credits per new generation. It retains its account restrictions and refund policy. Edits still use Standard. [The web adapter](generation.py) passes uploaded photos, explicit limits and selected inventories to the studio. It saves ordered LDraw steps and nested assemblies for the viewer, a parts list, a studio preview and a new Standard edit script derived from physical placements. The service discards the guest scripts.

The production [reference archive](../pip_agent/examples/archive/README.md) contains complete sets and their subassemblies. The local CLI uses the operator's supplied sets.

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

The web adapter uses `refine-v2` by default. Set `PIP_PREMIUM_METHOD=single-pass` to restore the earlier web method. Add `--refine` to the local command to reproduce the web method. Refined runs use `claude-opus-5-6` and have a $2.00 cap. The local refinement budget accepts $0.35 through $2.00. Single-pass jobs retain the $1.50 cap. Estimates include rejected work and exclude rendering and infrastructure.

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

The single-pass ceiling is $1.50. The refined method shares $2.00 across all stages. The agent counts tokens before each request, reserves for the whole context at the 5-minute cache-write rate plus a margin, and limits output using the remaining budget. It uses the standard service tier with automatic retries disabled. When a large transcript would leave too little for another turn, the agent can replace it with the prompt, saved scripts, two fresh views and the current inspection. A final smaller snapshot can omit script text when there is only enough budget for a short response. The original spending limit still applies. The maximum is 60 responses. A truncated response, unpriced model or failed request stops the run. Check recorded usage before considering a new run.

Estimated cost uses the configured Opus 5.6 rates per million tokens of $4 input, $5 cache writes, $0.20 cache reads and $20 output. The cap applies to these API estimates and excludes local compute. Verify pricing when changing provider or model. There is no minimum spend.

## Offline tests

```sh
uv run --group dev pytest -q tests/test_pip_premium*.py tests/test_pip_web.py
```
