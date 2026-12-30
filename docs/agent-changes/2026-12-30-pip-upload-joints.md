# Pip · Seated corners and connected upload steps

- **Date** 2026-12-30
- **Agent** Pip (`pip-agent`) and uploaded instructions
- **Pull request** [670](https://github.com/for-real-labs/brickbuilder-ai/pull/670)

## What changed

- Recognize the underside sockets of a stepped bracket and small slope, rounded axle holes, and opposing axle ends meeting at the middle of a through socket.
- Measure two bar designs as shafts without also treating them as stud receivers.
- Check for empty corners using complete faces after removing only seated studs.
- Retry coarse upload overlaps with surface checks. Replay the resulting instructions for connectivity and retry from a single starting piece if necessary.

## Why

A complex bird model exposed false overlaps at stepped brackets and clear splash pieces. Coarse detection also missed the axle through the head and reported contradictory insertion directions on a bar.

## What stayed the same

The agent ID, generation prompts, supplier catalog, prices and step limit stay the same. The first upload check still runs. A failed detailed check retains the original failure. Approximate instructions remain a separate option.

## Results

One locally adapted 833-piece model passed strict upload, export, reimport and replay with 568 steps. The surface review cleared 90 candidates. The model also needed part changes to make the order work. Shifted parts, lone half insertions and penetrating corners have negative tests. No model calls or AI charges were needed for these checks.

## Not verified

Neither clutch strength nor reachability of every manual insertion was tested physically. The model was tested locally without a production upload.

## Where it lives

See `backend/pip_agent/{assembly,clearance,connectors,fits,ldraw}.py` and `backend/src/utils/instruction_generator.py`.
