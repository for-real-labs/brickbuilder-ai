# Pip agent · Restore the 1967 Mustang hardtop

Pip can again select the dark-blue 1,381-piece Brickwith hardtop for compatible classic Mustang requests. The model is the catalog-converted donor from PR #505. The other experiment cars and the original LEGO Mustang stay excluded from retrieval.

Sol selects the roof cuts and paint using the donor geometry. Pip keeps the plate and a supporting bracket under the rear body when the requested cut removes nearby trim. A later request to remove sections can pick up the actual exported Mustang, including the body color and the parts already removed. See the [rear support regression](2026-12-07-pip-agent-convertible-body-supports.md).

## Release verification

The restored donor matches the verified source MPD byte for byte. Fresh Sol runs selected the hardtop by its ordinary name and created two convertibles. Pip then loaded the saved blue export to remove its rear seat and raised hood scoop. Each exported model passed the Brickwith SKU check and replayed its authored assembly sequence.

| Model | Pieces | Part/color lots | Instruction steps | Checked motions | Metered USD |
|---|---:|---:|---:|---:|---:|
| Dark-blue source | 1381 | 338 | 1463 | 1481 | 0 |
| Red convertible | 1326 | 325 | 1407 | 1425 | 0.0348670 |
| Blue convertible with white stripes | 1326 | 325 | 1407 | 1425 | 0.0344995 |
| Blue convertible after rear-seat and hood-scoop removal | 1287 | 316 | 1366 | 1384 | 0.0097695 |

Each report had zero errors and eight advisory Technic findings. Two concern axle end stops and six describe shafts rotating in round bearings. Verification covered digital assembly and the catalog mappings. Physical assembly was outside this test.
