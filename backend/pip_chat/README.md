# pip-chat

An independent macOS experiment for designing original LDraw models with Claude Opus. Run one conversation per build. The model chooses how to inspect references, organize scripts, construct assemblies and revisit previews. Existing Pip agents, the web app, billing and production jobs are unchanged.

## Run locally

Use a trusted local LDraw installation containing `parts/`, `p/` and `LDConfig.ldr`. Set `ANTHROPIC_API_KEY` in the calling environment. From `backend/` run the following with an unused output directory.

```sh
uv run --with anthropic==2.25.0 python -m pip_chat \
  "A mechanical heron fishing beside a rocky stream" \
  --ldraw ~/ldraw --library ~/reference-sets \
  --budget 1.25 --out ~/Desktop/heron-trial
```

- Use `--ref bird path/to/bird.mpd "Articulated bird with a long neck"` for each handpicked reference. This makes the full file available immediately as `refs/bird.mpd`.
- Optional `--library` indexes top-level MPDs and LDRs in a directory for on-demand retrieval. Share only references intended for this session. Set descriptions, selected geometry, script output and renders may be sent to Anthropic.
- The part source is the complete local LDraw parts directory. No shop inventory or available-color filter is applied.
- `events.jsonl` logs tool names, paths, elapsed time and token charges. A saved `draft.mpd` may be incomplete. Only a successful local publish produces `model.mpd` and `notes.txt`. The CLI then writes a preview, inspection report and parts CSV.

## How the experiment works

The 19 commands approximate publicly visible workflow labels. Exact part lookup includes geometric bounds. Descriptive lookup uses word matches and synonyms. Blueprints are searchable MPD sections. Building memory is a short construction reference. The shell tool implements a few text commands without invoking a host shell. Step previews show a prefix of the expanded part list. Publication is a local export.

A fresh isolated Python interpreter runs each script with the standard library, a disposable directory, cleared environment, a macOS sandbox profile and resource limits. Only approved text files persist across actions. This prototype depends on macOS sandbox support and fails closed on other platforms. It has not been hardened for running an untrusted multi-user service.

The model has the same tools on every turn. It can use the optional `kit.py` transform helpers, write its own helpers or emit plain MPD placements directly. Previews resolve real part triangles and use an orthographic software renderer. Inspection checks referenced IDs and rigid transforms, then flags duplicate placements, isolated bounds and intersections between simple rectangular bodies. These warnings cannot establish actual clutch, stability, complete collision freedom or availability in the chosen colors.

## Cost controls

The ceiling defaults to $1.50 and can only be lowered. The agent counts tokens before each request, reserves for the whole context at the 5-minute cache-write rate plus a margin, and limits output using the remaining budget. It uses the standard service tier with automatic retries disabled. When a large transcript would leave too little for another turn, the agent can replace it with the prompt, saved scripts, two fresh views and the current inspection. A final smaller snapshot can omit script text when there is only enough budget for a short response. The original spending limit still applies. The maximum is 60 responses. A truncated response, unpriced model or failed request stops the run. Check recorded usage before considering a new run.

Estimated cost uses the configured Opus 5.6 rates per million tokens of $4 input, $5 cache writes, $0.20 cache reads and $20 output. The cap applies to these API estimates and excludes local compute. Verify pricing when changing provider or model. There is no minimum spend.

## Offline tests

```sh
uv run --group dev pytest -q tests/test_pip_chat.py
```
