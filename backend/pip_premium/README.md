# Pip Premium design engine

Pip Premium uses Claude Opus to design LDraw models. Run one conversation per build. The model chooses how to inspect references, organize scripts, construct assemblies and revisit previews. The existing Premium option costs 100 credits per new generation. It retains its account restrictions and refund policy. Edits still use Standard. [The web adapter](generation.py) passes uploaded photos, explicit limits and selected inventories to the studio. It saves expanded LDraw for the viewer, a parts list, a studio preview and a new Standard edit script derived from physical placements. The service discards the guest scripts.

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
- `events.jsonl` logs tool names, paths, elapsed time and token charges. A saved `draft.mpd` may be incomplete. Only a successful local publish produces `model.mpd` and `notes.txt`. The CLI then writes a preview, inspection report and parts CSV.

## How the studio works

The 19 commands approximate publicly visible workflow labels. Exact part lookup includes geometric bounds. Descriptive lookup uses word matches and synonyms. Blueprints are searchable MPD sections. Building memory is a short construction reference. The shell tool implements a few text commands without invoking a host shell. Step previews show a prefix of the expanded part list. Publication hands a model back to the caller.

Each script starts a fresh interpreter in an isolated temporary directory with a cleared environment and resource limits. The local CLI uses the macOS sandbox. The Linux service starts an isolated bootstrap, restricts the filesystem to a per-run workspace, drops all groups and switches to the dedicated unprivileged script account. A seccomp allowlist blocks networking, subprocesses and execution of other programs. Only a bounded set of validated text files persists between actions. The container tests its isolation and reference library before becoming ready.

The model has the same tools on every turn. It can use the optional `kit.py` transform helpers, write its own helpers or emit plain MPD placements directly. Previews resolve real part triangles and use an orthographic software renderer.

## Physical checks

Both `check_model` and `publish_model` run [Standard’s checker](../pip_agent/checks.py) with assembly rules, surface clearance review and the full LDraw library. The [adapter](physical.py) uses the expanded placements and identifies sample problem parts by MPD section, part ID and world coordinates in LDU. The studio reuses the last report for identical file contents within one job. Changing a placement triggers a fresh review.

The `standard` section distinguishes solid collisions from unresolved clearances. These counts may overlap. One unverified connection can leave many pieces without a path to ground. An order can be found even when clearances remain, and Standard can skip planning after earlier errors. The local CLI includes the findings in `report.json`.

The designer is instructed to inspect the draft early enough to revise it. The first full preview of a changed draft can return a compact review with the image. It is skipped when the same draft is checked explicitly in that batch. Unsupported groups include the nearest pair of loose and grounded part origins as a starting point for finding the joint. A blocked assembly order includes example placements in LDraw coordinates.

Physical findings are advisory. A direct publish still runs the checks and may finish before the designer sees their results. There is no extra AI review phase or automatic geometry repair. Unknown parts, non-rigid transforms and explicit web job constraints remain blocking. The checks cannot establish actual clutch, strength, balance or complete collision freedom.

## Cost controls

The designer aims for $0.80 including input, leaving room for physical corrections. $1.50 is the upper target. The agent counts tokens before each request, reserves the input at the five-minute cache-write rate plus a margin and limits output using the remaining budget. A compact checkpoint can replace long history. When the reserve would stop an existing draft short of publication, a default job below target with at most 16,000 input tokens can use one last response of up to 384 output tokens. This can take spending slightly over the target. No further provider calls follow that response.

Use `--budget` for a strict ceiling up to $1.50. Explicit budgets never use the spending exception. The agent uses the standard service tier. A connection failure during token counting gets one retry. Generation requests never retry automatically. An unpriced model or failed request stops the run.

If a response reaches its output limit, all its tool calls are discarded. When the most recent saved draft has already been reviewed and funds remain, a compact checkpoint can give the designer one final decision on that draft. This uses at most 768 output tokens within the budget or 384 under the default spending exception. The maximum stays at 60 responses. Check recorded usage before considering a new run.

Estimated cost uses the configured Opus 5.6 rates per million tokens of $4 input, $5 cache writes, $0.20 cache reads and $20 output. The budget applies to these API estimates and excludes local compute. Verify pricing when changing provider or model. There is no minimum spend.

## Offline tests

```sh
uv run --group dev pytest -q tests/test_pip_premium.py
```
