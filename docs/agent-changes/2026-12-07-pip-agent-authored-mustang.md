# Pip agent · Generate the repaired 1967 Mustang convertible

December 7, 2026 · Pip agent (`pip-agent`) · Local integration with main’s PR #502.

## What changed

A matching convertible request now retrieves the 1,332-piece repaired car and its nested build instructions. Sol chooses paint for the authored body region, sees the affected molds and available shades, and reviews rendered views before publication. Pip requires the requested shade on each mold that offers it. A revised plan gets a new visual review. Each provider receipt, including a correction, counts toward the shared 40¢ vehicle budget. The app uses the registered vehicle title at publication, so naming adds zero provider cost.

The paint region covers 339 placements on 54 molds. Derived placements from stock substitutions retain their donor’s paint role. Pip updates the three descriptions naming a painted retaining plate. It checks the edited file’s stock, placements, stud seats, articulated steering, bench motions and installations together.

## Why

The earlier 1,290-piece red convertible reproduced the visual reference but left 338 placements across 87 unavailable lots. The repaired source already has the windshield, wheel surrounds, seats, grille and lights, with fitted, orderable substitutes and an authored assembly sequence. Its steering sequence seats the cup on the drive ball, fits the joiner, installs the bearing and then feeds the bare axle through.

## Compatibility

The agent ID, explicit inventory constraints and piece caps still apply. Other named vehicles can use the full OMR donor path. Pip can also use the compact 604-piece Mustang when an explicit part cap precludes either detailed model.

## Results

Nine fresh local Sol generations ran across three iterations. The final three used the app’s generation worker and local storage. Every generation comprised 1,332 pieces in 326 supplier lots. Both red prompts preserved the reference file byte for byte. Blue changed all 339 body placements and preserved all 53 white pieces, other colors and every transform. The final blue used 331 standard-blue pieces and eight medium-blue 47755 wheel surrounds. The first two blue runs used the dark-blue variant of that mold.

| Exact prompt | Initial worker | App repeat | Final app generation |
|---|---:|---:|---:|
| red convertible Mustang | 0.80995¢ | 0.56519¢ | 0.82520¢ |
| make me a red 1967 Ford Mustang convertible | 0.83720¢ | 0.57176¢ | 0.81570¢ |
| blue 1967 Mustang convertible with white stripes | 1.23820¢ | 1.81885¢ | 1.21520¢ |

The blue app repeat includes a corrected plan and a third model call. All other runs took two calls. Amounts use actual token receipts and the repository’s standard Sol price table. Per million tokens, uncached input costs $2, output costs $10, cache reads cost $0.10 and cache writes cost $2.50. Lookup, rendering, stock checks, instruction replay and publication run locally.

The final exports replayed 1,431 motions in 1,413 viewer steps across 99 bench assemblies. The maximum measured additions per step was three. The reversed steering insertion and the 90° rolled cup both failed on the blue model. The export inventories matched the upload CSVs and the supplier’s current SKU, mold and color listings. Brickwith accepts unrestricted order quantities for listed variants. [Supplier policy](https://www.brickwith.com/en/blog/infinite-mode-introduction)

## Physical verification

These checks are digital. Hand clearance, manufacturing tolerances and steering under load still need testing on a physical copy.

## Where it lives

The source and paint manifest are in `backend/fable_agent/examples/vehicles/authored/`. Retrieval and scoped paint edits are in `examples/authored_vehicle.py`. Sol planning, review and publication are in `vehicle_edit.py`. `backend/tests/test_pip_full_vehicle.py` covers both the original donor and the authored car, including opt-in paid trials.
