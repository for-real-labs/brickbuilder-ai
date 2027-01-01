# Pip Premium · Recover verified builds during editing

- **Date** 2027-01-01
- **Agent** Pip Premium (`pip-premium`)
- **Pull request** [#693](https://github.com/for-real-labs/brickbuilder-ai/pull/693)

## What changed

- Save versions within a job. Restore any version for editing, reuse exact script results, and roll back an edit batch if a patch fails.
- Let the builder label partial tests as probes, keep them out of final selection and show verified candidates after each tool batch. Show standard views automatically when a new verified build would otherwise go unseen.
- Report disconnected original placements with their removed neighbors. Allow patches to delete a block without replacing the program.
- Ask the builder to review the proportions of inherited sections and show retained counts alongside original counts.
- After two identical compilation failures, restore the last verified checkpoint when available. Keep failed scripts accessible.

## Why

A mechanically valid intermediate version can lack the focal features of the subject. One baseline run exported a bare plate in place of a head. Another experiment spent five attempts on the same rotation error after a successful build.

## What stayed the same

The builder uses the existing reviewed library and sandbox. Physical verification, independent selection and export checks stay outside its control. General silhouette scoring stays disabled. Vehicle fitting, uploaded references, Standard, the model and the $2 job limit are unchanged. No subject-specific recipes were introduced.

## Results

Local isolated workers used live model calls, automatic retrieval and fresh jobs with two short text prompts. The reference was the release at 3c66422b6. Rows are cumulative changes. We reviewed each batch before starting the next. Cost and time include failed starts. Part averages use exports only.

| Version | Starts | Exports | Strong | Mean score / 10 | Mean USD | Mean turns | Mean seconds | Mean pieces |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Released | 10 | 9 | 4 | 5.60 | 1.28 | 9.5 | 327 | 444 |
| Checkpoints and probes | 6 | 6 | 6 | 8.33 | 1.18 | 8.5 | 308 | 437 |
| Repair feedback | 4 | 4 | 4 | 7.75 | 1.15 | 7.0 | 299 | 472 |
| Proportion review | 4 | 4 | 4 | 8.75 | 1.35 | 9.0 | 320 | 425 |
| Automatic recovery | 6 | 6 | 6 | 9.00 | 1.36 | 8.5 | 349 | 427 |

Each row splits evenly between “a dog” and “a cat”. Total spend was $38.08. We scored two rendered angles on recognition (3), proportions (2), donor cleanup (2), detailing (2) and palette (1). Strong required a verified export, at least 7 points and at least 2 on recognition. A failed dog scored zero. Workflow labels were hidden for the initial comparison only. Later rounds were exploratory.

All 29 exports adapted the same reviewed dragon. The last round averaged 342 original placements ignoring color, with more compact heads and some long necks or segmented tails. Automatic recovery fired once, returning from version six to verified version three on a cat. The last round averaged 2.5 valid versions per start against 1.2 at release.

All exports passed digital physical checks, saved replay, inventory and ordered placements and directions through the BrickBuilder reader. The first, middle and last guide steps opened in a browser. 702 local tests passed.

## Not verified

No physical builds or signed-in website generations. The small samples and a single reviewer cannot establish that an individual change caused the difference, or that results transfer to other subjects.

## Where it lives

See `backend/pip_premium_chatgpt/engine/studio.py` and `backend/tests/test_workshop_studio.py`.
