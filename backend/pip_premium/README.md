# Pip Premium design engine

Pip Premium uses Claude Opus to design LDraw models. Run one conversation per build. The model chooses how to inspect references, organize scripts, construct assemblies and revisit previews. The existing Premium option costs 100 credits per new generation. It retains its account restrictions and refund policy. Edits still use Standard. [The web adapter](generation.py) passes uploaded photos, explicit limits and selected inventories to the studio. It saves checked, step-by-step LDraw for the viewer, a parts list, a studio preview and a new Standard edit script derived from physical placements. The service discards the guest scripts.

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
- The part source is the complete local LDraw parts directory. No shop inventory or available-color filter is applied.
- `events.jsonl` logs tool names, paths, elapsed time and token charges. A saved `draft.mpd` may be incomplete. Only a successful local publish produces `model.mpd` and `notes.txt`. The CLI also saves the checked building order in `model.ldr` and writes a preview, inspection report and parts CSV.

## How the studio works

The 20 tools include `find_parts` with optional measured studs, ports and frame offsets. The workspace kit can align a rotated section by its pivot with `m.mount` or seat a known insert with `m.frame`. Test up to 24 small joint variants or modules at once with `test_assemblies` (500 expanded pieces total). These isolated checks assume red for unresolved inherited colors and do not certify the complete build or its inventory. Descriptive lookup uses word matches and synonyms. Blueprints are searchable MPD sections. Building memory is a short construction reference. The shell tool implements a few text commands without invoking a host shell. Step previews use the most recently checked order for an unchanged passing draft and file order otherwise. Publication hands a model back to the caller.

Each script starts a fresh interpreter in an isolated temporary directory with a cleared environment and resource limits. The local CLI uses the macOS sandbox. The Linux service starts an isolated bootstrap, restricts the filesystem to a per-run workspace, drops all groups and switches to the dedicated unprivileged script account. A seccomp allowlist blocks networking, subprocesses and execution of other programs. Only a bounded set of validated text files persists between actions. The container tests its isolation and reference library before becoming ready.

The model has the same tools on every turn. It can use the optional `kit.py` transform helpers, write its own helpers or emit plain MPD placements directly. Previews resolve real part triangles and use an orthographic software renderer. Inspection checks referenced IDs and rigid transforms, then flags duplicate placements, isolated bounds and intersections between simple rectangular bodies. Both `check_model` and `publish_model` run the assembly checker on the sanitized placements. The checker requires measured connections, an assembly plan and a successful replay of the exported steps. The studio reports failing sections and world coordinates for repairs. When available, `refs/construction.json` indexes the failed draft’s placements, contacts, conflicts, loose groups and blocked pieces for scripted repairs. Only the exact draft that passed can reuse its checked steps. These checks cannot establish strength, stability, complete collision freedom or availability in the chosen colors.

## Cost controls

The ceiling defaults to $1.50 and can only be lowered. The agent counts tokens before each request, reserves for the whole context at the 5-minute cache-write rate plus a margin, and limits output using the remaining budget. It uses the standard service tier with automatic retries disabled. When a large transcript would leave too little for another turn, the agent can replace it with the prompt, saved scripts, two fresh views and the current inspection. A final smaller snapshot can omit script text when there is only enough budget for a short response. The original spending limit still applies. The maximum is 60 responses. A truncated response, unpriced model or failed request stops the run. Check recorded usage before considering a new run.

Estimated cost uses the configured Opus 5.6 rates per million tokens of $4 input, $5 cache writes, $0.20 cache reads and $20 output. The cap applies to these API estimates and excludes local compute. Verify pricing when changing provider or model. There is no minimum spend.

## Offline tests

```sh
uv run --group dev pytest -q tests/test_pip_premium.py
```
