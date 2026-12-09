# Pip builds a car chassis from the selected set

Pip can start a width-constrained four-wheel vehicle by assembling a chassis from the customer's available pieces. Sol designs the body on its exposed studs. The normal set-inventory generation route uses this construction when it can verify the frame.

## Construction

The planner converts a whole-stud target width of 12–32 studs from stud, mm, or cm measurements. It counts the exact part and color lots. Four 32828 bar plates carry 6014b rims and 56890 balloon tyres. Where stock permits, jumper plates and risers position 98282 mudguards over the tyres. It tries different floor widths, bonds the floor seams, measures the wheel-to-wheel width, and checks the assembled frame before offering it to Sol. Other inventories and unsupported layouts continue through the existing generator.

The script operation `stack_on_studs(part, colors, x, z, rot=0, facing=None)` checks the remaining quantity, searches for an upward stud contact at that footprint, and checks the underside and adjacent material before placing a body part. Scripts can specify a preferred list of colors or allow any color in the set. A failed placement consumes zero pieces. Sol gets the remaining body stock after chassis construction.

A candidate must have new body geometry above the deck and meet the requested width. Sol reviews the rendered car. If a later styling change fails and the run reaches its limit, Pip can rebuild the last verified body and apply the usual finish checks. The starter chassis alone cannot finish. The build and visual reviews share the 40¢ ceiling, and the model title comes from the request.

## Results

The initial 50% reserve baseline used the requested dimension for length, built square wheels, and failed verification at 20.17¢. The next chassis-only change also failed at 29.89¢. Six subsequent independent generations produced finished vehicles. Costs across all eight development runs totaled $1.6125938.

The final normal localhost API run used a 933-piece inventory. Its exported car measured 20.0 cm wide and 22.79 cm long. It used 130 pieces across 61 part/color lots. Independent geometry and inventory checks found zero errors, warnings, or overages. The 60 exported steps replayed on 150 measured joints. The generation ledger recorded $0.0666422 for two Sol build calls and two visual reviews, including one cache hit covering 21,382 input tokens. The earlier local API run cost $0.1624980. These are individual runs.

## Scope and verification

The existing Pip agent ID is retained. Full-vehicle example selection still applies to the usual unrestricted builds. This change was exercised with local Sol requests and the real parts library. Physical assembly and a production rollout were outside this local verification.

Implementation is in `backend/fable_agent/set_vehicle.py`, `stud_stack.py`, `kit.py`, `app.py`, and `lean.py`. The HTTP worker selects the local title in `backend/src/requests/fableToBricks.py`.
