# Pip agent checks a suspension corner before repeating it

- **Date** 2026-12-18
- **Agent** Pip agent (`pip-agent`)
- **Pull request** [#596](https://github.com/for-real-labs/brickbuilder-ai/pull/596)

## What changed

Pip asks for one mounted wheel station to be checked before mirroring a Technic suspension. Local repair messages give each affected placement’s connector positions and axes in model coordinates. Part lookup keeps part-local coordinates. Loose assemblies can use compatible connectors or studs.

The API also waits up to 46 minutes for tracked generation tasks during normal shutdown. Railway allows 47 minutes for the process to exit. Invalid binary glTF headers are rejected before a job starts.

## Why

Mirroring a misaligned shock can repeat a collision at every wheel. Part-local coordinates alone require Pip to work out the rotated mounting points during repair. Separately, a retiring worker could stop before saving its active builds.

## What stayed the same

The checks, repair limit, model choice and credit policy are unchanged. The guidance adds no separate model call. Strict instruction uploads still require a verified assembly.

## Results

415 focused tests passed with the official LDraw library. These cover mounted connector coordinates, prompt selection, job completion and cancellation during shutdown, upload validation and instruction checks.

## Not verified

The new guidance has not been tested on a paid build. No live deployment was interrupted to test shutdown. A crash or queue that outlasts the shutdown window can still interrupt work.

## Where it lives

See [design guidance](../../backend/src/utils/build_design_guidance.py), [connector measurements](../../backend/pip_agent/connectors.py), [repair messages](../../backend/pip_agent/tools.py) and [generation tasks](../../backend/src/utils/generation_tasks.py).
