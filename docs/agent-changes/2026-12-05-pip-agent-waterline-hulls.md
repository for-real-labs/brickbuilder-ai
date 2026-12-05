# Pip can look up a waterline hull construction

Pip's recipe catalogue now includes a flat-bottomed ship hull with a tapered footprint. A staggered keel and transverse plates tie the stations together. Ordinary bricks form the body, and thin plates carry the fine markings where a color changes within a brick course. The example shows how to orient numbers so they read from outside either side of the hull.

A display-ship build had exhausted its rounds on hull assembly. In a local comparison with the same broadside reference and 1,000-piece limit, Sol without the recipe produced a 991-piece model in 12 builder calls for $0.350. One side read “01.” With the recipe suggested, Sol adapted the brick-height courses and produced a 978-piece model in 11 calls for $0.315. The number read correctly on both sides. The exported model passed the connection, collision and assembly-order checks with 247 steps. An earlier run without the recipe using a different view exceeded the piece limit and cost $0.415.

These are individual runs. Costs include the catalogue lookup. Physical strength and production-scale cost were not measured. The agent ID, pricing, routing and round caps are unchanged.

The [worked construction](../../backend/fable_agent/recipes/waterline_hull.py) is discovered through the existing catalogue. The [real-part test](../../backend/tests/test_fable_helpers_real.py) builds a separate tapered hull and checks its assembly plan, piece budget and the orientation of the color pattern on each face.
