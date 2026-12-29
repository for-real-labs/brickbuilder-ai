# Supplemental LDraw parts

The following nine designs and their referenced subparts in `s/` come from
the [LDraw Parts Tracker](https://library.ldraw.org/tracker)
[unofficial archive](https://library.ldraw.org/library/unofficial/ldrawunf.zip).
They are 1941, 5058, 5151, 5414, 5415, 6822, 6823, 93217 and 93560.
Each file retains its author and [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)
notice. Only whitespace was normalized. Their inclusion does not indicate
official LDraw approval. The installed library contains the license texts.

The numeric alias files reference official meshes by their BrickLink or
Rebrickable keywords. For articulated parts they select one fixed pose,
including the retracted pump, closed clam and straight chain. These
poses do not certify other configurations or freedom of movement.

## Additional catalog coverage

- 11302, 28782, 98134 and 98587 are the LEGO Digital Designer conversions
  distributed in the Studio 2.0 unofficial LDraw collection. The source files
  identify CCAL 2.0 and retain their histories and needs-work notices.
  Only whitespace was normalized. See the bundled CAlicense.txt and
  [CC BY 2.0](https://creativecommons.org/licenses/by/2.0/).
- [BrickLink lists 2827 as an alternate number for 53400](https://www.bricklink.com/v2/catalog/catalogitem.page?id=64723).
  The track represents the curved rail. Its clip variant is unspecified.
- 95345 adapts Alex Taylor's 4496 with a flat handle end. 3614b adapts
  Magnus Forsberg's 3614a for the hexagonal opening. 4856b adds reinforcing
  webs to 4856. The latter three are local representations.
- The GDS files identify local representations of individual Brickwith
  products. Their numbers preserve each product's orderable finishes and
  do not assert a supplier CAD cross-reference. Some reference a matching
  library shape in a fixed pose. Others use LDraw primitives to model
  catalog dimensions and visible connector layouts. The part-level CSV
  in docs/agent-changes identifies these sources separately.
- The thin beams adapt LDraw 32017 by Lutz Uhlmann and contributors.
  The 90296 clip comes from Magnus Forsberg's 15712. Those adaptations
  are under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
- Local shapes simplify molding details, including internal ribs, cutouts,
  stud bores and undersides. The thick foundations have a solid underside
  and no approved bottom attachment. The product photos alone do not
  verify those surfaces. A simulated attachment applies to the geometry
  and pose recorded in the fixture, without certifying the manufactured part.

## Provisional Premium designs

The 26 files named `design*.dat` retain the existing Brickwith search IDs.
The supplier did not provide CAD mappings. The visor 11269 has a known
ID and a locally modeled shell. These files give Pip a shape to consider,
place and test digitally. Their geometry and connections are estimates.
In particular, the visor uses an axle receiver and does not model the clip.
A matching ID or a successful simulation cannot confirm physical fit.

- 17347, 25405 and their four subparts come from the LDraw Parts Tracker
  unofficial archive linked above. Lisa Winter's CC BY 4.0 notices are
  preserved. Whitespace was normalized.
- The local hair, head, monkey, fish, long dress, pie, brick separator,
  retracted pump and two pin designs use similar library meshes. Differences
  can include silhouettes, friction ribs and pump length. The short pin with
  a socket uses a friction-pin primitive and a joint-8 socket.
- The light bricks use a fixed cylindrical envelope with a plate on top.
  The cake, magnet, skirt, pliers and curved panel use simplified local
  geometry. These shapes omit molding details. Electrical, pneumatic,
  magnetic and moving functions have not been tested.
- Decorated tile entries use blank geometry. Each alphabet or digit set
  is represented by one sample tile. Verify letter choices and pack
  quantities before ordering. A color-number tile does not show its print.

The mappings in `scripts/refresh_brickwith_catalog.py` preserve product
identity independently of the reference geometry used inside the DAT file.
Update the profile, replay fixture and packed preview together if measured
geometry becomes available.
