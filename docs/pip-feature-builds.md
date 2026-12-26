# Feature research for one-by-one Premium builds

This is an opt-in worker experiment. Leave the switch unset for the existing pipeline. The client, access checks, credits, Premium model, default version and editing route stay the same.

## Isolated worker setup

Use the normal Premium image, installed supplier library and sandbox. Configure an isolated worker with these environment variables before sending a request.

| Setting | Meaning |
| --- | --- |
| `PIP_ONE_BY_ONE_FEATURES=1` | Only affects new Premium requests with `premium_version=pip-one-by-one-subassemblies` |
| `PIP_FEATURE_LEDGER_DIR` | Absolute path to an existing private persistent directory supporting SQLite locks |
| `PIP_FEATURE_WORKER_USD_PER_SECOND` | Finite positive all-in worker rate for elapsed time, including rendering, validation and instructions |
| `PIP_FEATURE_DELIVERY_USD` | Finite nonnegative allowance per attempted delivery for remaining costs, including storage and egress |

Use measured rates and keep the same ledger across process restarts. A missing rate stops a flagged build before inference. The raw database includes generated descriptions, local studies and error details. Restrict access and retention like other private generation records. Use a single storage and locking domain per job. Independent ephemeral replicas cannot account for each other's retries. A distributed rollout needs shared locking, pricing reconciliation and measured worker rates first.

Each logical job has a $1.50 model ceiling across retries and a $1.89 estimated total ceiling. The planner, designers and reviewers share this budget. The worker reserves $0.05 from the total for export work before model calls. Model spend uses returned token counts and the rates in `pip_premium/agent.py`. Count auxiliary costs exactly once. A job can incur more elapsed time after its last budget check. Reconcile estimates with invoices, including canceled work and unsuccessful uploads, before reporting release economics.

On a retry the same generation ID retains prior spend. Concurrent jobs with that ID, delivered jobs, interruptions and unknown provider charges cannot automatically restart. Confirm the old process has stopped and reconcile missing charges against the provider and storage records before any manual recovery. Preserve the audit trail. Disabling the flag restores the normal route for new requests. Drain the existing queue before moving a worker between arms.

## How a build proceeds

1. The observer reads the original brief and optional photos. It identifies landmarks, exclusions and up to six separate construction questions. The local index searches the packaged archive by section, shape, component inventory, attachment evidence and scale. It can use techniques from unrelated sets. The original brief supplies subject categories when an observation only describes a local feature. For a shape requested in multiple fields, the index also looks up actual part occurrences in nested assemblies.
2. The planner sees up to five numbered thumbnails per question in a single image of at most 81,000 pixels. The selected references retain the larger previews for the builders. It proposes a connected core, up to seven more unique modules, mounts and at most 40 physical units. A separate review compares three projections of the proposed boxes to the original brief. One revised plan is possible.
3. Each isolated builder receives up to two selected construction studies, the plan, remaining inventory per physical copy and measured joints. Editable suggestions are limited to identity redirects and corresponding stocked colors. Source poses, approximate archive transforms and possible connection sites are evidence only. The worker retains the selected set credits in the ordered guide.
4. The host applies the transforms from the original unit. Only known counterparts and symmetric elements may be reflected. Every individual and cumulative build must pass physical checks. The parent and any required stud must actually engage. Subassembly approval sees the original request, shared design rules, later section names and current geometry. The reviewer has no archive imagery.
5. The worker replays the serialized instructions, including nested builds from empty and each subsequent mount. It checks the printed approaches, contacts, dual-resolution collisions, support, stock and agreement of poses and lots with the flat export. A blocked press can trigger bounded rescheduling of independent pieces. For a bench build of up to 12 parts, the worker can also try different starting pieces. It explores at most 384 distinct prefixes across the guide. The revised guide must pass replay again.
6. A final review uses four angles and the original target, without donor imagery. One targeted revision is shared between access and visual repairs. Recheck all unchanged later mounts and the resulting guide. A missing approval, unresolved failure or exhausted budget prevents publication. The existing failed-draft path stays separate.

To limit output truncation, this variant uses medium reasoning effort for the initial brief, silhouette and module approvals, low for the layout, section scripts and a possible continuation, and high for the final review. A layout reply can use up to 6,000 tokens within the existing reserve. After a truncated layout, the one format retry drops only donor images and keeps numbered captions, customer photos and stock guidance. After a schema error the planner receives a bounded excerpt of its invalid draft and the field errors. A truncated script still requires a complete continuation. Planning prioritizes the subject and limits incidental scenery. These settings need a live comparison under equal budgets.

