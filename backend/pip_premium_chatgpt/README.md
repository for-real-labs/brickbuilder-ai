# Pip Premium

Selecting **Generation settings → Premium** uses this engine for both builds and edits. The API records `pip-premium` whether the version is omitted, selected explicitly or sent by an older client as `pip-premium-chatgpt`. Existing builds keep their original records. The internal package name stays the same for the worker, tools and saved studies.

Opus plans the model, constructs it, reviews the geometry and selects a candidate. Text-only requests use the brief and reviewed construction library without web image search. Premium costs 100 credits per build or edit. Pip Premium supports builds and edits from text and up to four reference images. For edits, the adapter adds the current model to the prompt. For a selected parts list, choose Standard or One-by-one subassemblies. Only One-by-one offers the larger-parts switch. The site enforces an optional maximum part count on the result. An unfinished or mechanically ineligible draft fails the job. A successful build returns the checked LDraw steps, an editable placement script and a studio preview. Digital checks cannot verify real clutch strength or manual assembly.

## Brickwith parts and colors

Pip Premium reads the same [Brickwith inventory](../src/data/brickwith_parts.csv) as Pip Standard. The workshop uses the canonical LDraw part ID and color together. A part also needs a supported physical profile to enter a generated build. `BRICKBUILDER_PARTS_CATALOG` selects the same alternative snapshot for both processes.

[Assembly templates](engine/brickwith.py) preserve the footprints expected by existing Lua commands. For instance, three panes and a header form the front windshield. The physical checks, renders, instructions and parts lists use the expanded pieces. The site checks the final model against the supplier catalog again before saving it.

Replay-verified studies require an exact placement fingerprint and assembly replay. [Together by the Water’s Edge](reference/portfolio/reviewed-waters-edge.json) uses the [516-piece Revision 22](../tests/fixtures/waters-edge-r22.ldr). Its 16 sections include measured placements, dimensions and stud locations. Only the complete model has been checked as a standalone assembly. Visual studies preserve the full source reconstruction separately. Pip receives images and advisory descriptions with an explicit assembly disclaimer. Only stocked part and color combinations contribute to searchable inventory.

## Runtime

