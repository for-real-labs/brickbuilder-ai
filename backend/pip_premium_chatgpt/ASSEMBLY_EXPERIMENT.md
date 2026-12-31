# Cross-subject assembly fitting

Premium uses the existing planner call and $2 generation ceiling. The fitting and replay passes make no model calls.

## Plan and identify sections

The target plan may include a construction method and physical reason per feature. The engine also searches stock and compares connection families across subjects. The designer remains free to draw a different solution. Use separate, descriptive `section("...")` labels for each rigid payload and its trim. Keep the host in its own group. `section("fixed: ...")` protects a section from automatic refitting. The same labels can group individual `studyPart` additions. A name helps match intent. It never grants a connection.

Strategy G checks editable, replayed examples automatically in each worker. Approved recipes come from the job snapshot. Visual examples, pending discoveries and stale fingerprints cannot authorize a mechanism. Existing catalog mounts can supply a measured adapter between a stud, pin, axle, bar, wheel or accessory. New connector families still need physical profiles. For offline inspection, a private index can also be built manually.

## Build a private index

Run from the backend with the LDraw geometry available. Use an isolated job folder with no existing experiments.

```sh
export PIP_STUDWORK_JOB="$(mktemp -d)"
python -m pip_premium_chatgpt.engine.assemblies "$PIP_STUDWORK_JOB/assembly-library.json"
```

Only a workshop using this directory reads this file. Rebuild a manual index when its sources change. It searches the same editable sources as the Premium study editor. A visual-only record cannot provide a mechanical assembly.

The extractor cuts joint edges, collects connected payloads with their bearings, and tries several depths. It also checks small groups of terminal details on a common carrier. Each indexed candidate must pass assembly replay on a support fixture. The key contains a source identifier and a digest of the relative placements. Replaying a program resolves that key against the actual geometry. A stale key fails closed.

## Fit a complete load

The solver searches exposed studs and sockets near the original joint. It tries quarter turns, nearby offsets, one-plate risers, compatible donor bearings, alternate connectors and side-stud panels. A graft can bridge supported studs with a plate or use shorter measured subassemblies. A failed socket edit can move the whole payload onto its stem or replace the pair with a bracket and turntable. The planner never rescales molded parts.

Automatic refitting is bounded to 28 attempts, four accepted mounts and 160 pieces per load on cores of up to 1,200 pieces. Dedicated checks cover locking and tilt hinges, clip handles, ball stems and turntables. The stored terminal `fitSection` calls rebuild from the verified core and current donor digest. The fitter requires exact drawing replay and checks earlier successful motions again before accepting a change. The final LDraw file carries BrickBuilder directions, approach vectors and markers for prebuilt units. The separate HTML guide follows all bench operations.

## Read the result

* `opportunities.json` contains one hypothesis per target with parts and candidate sources. `section-fitting.json` records decisions on actual sections, accepted placements, connections and tested travel. These also appear in build notes. `verified` on a motion means the graph has no rigid bypass and the entire moving branch passed clearance and a second assembly replay with the same connections. Indices are zero-based in construction order. The reported travel is a tested displacement in degrees, never a maximum range.
* Up to ten branches are reported. Checks use conservative half-degree swept bounds against stationary pieces, excluding each bearing's own mating surfaces. A positive `mesh_sampled_pairs` means some pairs needed discrete triangle checks at intervals no larger than half a degree. For compound mounts, only measured alternative frames with a common rotation axis qualify. Poses are checked separately. Simultaneous movement, holding torque, real clutch strength and flexible deformation remain untested. A static fit may still be a valid model.
* `assembly-candidates.json` is private review material. Only approved, restored recipes from the job snapshot can become shared discoveries. The assembly index cannot grant approval.

* `assembly-options.json` records what was offered. Retrieval ranks feature words, connection types and section labels across subjects. The engine also works backwards from stock accessories through measured adapters and receivers.
* `graft(key,x,z,y,color,turn)` requests an assembly on a verified core. Position uses the first socket, in studs along X and Z and plates above the ground. Color 16 preserves stock colors. Four quarter turns and nearby mounting sites can be tested. The optional last argument accepts `shorter`, `longer`, `mirror` or `swap:<part>` for compatible variants. Extension uses a longer connected branch captured from the same source. Mirroring is limited to known handed pairs and symmetric rectangles. Swaps require matching receiver chains.
* `assembly_transfers` in build notes records actual installations, source indices, fitted geometry and failed requests. The verified core survives failed mounting attempts. Tested alternative angles refer to the attached branch at discrete positions. A hinge in the parts list alone does not establish which section it moves.

## Check a requested payload

For a selected build that already installed tilt bearings and flagged its missing mechanical connection, try a separate proposal with the following commands.

```sh
run="$PIP_STUDWORK_JOB/runs/$RUN_ID"
python -m pip_premium_chatgpt.engine.assembly_payload "$run" "$run/pose-review"
python -m pip_premium_chatgpt.engine.assemblies "$run/candidates.json" --review "$run/final"
```

The first command resolves a compatible 3937 and 3938 reference from the offered list. It identifies the named load, separates rigid props and unsupported side-facing details, aligns bottom sockets with paired leaf studs, checks that every path from the moving group to the core crosses a bearing, and audits two positions. Inspect removed sections in each `transfer.json`. There is no claim of continuous motion, strength, or full closure. This diagnostic never changes the selected result.

The second command saves candidate subassemblies privately for review. It does not publish new learnings. Approved whole models go through the usual verified registration workflow. A new connector type still needs a measured physical definition.


## Repeat the geometry checks

From the backend directory with the project LDraw library configured, run the following tests. The saved Lua source and the corresponding approved snapshot are needed to reconstruct a donor-backed design.

```sh
uv run --group dev pytest -q tests/test_workshop_section_fitting.py tests/test_workshop_assemblies.py
```

Use `repair.construct(source)`, `section_fitting.moves(draft)` and `audit.verify(final_directory)` in a fresh backend process. Review the section names, poses, actual motion and guide alongside the source. Distinguish a changed design from a new measurement on existing geometry.
