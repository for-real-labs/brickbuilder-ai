# Pip agent · Plan with 70% of common set lots

When Pip designs from an existing set, the first structure can use 70% of each part and color with at least five copies, rounded down. Five copies allow three, seven allow four, and ten allow seven. Lots with one to four copies stay fully available so a car can use all four matching wheels. The previous planning target was 50%.

Pip gives Sol the computed initial allowance alongside each listed lot’s total. For a width-constrained car, the chassis planner first tries its supported layouts within that allowance. It may draw on the reserve if the frame needs it. Sol receives the actual stock left after the chassis for joints, bodywork, and finishing. The finished model must fit the set’s exact part IDs, colors, and quantities.

## Local verification

Five consecutive fresh Sol requests for a 20 cm wide off-road car completed locally on the same code and finite inventory. The planner built a 53-piece chassis within the initial allowance on all five. Sol produced five different bodies. The finished models measured 20.0 cm across, had four matching wheels, and fit the set with zero geometry warnings, errors or inventory overages.

| Run | Pieces | Replayed instruction steps | Sol calls including visual checks | Metered USD |
|---|---:|---:|---:|---:|
| 1 | 154 | 66 | 10 | 0.3026050 |
| 2 | 121 | 55 | 2 | 0.0258261 |
| 3 | 143 | 59 | 6 | 0.1410551 |
| 4 | 111 | 52 | 9 | 0.1912450 |
| 5 | 164 | 144 | 7 | 0.1533205 |

All five used the same version of the local generation endpoint. Usage records totaled $0.8140517 after cache discounts, including all build and review calls. The models resemble wide, low buggies with exposed wheel mounts. The 374 regression tests passed and three opt-in billed tests were skipped. These runs tested digital assembly and instruction replay. Physical assembly and production behavior remain unverified.

See the [allowance calculation](../../backend/fable_agent/palette.py), [conditional chassis planning](../../backend/fable_agent/set_vehicle.py), and [web inventory prompt](../../backend/src/requests/fableToBricks.py).
