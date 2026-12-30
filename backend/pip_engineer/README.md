# Pip Engineer

Experimental local photo-to-Python designer. In local Pip lab, select
**Engineer · Claude Sonnet 5.6** under **Engine & model**. Choose a reference
photo and click **Save & generate**. The run label is local history metadata.
Study photo shows the photo analysis. Render shows the revisions. Select &
export records the outcome, spending and predicted part uptake. The saved
harness excludes the photo. Choose it again when starting a new session.

## Command line

From the backend environment, set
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

The surface audit tests for triangle edges crossing the interior of another
triangle, including on angled assemblies. It does not detect every kind of
containment or prove insertion clearance. The script may be revised even after
passing the checks when the visual comparison reports differences. Each new
candidate must pass independently. The last selected passing file survives
failures and budget exhaustion.

For an isolated object on transparency, the runner also fits the selected
draft to the reference when the budget allows a final comparison. Disable
this with `--no-fit-pivots`. Local search can raise single-stud mounts,
rotate projections, vary matching tapered groups, extend paired side tiles
and substitute a hinged support for a stack of plates. It works on Claude's
placements and their connection graph. Each candidate must pass the workshop
again. Claude reviews both views of the alternatives beside the original.
The report records the choice and the selected folder. The original design
program stays in its revision directory. The selected variant contains a
placement script, parts and regenerated guide.

## Sculpting tools

A script can choose a local frame and build with individual parts or use the
following helpers. Each helper emits regular individual placements into the
same restricted runner. The workshop checks the resulting geometry and joints.

- `vane` and `plume` make tapered surfaces 6, 8, 10 or 12 studs long. The
  optional curved rim plugs a claw into a side stud. The reach extends beyond
  the nominal length. Stagger the mounts of neighboring elements.
- `tilt` makes a single hinge. `bank` uses two hinges to support a wider
  tilted assembly. The returned moving frame lets the designer build as if
  the platform were level. Check clearances on the descending side.
- `bend` bends a stack of round bricks twice and returns an angled end stud.
- `dais` builds an interlocked display floor with rounded corners and returns
  the available stud positions. Reserve anchor locations before adding tiles.

The exact script contract is in [design.py](design.py). These are construction
techniques. There is no Kingfisher model or set-specific layout in the kit.

## Matching the outline

When the first photo isolates a subject on transparency, the report includes
silhouette intersection over union (IoU) for validated drafts. The photo and
front render are centered and scaled uniformly. The comparison measures the
outer shape and holes. It cannot verify the pose in depth, part choices, surface
detail or the assembly method. Camera differences can affect it.

On a validated draft that needs refinement, the runner can try small changes
to vane lengths, matching pivot angles and bent support heights locally. During the design loop it
proposes at most one candidate with a predicted IoU gain above two percentage
points. Checking this candidate consumes one revision. Only an independently
validated candidate can reach Claude for comparison. The comparison still
counts toward the same generation cap.
