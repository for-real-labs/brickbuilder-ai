# Complete vehicle examples

Pip looks up full vehicles by name, year and piece limit. Each registered MPD contains the geometry Sol receives for the edit.

| Registered example | Model | Source | Placements |
| --- | --- | --- | ---: |
| 10265-1-brickwith | Dark-blue 1967 Ford Mustang hardtop | BrickBuilder adaptation of Ulrich Röder’s 10265-1 | 1,381 |
| 42115-1-brickwith | Lamborghini Sián FKP 37 | BrickBuilder adaptation of Jens Brühl’s 42115-1 | 2,572 |
| 10252-1 | Volkswagen Beetle | LDraw OMR by Roland Dahl [RolandD] | 1,166 |

## Approved Brickwith cars

The [car catalog](catalog-cars.json) registers 15 additional vehicles with their set numbers, search names, piece counts and original LDraw references. Their MPDs preserve the approved parts, colors and positions. Each measured accessory mount in [car-fittings.json](car-fittings.json) refers to a placement in the exact MPD revision identified by its checksum.

## Mustang hardtop

The registered Mustang includes the roof, rear quarter panels, two smoke-tinted rear-window pieces, windshield, seats and stripe. Each physical placement has a Brickwith catalog SKU for its mold and color. Its MPD contains the complete instructions, including the roof bench and the steering installation sequence.

The companion workshop index assigns the MPD’s physical placements to editable sections and identifies the grille support and hood stripe edges. Its checksum binds those indices to the exact file. Pip reads directions, motions and bench membership from the MPD. Sol chooses the removals and paint from the request. Pip resolves the requested colors, checks the resulting geometry and replays the edited model’s own instructions.

The historical LEGO donor is preserved in the test fixtures. The registered hardtop is adapted from the LDraw OMR model by Ulrich Röder and BrickBuilder’s earlier supplier and assembly repairs. Its MPD includes attribution and licensing.

## Lamborghini Sián display model

The 2,572-piece car retains the OMR bonnet and fairings, all four wheel arches, the roof, seats, lights, mirrors, and rear fins in their original positions. Stocked Technic fairings fill gaps where Brickwith lacks the original mold. The fixed chassis supports the body and the four gold rims on straight axles. The conversion omits the original working transmission and suspension. [LDraw OMR source by Jens Brühl](https://library.ldraw.org/omr/sets/1434)

All 212 part-and-color combinations have Brickwith SKUs. The MPD contains 1,586 replayed instruction steps. Its named groups let Pip remove the mirrors or engine cover, and apply changes to the body and rim colors. [Compare the original and converted exterior](../../../../docs/assets/fable-agent/sian-exterior-comparison.webp).

## Other licensed vehicles

To register an OMR model, run `PYTHONPATH=backend python backend/scripts/import_pip_vehicle.py SOURCE.mpd SET-ID`, then add its title, aliases and piece count to `EXAMPLES` in `full_vehicle.py`. These models retain the source submodels, placement transforms and inherited colors. The files in `parts/` retain embedded part definitions under set-scoped IDs.
