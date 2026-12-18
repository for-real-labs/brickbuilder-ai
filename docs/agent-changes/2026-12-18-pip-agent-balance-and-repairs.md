# Pip agent checks balance and Technic joints and highlights repairs

- **Date** 2026-12-18
- **Agent** Pip agent (`pip-agent`)
- **Pull request** [#593](https://github.com/for-real-labs/brickbuilder-ai/pull/593)

## What changed

- The four vehicle review angles now travel as separate images in the existing review call. This supersedes the [combined image](2026-12-18-pip-agent-vehicle-review.md). Local repairs get a close-up of up to three affected parts in magenta, with translucent neighbors.
- Pip warns about unrestrained axles, pivot risks at single friction pins, suspicious spacing of nearby parallel gears and unsupported or overhanging gears and wheels. Each category reports one example and a repeat count.
- For a passing assembly, Pip estimates center of mass using supplier weights and measured shape volumes. Missing weights use an estimated density. Pip warns when the projected center is over 0.1 stud beyond the support polygon.
- An optional local experiment runs five seconds of gravity on one rigid body with box-shaped parts. From the backend directory, run `uv run --with mujoco python -m scripts.pip_gravity model.ldr`. Customer builds do not require MuJoCo.

## Why

These checks catch risks that a connected model can still have. Separate angles preserve detail, and the close-up helps locate failures.

## What stayed the same

Pip keeps its ID, spending limits and review schedule. No extra model call is required. Image and feedback tokens can increase. Mechanical and balance warnings do not prevent publication.

## Results

With warm shape caches, seven local measurements per vehicle gave median balance times of 1.25 ms for the Vintage Car, 6.55 ms for the Mustang and 7.41 ms for the Sián. A prototype MuJoCo run including compilation took a median of 15, 44 and 71 ms respectively across three trials each. The overhanging test rotated about 22 degrees and the braced control under one degree. No AI builds were purchased.

## Not verified

These are approximations. The checks cannot prove gear engagement, designer intent, connector strength or moving-joint stability. No production timing or paid token comparison was performed.

## Where it lives

See [mechanics](../../backend/pip_agent/mechanics.py), [balance](../../backend/pip_agent/balance.py), [review calls](../../backend/pip_agent/lean.py), [repair renders](../../backend/pip_agent/software_render.py) and [gravity experiment](../../backend/scripts/pip_gravity.py).
