# Pip Premium · Joints for small articulated figures

- **Date** 2027-01-01
- **Agent** Pip Premium (`pip-premium`)

- **Pull request** [#701](https://github.com/for-real-labs/brickbuilder-ai/pull/701)
## What changed

Added twelve relative connector poses for ball sockets, hinge plates, clip and handle pairs, and a bar seated inside a hollow stud. Each pose records the two mesh signatures, alignment and release direction.
The 14704 socket on a 22484 ball bar uses the compound assembly check when the shaft is also seated. Standalone clip mounts retain their existing checks.

## Why

Stock parts could form these joints but the checker could not recognize the assembled connections. Opposing single-ball plates allow two shoulder sockets to sit one plate thickness apart in depth.

## What stayed the same

The supplier catalog, validation thresholds, assembly planner and example library are unchanged. The checker still tests capture, withdrawal and interference.

## Results

One local 33-placement build passed assembly replay with seven ball joints, four hinges, two clips and one bar connection. The reader reproduced all 24 steps. No paid generations were run.

## Not verified

Physical range of motion, durability and live deployment were not tested.

## Where it lives

See `backend/pip_premium_chatgpt/data/connector_fits.json` and `backend/tests/test_workshop_articulated.py`.
