# Cross-subject assembly experiment

The normal Premium cap stays at $2. Budget-only trials used a separate checkout with a local cap override. No higher spending limit is included in this change.

## Build a private index

Run from the backend with the LDraw geometry available. Use an isolated job folder with no existing experiments.

```sh
export PIP_STUDWORK_JOB="$(mktemp -d)"
python -m pip_premium_chatgpt.engine.assemblies "$PIP_STUDWORK_JOB/assembly-library.json"
```

Only a workshop run using this directory gets the extra assembly suggestions. Rebuild the index after registering or updating a verified example. It searches the same editable sources as the Premium study editor. A visual-only record cannot provide a mechanical assembly.

The extractor cuts joint edges, collects connected payloads with their bearings, and tries several depths. It also checks small groups of terminal details on a common carrier. Each indexed candidate must pass assembly replay on a support fixture. The key contains a source identifier and a digest of the relative placements. Replaying a program resolves that key against the actual geometry. A stale key fails closed.

## Read the result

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
