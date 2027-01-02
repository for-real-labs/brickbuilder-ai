# Pip Premium · Check Studio masonry and side mounts

- **Date** 2027-01-01
- **Agent** Pip Premium (`pip-premium`)
- **Pull request** [#700](https://github.com/for-real-labs/brickbuilder-ai/pull/700)

## What changed

Studio review resolves two more geometry-identical redirects and recognizes quarter turns with up to ten millionths of rounding error. Physical checks use the flush mating plane of the inverted slope, require both anchors on hanging chains and plan clip bars along their measured pull. Rounded windows, curved walls and plants on rock ledges receive surface and withdrawal checks when their bounding boxes overlap. Integer directions reach the native checker as doubles. The checker also recognizes horizontal 3L bars through three aligned eyes, studded pin joiners, poles in measured open studs, raised arch seats and the ground contacts of two rock shapes. Guide labels identify the actual bar mounts. The checker also handles open stair flights, paired gate and door hinges, centered diagonal windows, suspended shutters, recessed wedge sockets and octagonal cones. The reader describes each door and holder as a preassembly.

## Why

Studio rounded a unit rotation to 1.000001. After import, solid bounding boxes obscured arch openings and rock ledges, and the planner tried to slide a vertical bar through its base.

## What stayed the same

Source files, catalog eligibility, geometry signatures, physical replay, weak-link checks and the guide reader are unchanged. Arch clearance adds an ordering constraint without creating a structural connection.

## Results

The private 3,828-piece adaptation passed replay with no weak links. The reader verified 2,288 guide steps. All 289 focused tests passed. Small fixtures exercise both fits and failed placements.

## Not verified

The unconverted 3,894-piece source still stops at an unsupported 3684 profile. An offline geometric check sampled a coupled lift from 0° through 65° at half-degree intervals and separately checked both gate leaves through 90° inward. This does not verify dynamic loads, friction or a physical build. No motion solver was added to the product.

## Where it lives

See `backend/pip_premium_chatgpt/engine/{import_review,backfill,physical,contact,mechanical,hollow_studs,instructions,export}.py` and `backend/tests/{test_fix_model_skill,test_workshop_castle_fits}.py`.
