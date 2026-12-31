# Premium assembly fitting

The usual $2 generation ceiling includes retries and selection. The planner uses the existing feature call. Fitting, replay and pose checks are local. The default workshop reads the checked-in mount index and the job's approved snapshot. No extra service or approval screen is needed.

## Register or refresh verified geometry

The reviewed study registration CLI refreshes `data/mounts.json`. After editing a car program or removing an example, rebuild from the backend with LDraw available.

```sh
export PIP_STUDWORK_JOB="$(mktemp -d)"
python -m pip_premium_chatgpt.engine.assemblies "$PIP_STUDWORK_JOB/catalog.json" --publish-index
python -m pytest -q tests/test_workshop_motion_fit.py tests/test_workshop_assemblies.py
```

The publishing switch builds only from editable car programs and replay-verified portfolio records. A visual study can supply design guidance but cannot become an executable assembly. Leave generated proposals in the existing private admin review flow. Only approved recipes enter a job snapshot. The normal registration path does not publish individual job recipes.

## What is automatic

1. Score the requested physical behavior for every feature. Include fixed construction where it serves the design. Rank assemblies by connector family and feature terms across subjects. Show a small shared shortlist plus compatible stock ideas. Keep searching for whole examples, sections and techniques separately.
2. For a requested graft try native socket locations, alternative sizes, sideways stud frames and intermediate brackets. Matched wheel recipes include a bearing, axle or pin, retainers where required, rim and tyre. They use the existing wheel fit and insertion rules.
3. After selection, preserve the existing tilt fitting pass. Inspect actual connected sections and the supported loads behind them. Look for a real stud interface without a rigid path around the proposed joint. Test independent sections and matched pairs in priority order. A successful explicit payload can be followed by up to six automatic placements. Try at most 48 configurations per build and 13 per load. This limits compute and visible changes. A candidate load needs at least four pieces and two seats and cannot exceed half the build or 240 pieces. New mounts can use tilt hinges, locking hinges, clip pairs, socket joints or turntables. The solver can slide a seat, turn it, add a spacer or keep the load rigid. It never requires independent standing.
4. Require both end configurations to pass physical checks and insertion replay. Check intermediate positions at most five degrees apart. For the motion report try conservative swept boxes first. The report budgets eight alternate pose attempts for existing joints and reserves checks for newly fitted groups. Sampled clearance can miss contact between samples. A connection without measured travel proves no range. Different joints can interfere in untested combined poses. These are digital checks. They do not prove clutch strength, durability or manual assembly.
5. Rebuild selected placements from the saved Lua commands and compare the entire drawing before export. A rejected change retains the original. New connectors still require measured geometry and a supported connection rule. There is no general inverse kinematics or free-form axle routing.

The extractor cuts joint edges, collects connected payloads with their bearings, and tries several depths. It also checks small groups of terminal details on a common carrier. Each indexed candidate must pass assembly replay on a support fixture. The key contains a source identifier and a digest of the relative placements. Replaying a program resolves that key against the actual geometry. A stale key fails closed.

## Functional goals and multiple mechanisms

The feature pass specifies close, revolve, lift, fold, travel or none. Older studies can infer goals from feature and action words. The prompt asks the designer to plan the end states first. The local solver can veto an added mechanism that misses its assigned goal. A preexisting or unsupported function can remain unverified even on a physically valid export. The functional report is separate from physical validity.

- A level cover needs a verified neutral hinge pose, socket coverage on the front and side contact rails, a second open pose and clearance along the sampled path. For an explicit tilt payload with a rectangular tiled rim, the fitter can preserve the crown above a dense horizontal seam, rebuild a lower frame sized to the rim and contents, and test it again. This repair currently requires aligned 3937/3938 bearings in the supported orientation. No general door flushness solver is available.
- A turntable revolution uses four rechecked quarter turns with mesh samples every five degrees. This tests rotation relative to the model. It does not simulate driving on the ground.
- Lift and fold use geometric proxies. Lift requires at least one stud of vertical travel of the average part origin. Fold checks for a compact pose within two studs of stationary pieces and at least one stud of reach change. The reach check uses part origins. Neither proves a load capacity or real-world function.
- For a proposed addition and up to three independent measured motions total, test all combinations of their two end states and sweep each motion with the others at each endpoint. Larger groups use pairwise checks. A rejected addition leaves the preceding verified groups intact. Matching pairs are installed together. Simultaneous movement at arbitrary intermediate angles remains untested.
- Build notes record the initial hinge transfer in `payload_fit`. Read `section_fits.cover` for the final repaired payload, `combinations` for joint tests and `functional_goals` for passed, failed or unverified evidence. An unmatched section or unsupported solver cannot establish success.

## Read the result

* `section-plan.json` distinguishes candidate keys from the shortlist. `section-fits.json` records input sections, basic pieces, trials, installed assemblies, angles and evidence. Both appear in build notes. A retrieved lesson or comment alone cannot verify its use.
* `seatSection` records the verified root and placement option on a generated draft. Replay requires the same underlying source geometry and option order. Preserve exported LDraw and instructions with the build.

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

The second command saves candidate subassemblies privately for review. It does not publish new learnings. Approved models go through the usual verified registration workflow before rebuilding the index. A new connector type still needs a measured physical definition.
