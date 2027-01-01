# Pip Premium · Check articulated connectors in their local frames

- **Date** 2026-12-31
- **Agent** Pip Premium (`pip-premium`)
- **Pull request** [687](https://github.com/for-real-labs/brickbuilder-ai/pull/687)

## What changed

- Check measured pairs in the receiver's frame against both meshes and the signed withdrawal direction. Recognize hollow stud pairs, center tubes and additional bracket seats. Count an existing signed stud and its matching reverse seat once.
- Allow a Technic brick to support ordinary studs without a wheel. Check wheel components separately. Use the inverted bracket's foot and upright lip for clearance.
- Measure flat sole contact for feet placed by angled joints. Reject penetration, point or line contact and inadequate balance.
- Register the approved 711-piece Medieval Dragon 31161 adaptation with six editable sections and lessons on mirrored wing trim, a three-toe bridge and a jaw pivot. The separate treasure scene is excluded.
- Recognize a horned or mythical drake as a fantasy animal when there is no other explicit family. Keep bird and unrelated vehicle requests separate.

## Why

The old checks missed real clutch points on mixed mechanical and stud connections. An incomplete neck graph prevented an otherwise connected assembly from replaying. Bounding boxes also included empty space around an inverted bracket.

## What stayed the same

The agent ID, supplier palette, pricing, generation limits and other agents are unchanged. A measured pose still needs capture, clearance and a connected replay. The existing paired wing beam and swept wing lessons remain available.

## Results

A local 707-piece adaptation passed physical validation, inventory matching, saved replay and the frontend reader. The revised 709-piece build also passed with two additional side pins and two open eye rims. Its guide covered 550 steps including 33 joins. The side pin tests distinguish the centered opening from a collision 0.5 LDU away. A closed round plate fails the bar check. A final 711-piece review reintroduced two opposed pins in the central bore of 48172. The independent outer sockets still use their original bounds. The saved sequence passed all 433 LDraw steps, 456 viewer steps and 552 guide steps including 32 joins. A regression exposed a duplicate stud on a previous 516-piece assembly. Correcting it preserved its 562 ordinary stud contacts. The first full run exposed eight failures related to duplicate seating. All 689 regression tests passed after the correction. No paid generations were run.

Offline retrieval found the whole drawing, six section images and three methods. A private edit replaced one dorsal scale with a small plate, retained the other 710 placements and replayed all 711. The approved source digest stayed unchanged. The mounting index gained 29 separately tested assemblies. None has a supported bearing interface for the automated bearing planner.

## Not verified

Digital contact tests do not measure plastic flex, friction or torque. The dark green GDS-90293 eye rims use provisional geometry. Verify the actual bore before ordering. No physical build, production deployment or live generation was tested.

## Where it lives

See `backend/pip_premium_chatgpt/engine/` in `articulated.py`, `engagement.py`, `physical.py` and `oriented.py`. The relative fits in `data/connector_fits.json` use measured and adjusted connector poses from [Medieval Dragon 31161](https://library.ldraw.org/omr/sets/5814) by Philippe Hurbain (Philo), OMR preparation by technicbasics, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Tests live in `backend/tests/test_workshop_articulated.py`.

The approved [manifest](../../backend/pip_premium_chatgpt/reference/portfolio/reviewed-medieval-dragon-31161.json) and [measured archive](../../backend/pip_premium_chatgpt/reference/portfolio/reviewed-medieval-dragon-31161.zip) are paired. Search for “Medieval Dragon 31161” or “horned drake with folded wings”.
