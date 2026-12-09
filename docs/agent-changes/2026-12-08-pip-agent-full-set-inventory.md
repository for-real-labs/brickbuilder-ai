# Pip agent · Build with the full set inventory from the start

Pip may use every supplied copy of a part and color when planning its first structure. The set prompt gives Sol the actual quantities. A width-constrained vehicle chassis also starts with the full stock, and the body designer receives the quantities left after the chassis. The completed model still has to pass the exact set inventory check.

This removes the [70% initial planning allowance](2026-12-07-pip-agent-set-planning-70-percent.md) so the same crawler can be tested with every piece available. Both conditions use the same agent ID, Sol model, four-wheel chassis planner, and independent instruction replay.

## Local verification

Five independent requests to the local Pip endpoint used the same 933-piece set and the same request for a 20 cm wide off-road car. For each request the recorded prompt and complete inventory confirmed full availability. Each model measured 20.0 cm wide, used four matching wheels and passed geometry, stock and step-by-step instruction checks. All five guides opened in the browser, including every step in both views.

| Run | Pieces | Replayed instruction steps | Sol calls including visual checks | Metered USD |
|---|---:|---:|---:|---:|
| 1 | 148 | 58 | 2 | 0.0512914 |
| 2 | 137 | 55 | 2 | 0.0366908 |
| 3 | 131 | 51 | 4 | 0.0708178 |
| 4 | 173 | 141 | 4 | 0.0749203 |
| 5 | 156 | 64 | 5 | 0.0889982 |

The full-inventory group cost $0.3227185 including retries, reviews and cache discounts. The 70% group cost $0.8140517. Both groups finished five of five generations. The full-inventory group averaged 149.0 pieces and 6.45¢, compared with 138.6 pieces and 16.28¢ previously. This comparison covers one prompt and one inventory. All ten bodies had different part placements. The same 53-piece running gear appeared in both groups, with eight chassis pieces using different colors under full availability.

One local admission received HTTP 429 before it created a generation. The test account received two temporary slots to complete the comparison, then its normal local setting was restored. The skipped admission incurred zero model cost. The regression suite passed 367 tests and skipped three unrelated opt-in billed generations. Verification used digital models and local services. Physical builds and production behavior remain unverified.

See the [set prompt](../../backend/src/requests/fableToBricks.py) and the [chassis planner](../../backend/fable_agent/set_vehicle.py).
