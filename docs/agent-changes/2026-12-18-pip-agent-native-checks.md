# Pip agent uses BrickBuilder’s own LDraw checks

- **Date** 2026-12-18
- **Agent** Pip agent (`pip-agent`)
- **Pull request** [#593](https://github.com/for-real-labs/brickbuilder-ai/pull/593)

## What changed

Pip measures joints, wheels and clearance using BrickBuilder’s LDraw reader. It no longer loads the Nova toolkit, its connector data, guides or example collection. The searchable script library now contains only the Brickwith Vintage Car. The separate catalog of approved vehicles remains available.

The Mustang and two Sián models keep a list of joint pairs recognized by the previous release but missed by the new measurements. Each list is tied to a specific model checksum. A repaint keeps the joint. Moving or replacing either part requires a fresh check. The Mustang also reuses its reviewed installation paths only for matching placements and motions.

New builds store Pip drafts and instructions under Pip filenames. Earlier builds can still read saved files. The retired agent’s source download is gone.

## Why

[PR #405](https://github.com/for-real-labs/brickbuilder-ai/pull/405) introduced separate licensing for incorporated code and data. Removing those dependencies lets BrickBuilder return to MIT for its own code.

## What stayed the same

Pip remains the only All parts agent. Model choices, pricing and build limits are unchanged. Third-party assets retain their credits and terms.

## Results

Local regression tests covered the Vintage Car, Mustang, Sián and truck wheels. Tests also checked that edited parts and changed installation paths cannot reuse the original approvals.

## Not verified

No live AI builds, cost comparisons or physical assemblies were run. Coverage of uncommon Technic connections may differ from the previous release.

## Where it lives

See [connector checks](../../backend/pip_agent/connectors.py), [vehicle joints](../../backend/pip_agent/examples/vehicle_joints.py) and [saved instructions](../../backend/src/requests/buildInstructions.py).
