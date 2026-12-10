# Fitting a fender around a tire

Start from the mounted tire. Measure its full width and the radius swept by its tread. Look up the mold **and color** for each visible part in the Brickwith catalog. Fit one side, verify its stud connections and tire clearance, then repeat on the opposite side with a rotation and the opposite handed slope.

## Worked fit on the Corvette Z06

![Original OMR model and repaired Pip output from the same front three-quarter angle](../../../docs/assets/fable-agent/corvette-fenders.webp)

The car faces negative Z in LDraw. X runs across the car. Negative Y is up, one stud is 20 LDU and one plate is 8 LDU. The hub centers are at Y = −6 and Z = −100 or +100. Coordinates below use the front axle on the positive X side.

| Part | Brickwith SKU | Mount |
| --- | --- | --- |
| Dark bluish gray 18975 carrier | GDS-1174-072 | Origin (0, −16, −100). The outer two studs are at X = 30, Z = −110 and −90. |
| Black 18976 rim and 18977 tire | GDS-1490-080 and GDS-1491-080 | The rim is at (50, −6, −100) and the tire at (56, −6, −100), both turning about X. |
| Yellow 18974 mudguard | GDS-2021-030 | Set the origin at (40, −48, −100). Rotate its local −Z opening toward +X. Its inboard foot seats on the two carrier studs. |
| Yellow 29120 and 29119 curved wedges | GDS-1493-030 and GDS-1492-030 | Place 29120 at (50, −40, −120) over the lowered outer ledge. Mirror the arrangement with 29119 on the opposite fender. |
| Yellow 3070b tile | GDS-613-030 | Place at (50, −56, −90) on the crown. At the rear axle, the yellow 85970 curved quarter panel (GDS-950-030) seats across the crown and rear deck. |

**Clearance.** The 18977 tire occupies X = 42–70. Across that width its swept radius is at most 30.002 LDU. Over the same axial range and outward through the lip, the closest projected mudguard face is 31.593 LDU from the axis. The radial clearance is at least **1.59 LDU (0.64 mm)**. This uses complete LDraw triangle faces, including edges between vertices. Recalculate for a different tire, track or panel rotation.

**Fallback.** When the molded arch is unavailable in the requested color, the recipe's `molded=False` option fits a yellow 3004 brick (GDS-532-030) along the inboard pair of studs. It carries a yellow 3020 plate (GDS-511-030) lengthwise above the axle, with 29119 and 29120 on the outer row to form the shoulders. The brick's outer face is 2 LDU inboard of the sidewall. The plate underside clears the tread by nearly 4 LDU. The opening is flatter than the molded lip. Reserve the plate's full footprint and reseat neighboring trim before installing it in a complete car.

In a Pip build script, call `wheel_arch(carrier_id, (0, -6, -100), side=1, color=14)` on an exposed 18975 carrier. The function checks the required joints through Pip's normal build checker. The matching rear deck on this Corvette already carries the long 85970 panels. The physical checks cover static geometry and a connected instruction sequence. They do not measure clutch strength or prove the fit on a physical build.

Source model by Magnus Forsberg [MagFors]. [LDraw OMR set 75870-1](https://library.ldraw.org/omr/sets/1295)