Before translating a disconnected detail, the host tests whether it already fits the planned parent. It may separate a proposal into at most eight connected units in the original poses. Each must engage the specified parent, pass a solo check and insert into the growing model along any prescribed approach. Each copy repeats the same partition and must also reach its transformed target. This path excludes foundations, detachable displays, conflicting parts and plans exceeding 40 physical units. Each unit has its own mount in the exported build sequence. Failure on any unit discards the trial.

If the isolated original has detached details without sufficient parent contacts, the host can try one local correction before spending a repair turn. It considers up to three loose groups of at most six pieces each, at most twelve pieces total and at most half the size of the largest group. Every group needs a unique best connector alignment among the validator's proposals within one plate of movement. Equally well supported alternatives block the trial even when farther away. The host never adjusts a mounted copy or a previous section independently. It repeats all geometry, mount and visual checks. A private `section_N.registration.json` records any applied XYZ offsets in LDraw units by zero-based placement index beside the original section script. The editable export and guide use the checked poses. A later revision gets the previous offsets as feedback and must pass independently.

The flagged grid plans each rectangular plate, brick or tile fill locally. It minimizes interior seam length across straight cuts and retains the original layout if it uses fewer pieces. `bond` checks candidate two-layer bases for a connected overlap graph and scores them by piece count. For a limited inventory, the builder tracks earlier main-group placements, divides the remaining quantity among copies and counts aliases against the same balance. If the preferred fill exhausts a lot, a search can try up to 1,024 states along each of the two grid axes. It rules out a branch when the remaining shapes that can still fit would cover too little area, counting shared stock once. This can miss feasible alternatives. Rectangles above 1,024 cells or 64 studs on either axis use the streaming grid for oversized regions. Bases without a connected candidate fall back to offset courses. All generated geometry still needs independent inventory, connection and assembly checks.

The one-stud press screen, sampled center of mass, floor contact and large single-stud warnings are engineering approximations. Clutch strength, torque, handling, assembly with human fingers and real-world tipping still require physical builds. The browser creates the PDF on demand. The backend verifies its serialized source and reads back the exact parts CSV before uploading it, including the fallback for lots without supplier SKUs. The viewer and PDF export need separate end-to-end checks.

## Offline tests and blind evaluation

Run from `backend/` with the normal development dependencies and the CI parts setup. Use a private results directory outside the source tree. The experiment script never calls a model.

```sh
uv run --group dev pytest -q tests/test_pip_feature*.py tests/test_pip_premium*.py tests/test_pip_subassemblies.py tests/test_pip_web.py
uv run python -m scripts.pip_feature_study retrieve "$RESULTS/search" --kit "$KIT"
# Inspect the two views and the measured interface in each JSON file.
# Fill in the independent review columns in search-review.csv.
uv run python -m scripts.pip_feature_study review "$RESULTS/search"
uv run python -m scripts.pip_feature_study blind "$RESULTS/pairs" --kit "$KIT"
# Keep private-key.csv with the coordinator. Complete jobs.csv and ratings.csv.
uv run python -m scripts.pip_feature_study score "$RESULTS/pairs" --kit "$KIT"
uv run python -m scripts.pip_feature_study ledger "$PIP_FEATURE_LEDGER_DIR/jobs.sqlite3"
```

`KIT` points to a private evaluation kit with briefs, feature queries and the blank two-arm job log. Use new directories for each search and blind draw. The search input consists of the original prompt and feature query. Review each distinct hit for relevant geometry, understandable mounting and plausible scale. Record reasons for both successes and failures. A pass requires two useful sections among the first five. Check query generation from the prompt separately.

Keep private exports, historical comparisons, judging notes, pair assignments and review data out of the generation workspace and the searchable archive. Only pass the original prompt, input constraints and original user photo to each arm. Pin the catalog, parts library, budget, time, views and lighting. Count every assigned attempt. Include failures and retries in costs, and leave unknown costs empty. Test the application viewer, PDF and parts export before recording a verified delivery.

Three independent reviewers score randomized pairs from 1 to 5 for finish and likeness (40%), meaningful complexity (30%) and part choice (30%). Report ties, double failures, disagreements, per-axis mean differences and subject-clustered uncertainty. The historical rival is a fixed saved output. Reusing it does not create independent samples.

Before release, require an independent retrieval assessment, blind comparisons across all planned runs, no invalid publications, at least 95% verified delivery, measured total variable cost below $2 per verified delivery and physical builds of three challenging examples. A small pilot or a development-set score alone cannot establish those outcomes.
