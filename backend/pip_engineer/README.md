# Pip Engineer

Experimental local photo-to-Python designer. From the backend environment, set
`ANTHROPIC_API_KEY` in the parent process and point `LDRAW_DIR` at an unpacked
official parts library. Use a fresh private job directory per generation.

```sh
export PIP_STUDWORK_JOB="$(mktemp -d)"
python -m pip_engineer reference.png --budget 0.99
```

Additional positional photos should show the same set. The maximum permitted budget is
$1.99 in Claude API calls, including analysis, design, edits and comparison. Compute and
parts are excluded. The workshop reserves estimated input with a margin and the entire
allowed output before streaming. A lost response retains the reservation. When a call
cannot fit, inspect the report instead of restarting in a fresh job as a retry.

Sonnet studies the photos. The same model receives the photos, that study and dimensions from
individual part meshes. Its Python script runs in Pip's restricted subprocess. Use a
separate unprivileged sandbox account or container on shared machines. Never run a
generated script directly. Every revision starts from the script, discards any claimed
connections, checks the actual placements and renders two views. Sonnet can edit ranges
of the source after seeing errors and renders.

Inspect `runs/engineer/report.json` and the numbered revision folders. A draft is
diagnostic. Only a verified instruction export gets a root `model.ldr`. The visual
comparison is an estimate. Inspect the renders as well. The upload checker uses an
open palette. It cannot guarantee retail color availability, balance, clutch strength
or that a hidden connection matches the original design.