When `OPENAI_API_KEY` is available, the workshop uses OpenAI embeddings alongside literal and part-number matching. Sonnet expands initial feature descriptions. Opus can select or decline a technique for each requirement. Detailed review findings go directly into search. Keys travel to the job on stdin and never enter the Lua environment or saved request. The [retrieval settings](engine/visual-review.md#independent-reference-and-technique-search) cover local keyword lookup, alternative search modes, compatibility checks and cache lifetime.

Each generation runs in a private process and scratch directory. The worker receives the service key through stdin, reserves at most $2 across all model calls and reports usage through a job-local ledger. Its Lua subprocess uses the shared Pip sandbox account, a clean environment, a restricted Lua 5.4 library and limits on memory, instructions, output, CPU and elapsed time. It can only return construction commands with numeric and short string arguments. Cancellation stops the process group.

The deployment image precompiles the two C++ libraries and verifies they load. Local development needs a C++17 compiler and a current LDraw installation at `LDRAW_DIR`. From the backend directory, run `uv run --group dev pytest tests/test_pip_premium_chatgpt.py`. The [review notes](engine/visual-review.md) describe the unpainted car studies, targeted revisions and candidate selection. Passenger builds with preserved outlines must satisfy their measured tolerances. Coupes can vary the visible panels on the fixed connections.

## Saved generation reviews

The adapter saves `generations.example_selection.visual_review` before disposing of the job directory. This uses the existing JSONB column. No schema migration is needed. The backend stores deduplicated private images in `generation-output/<generation-id>/review/`. Each permanent link opens a page that uses the current session to check ownership. Publishing a model does not publish its review images. The worker never receives a storage key. A failed upload marks the individual view unavailable. It does not trigger a new model call.

The review record includes why the selector chose or declined techniques, separate lookup costs, the rationale for each chosen section, the construction methods executed by the winning program and the scope of visual gains. See [technique discovery and evidence](engine/visual-review.md#independent-reference-and-technique-search) for the index format.

## Construction studies

The [BrickBuilder Fix Model or Add Example skill](../../.agents/skills/brickbuilder-fix-model-or-add-example/SKILL.md) can start with a new reference or a chat revision. It checks for similar records, traces the build’s sections and saves approved examples and lessons. [Usage and approval rules](../../.agents/skills/brickbuilder-fix-model-or-add-example/README.md) cover when the skill can save.

The workshop searches for a body, individual sections and construction techniques separately. For example, a perched bird can use the silhouette of one toucan and the eye assembly of another. A visual critique can change the section match during a revision. The generation review records the study IDs, feature matches and images. Suggestions and verified helper execution are recorded separately.

Premium considers a connection for each target during the existing planning call. Local fitting can add several independent mechanisms and check their combined positions, even without a mount request. It tests functional goals such as closing a cover or completing a revolution. It rejects conflicting additions and preserves the verified draft if replay or export fails. See [assembly fitting](ASSEMBLY_EXPERIMENT.md) for registration, limits, evidence and reproduction.

- [Reviewed studies](reference/portfolio/) contain full placements, selected sections, insertion checks on the complete build, previews and measured examples. The JSON brief names the selected placements and any new techniques. A section can rely on the surrounding model for support.
- Premium loads reviewed archives only. The [archive writer](../scripts/build_pip_portfolio.py) packages the selected model, sections, lessons and source credits. Standard recipes, worked components, imported style examples and legacy OMR excerpts stay out of Premium search. The old coupe programs remain available for saved script replay and offline tests only. The reviewed library also supplies the mount index. Native part placement and construction methods remain available.

Use `.venv/bin/python -m pytest -q tests/test_workshop_portfolio.py tests/test_fix_model_skill.py` from `backend/` with LDraw installed to check retrieval, placement identity, extracted contacts and replay.

## Sources

- The review briefs and archives credit their sources. Part geometry comes from the host's [official parts library](https://library.ldraw.org/documentation/licenses-and-legal/legal-information).
- The compressed search indexes are derived from [Rebrickable inventory and set data](https://rebrickable.com/downloads/). They provide searchable set metadata, image links and optional example set IDs. A missing example set leaves the corresponding export field blank. Brickwith determines availability. No catalog photos, private prompts, customer files or benchmark outputs are distributed here.

## Seated figure drafts

When Premium selects the reviewed Water’s Edge figure and recognizes compatible clothing, pose or equipment, it creates a local CAD study before the first design call. The engine mounts the hip sockets on a four-piece seat and verifies the complete pose. The designer gets the render, measurements and an executable seatedFigure command. It can edit the parameters or draft another construction. Every edited program needs its own assembly check.

From the backend directory with the workshop environment and LDraw library available, run either command to inspect a draft without a provider call.

```sh
python -m pip_premium_chatgpt.engine.figure_draft --prompt "Person waving in a blue jacket with yellow pants and backpack" /tmp/seated-study
python -m pip_premium_chatgpt.engine.figure_draft --run /path/to/saved/run /tmp/replayed-study
```

The first command explicitly uses the seated figure. The second reuses the saved feature selection and photo analysis. Each writes study.json and a verified directory containing the editable Lua program, stepped LDraw model, parts list, offline interactive instructions, previews and assembly reports. The engine replays the exported moves and checks the instruction timeline before including the example. Unsupported poses, disconnected parts, unstable supports or mismatched inventory prevent the study from entering the design call. Digital assembly checks do not test physical clutch strength.

## Editable Premium examples

The Premium workshop can adapt reviewed birds, houses, trees, the fisherman scene and the Medieval Dragon. A named subject, matching selected Premium model or reviewed section parent can suggest a build. This path excludes the Standard archive. The first designer receives a complete editable program and preview only after assembly planning, export and independent replay. It may use the program, change it or design a different model.

From the backend directory with the workshop environment and LDraw library, try a local build without provider calls.

```sh
python -m pip_premium_chatgpt.engine.premium_studies --prompt "Peacock with a teal fan and round yellow spots" /tmp/peacock
python -m pip_premium_chatgpt.engine.premium_studies --prompt "Lakehouse with a green roof and twin chimneys" /tmp/lakehouse
python -m pip_premium_chatgpt.engine.premium_studies --prompt "Short spring maple" /tmp/maple
```

Use `--help` for the allowed example names. Tree outputs use native workshop helpers. The reviewedModel command builds a complete bird or house from a fingerprinted drawing with optional shape and section-color edits. The output includes study.json and a verified folder with the program, step guide, parts, model and assembly checks. The record distinguishes executed helpers and placement edits from associated library lessons. All colors depend on available stock. Physical clutch strength and handling require a real build.

### Composing a different silhouette

Seven more study programs combine sections for a walking pigeon, a uniformed figure, glass and timber houses, a palm, a flowering tree and a snowy conifer. The workshop checks request and photo details within the selected domain. Matching combinations of features can also suggest a program for an unfamiliar name. For example, a peaked cap, badge and uniform can suggest the standing jacket assembly. The designer can replace any section or write a different program.

```sh
python -m pip_premium_chatgpt.engine.premium_studies --prompt "A bigger police officer with one raised arm" /tmp/officer
python -m pip_premium_chatgpt.engine.premium_studies --prompt "One story timber cottage with a chimney" /tmp/cottage
```

The comparison source names a curated reference for scale and inventory. These programs use parameterized helpers and can introduce new joints or mounting arrangements. The source ID alone does not establish placement reuse. Inspect the executed helpers and the final Lua for the actual construction. The study record measures the proposed build. Each subsequent revision records its own dimensions, nonrectangular stock percentage and quantity-limited part ID overlap in validation.json. The comparison is feedback, with no minimum similarity score. LDraw uses 20 units per stud and 8 per plate.

## Construction studies

Pip Premium first searches reviewed examples in workshop strategy G. When the study editor can load a parent, the designer works on that assembly directly. Otherwise a construction study can spend one planning call within the existing budget on features without a matching section. For comparison runs, set `invent=False`. The planner proposes three analogies and searches the catalog. The workshop tests up to 30 candidate parts on a temporary plate and shows the designer the measured mounts, available color samples and gaps to preserve. A retry can reuse the saved study in the same run. Failed planning retains the plate guidance without the proposed techniques.

Inspect `invention.json` for hypotheses and the revision's `invention` record for uptake through `preferPart`. Unsupported mount requests are proposals only. The verification flag describes the draft's normal digital checks. It cannot tell whether the part plays its intended visual role. New arrangements can combine existing workshop primitives, but the planner cannot add new connection physics.

In this mode plain rectangular plates are a last resort for visible shaping. The designer first considers shaped pieces and joints. Reviewers see counts of ordinary plates, tiles and bricks alongside the renders and are asked to mark down visible filler. The counts exclude specialized mounts and round elements. They do not determine eligibility or impose a quota on hidden reinforcement or intentionally flat surfaces.

## Editable Premium examples

1. Follow the [registration guide](../../.agents/skills/brickbuilder-fix-model-or-add-example/references/registration.md) for approval, attribution and physical review. For a new approved whole build, use `python -m scripts.register_workshop_study model.ldr brief.json` from the backend. Keep both `reference/portfolio/reviewed-<slug>.zip` and its matching JSON manifest. Section indices are one-based and tied to the ordered placement hash. Split independently editable surfaces, trim, appendages and mount covers into named sections. The last matching section controls recoloring, replacement and translation where groups overlap.
2. In a fresh backend environment with LDraw installed, run `python -m pip_premium_chatgpt.engine.study_edits <slug>`. Check the digest, section colors and map against the model. A covered site names a candidate removal. Clearance and strength still require testing. If useful sites are absent, document the limitation. Never mark an unverified model as reviewed to enable edits.
3. Check retrieval with a related prompt and an unrelated control. Premium workshop strategy G can select a named source, a matching reviewed model or a source supported by multiple retrieved sections. An explicit slug with spaces works as a control. The seated figure rig has its own loading path. A newly registered drawing needs no new Lua template. When a full editable model is selected, it takes precedence over inferred subjects, photo-specific rigs and independent motion planning. Existing-model edits, visual records and the Standard archive stay outside this automatic route.
4. For an authorized generation test, use a different role, species or feature. Give no part IDs or mounting instructions. Compare the selected render with the source and flag missing features. Check `build-notes.json` for `study_edits` and `study_adaptation` (or the equivalent figure fields). Search results only show what was offered. Confirm actual geometry, source digest, color changes and cost. Replay `final` with `engine.audit.verify`, compare the saved Lua to the LDraw export, and open the guide through its last step. A changed color alone fails the geometry check. Do not register the generated variant automatically.

When a reviewed whole model is selected, `study-base.json` records its ID and ordered fingerprint. Each draft, repair and revision must derive from that source and retain original connections. Compare the selected version's `retained_connections` and `retained_by_section` to see what survived.

The editor derives an inventory of original placement indices, section boundaries and detachable branches from the actual assembly. `studyPrune(parent,child)` removes the child side of a single connection. Loops and cuts removing more than half the model are rejected. At a section with a single interface, the editor can trace a path to a rectangular plate and test an optional extension in its local frame. The entire result still needs assembly replay.

Use `studyLocal(index,part,color,x,y,z,yaw,pitch,roll)` for a part relative to an original placement, even when replacing that part. The frame is always the original pose. All part, color and fit checks still apply. Check `study_adaptation.retained_by_section` for source placements retained before additions. Recolored and repositioned placements count as retained.

### Planning a new silhouette

Give distinguishing shapes and removable assemblies their own sections. Review the attachment points at their boundaries. Keep the supporting structure separate from the feature it holds. Check that removing a group leaves a usable mounting surface or explain which connections must be restored. Test a different subject and compare both side and front views for leftover features of the source.

The designer receives a measured interface map, a sample of upright studs and a ranked parts list. It plans each relevant section during drafting. `studyPlan` can preserve, adapt, redesign or completely replace a section. Replacement removes the old placements. `studyShift` moves a group rigidly, and the designer must bridge the new gaps. For a pose change, use a listed `studyRotate` to move an intact branch around its measured bearings. Each option uses a known alternate connector frame. The complete build still has to pass physical checks and replay. These are static poses and do not prove clearance throughout a motion. A build needs a retained anchor, new geometry or a joint rotation, at most 320 commands after the source and at most 400 new pieces. There is no global retention percentage.

`studyWheel` installs an upright road wheel with bearing post and axle. `studyJoint` installs a pitched hinge or a handle and clips. `studyMount` seats an accessory on a measured host. These options still need clearance and assembly checks in context. Individual pieces use `studyPart`. Check actual part IDs, removed indices and shifts against the declared section plan in the final report. Visual review compares candidates to the original render and the request when the call fits the remaining budget.

### Persistent building agent

Premium uses the persistent building agent by default. Set `PIP_PERSISTENT_AGENT=0` or pass `persistent=false` directly to the worker to use the staged workflow. Both use the same job budget and output validation.

The planner retrieves construction knowledge and loads the selected reviewed assembly. Within the job, one builder keeps the full exchange of commands and results, its Lua workspace and explicit notes. It can inspect reviewed assemblies, look up parts, edit, run the existing sandbox, check replay and connections, and inspect renders from different cameras. A turn ends before a second edit after execution so the agent can react to actual results. There are at most 12 turns and 12 commands per response. The provider's context and spend limits can stop the loop sooner.

`working.lua`, `design-notes.json`, `tool-log.json`, version directories and `studio-result.json` are private job artifacts. Persistence covers the current job only. The model has no shell or arbitrary path access. A finish request nominates a verified version for independent selection. The normal physical checks, assembly replay, source check and export audit remain mandatory. The final pending script is tested once if a limit interrupted an edit. A job without any eligible version fails.

For the owner's illustrated review, request `get_lego_model` with `include_build_notes=true`. Each candidate's zero-based `image_indices` and `tool_indices` point into `images` and `tool_history`. Display its `review` and any `decision` entries alongside those views. The chronological history includes failed calls and actions without a version. An applied fit records a trial, not proof of installation in the selected version. A failed build may have no render. Older jobs can lack the history. The archive omits raw scripts, provider messages and tool output.
