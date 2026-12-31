# Pip Premium · Fitting moving sections to verified models

- **Date** 2026-12-31
- **Agent** Pip Premium (`pip-premium`)
- **Pull request** [680](https://github.com/for-real-labs/brickbuilder-ai/pull/680)

## What changed

- The existing feature pass now considers a physical function for each section. It can choose a rigid solution. Suggestions favor shaped parts and mechanical connections ahead of rectangular fill.
- Premium searches 304 verified fragments from 11 editable sources and the job's approved assemblies. Registration refreshes the shared example index. The installer also tries side studs, brackets and matched wheel assemblies.
- Local fitting examines actual connections after draft selection. It can fit independent groups and paired mechanisms after an explicit payload transfer. It also tests the intended function and can repair a level hinged cover. It checks poses and insertion order and replays the exact result before export. A failed fit preserves the original.
- Build notes separate proposed construction, fitted hardware and movement evidence. New turntable assemblies enter the same private review process as other candidates.

## Why

A model can retrieve a good mechanism and still attach the part rigidly. The previous automatic pass needed an explicit tilt-hinge request. Inspecting the connection graph finds additional opportunities without another paid call.

## What stayed the same

The $2 ceiling, credits, existing examples and lessons, admin access, approval requirements, Standard engine, physical checks and normal exports remain in place.

## Results

Six independent text briefs per arm against c04cd2ff1. Paid jobs took 5.3–11.4 minutes each, with up to two revisions. They cost $20.17 total including failures and embeddings. The maximum was $1.87. The planner evolved during the experiment. All selected drafts were replayed locally with the final fitter. The four verified baseline drafts retained their geometry.

| Subject | Main pieces | Hybrid pieces | Hybrid result |
|---|---:|---:|---|
| Macaw | 701 | 645 | Two new 31-piece wings pivot 30°. Flatter feathers and less curved bill. |
| Firefighter | Failed | 186 | Seated fisherman adaptation with 10° and 20° elbow changes. |
| Dragonfly | 389 | 563 | Two new rear hinges carry 42 pieces each. Main had four moving wings. |
| Ostrich | Failed | Failed | Main had blocked studs. Hybrid deleted the entire donor. |
| Rescue truck | 980 | 1,130 | Four brick-built tyres turned 90° on turntables. |
| Dock crane | 925 | 777 | Only crate trim showed movement. Boom and hoist remained fixed. |

On the four successful pairs, plain plate share fell from 40.0% to 38.1%. Tile share rose from 6.9% to 11.6%. No fresh program explicitly grafted an indexed recipe. A bench test transferred a peacock ball joint and load to another support. Of six additional saved finals, the ostrich gained wing pivots and the chest gained moving handles in the isolated section pass. A separate full-pipeline replay handled the explicit lid request first. It moved 236 lid pieces on two bearings at 12° and 35° but did not close the chest. The pre-sloped lid leaves a gap at neutral and further rotation produced interference. The remaining four were unchanged. The 15 exports passed assembly audit and the frontend instruction reader. Local HTML guides opened at first, middle and final steps.

## Follow-up on functional goals

The original comparison above preceded the multi-mechanism changes. An offline replay of the same 702-piece chest through the full selection and export path now returns 641 pieces and 423 guide steps. The solver kept 102 crown pieces, replaced 134 lower pieces with a 92-piece level frame and retained the earlier removal of the stays and hasp. Two bearings carry a 194-piece lid from 0° to 35°. Both six-piece handles turn 90°. All eight endpoint combinations and the twelve single-motion transitions passed digital checks. The full replay matched the separate fitting run. The truck also passed a sampled 360° turn on each wheel. No new paid generation was used.

The new planning instructions have not had a fresh paid trial. Closure repair covers a measured rectangular rim and one bearing orientation. Larger sets of motions get pairwise checks. See the [functional checks](../../backend/pip_premium_chatgpt/ASSEMBLY_EXPERIMENT.md#functional-goals-and-multiple-mechanisms) for supported tests and limitations.

## Not verified

One trial per arm cannot establish general win rates. Later prompt changes including the explicit donor-anchor reminder and expanded wheel suggestions have no separate paid comparison. Sampled arcs do not guarantee continuous travel. No physical build, signed-in upload, deployment or production email was tested.

## Where it lives

[Assembly fitting, evidence and limits](../../backend/pip_premium_chatgpt/ASSEMBLY_EXPERIMENT.md) · [Regression cases](../../backend/tests/test_workshop_motion_fit.py)
