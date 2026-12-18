# Pip agent reviews vehicle outlines from four angles

- **Date** 2026-12-18
- **Agent** Pip agent (`pip-agent`)
- **Pull request** [#593](https://github.com/for-real-labs/brickbuilder-ai/pull/593)

## What changed

During an existing vehicle design review, Pip combines level front and side camera views, a top view and a perspective view into one 768 × 836 image. Pip reuses a current perspective render when possible. If rendering fails, it can still review the original picture.

The reviewer looks for blocky areas where slopes, wedges or sideways construction would better match the subject within the part budget. It preserves intentional straight edges.

## Why

A single angled view can hide a square roofline or a blunt nose. The four angles let the reviewer compare contours in one request.

## What stayed the same

The agent ID, model choices, budget and review schedule are unchanged. Reference photos stay separate. There is no required second review. Non-vehicle builds keep their existing review. This PR also fixes recognition of stopped axles drawn from the bevel toward the stop in the current parts library.

## Results

Tests with a simulated provider confirmed one design review call for a boat and a set-built car. A local render of the Brickwith Vintage Car showed all four views. Its nose points along the X axis, so the labels describe grid cameras.

## Not verified

No paid generation or before-and-after quality benchmark was run. Rendering time and image token costs may vary.

## Where it lives

See [review requests](../../backend/pip_agent/lean.py), [camera views](../../backend/pip_agent/tools.py), [review instructions](../../backend/pip_agent/prompts.py) and [image layout](../../backend/pip_agent/render.py).
