# Pip agent: Render build reviews directly from LDraw geometry

- **Date** 2026-11-29
- **Agent** Pip agent (`pip-agent`, including the retired Pip identifier used by saved models)
- **Pull request** [#444](https://github.com/for-real-labs/brickbuilder-ai/pull/444)

## What changed

Pip renders review images and publication previews on the API's CPU. It places the official LDraw part meshes, projects them through the requested camera, and uses a depth buffer and directional lighting to produce a PNG. It draws the nearest transparent surface over the solid geometry.

The local npm installer and Railway's image build share the official LDraw archive installer. The npm installer uses `~/ldraw` by default and reuses a complete library.

## Why

Pip needs review images before a model is available in the browser. Rendering in the API process lets a local Pip build run without a LeoCAD installation or a browser.

## What stayed the same

Pip keeps its ID, build checks, camera views, output formats, and pricing. The Three.js viewer still displays the resulting LDraw model. Astrology, other Fable variants, and saved-model thumbnail regeneration still use their existing renderer.

## Results

The published Technic caddy fixture rendered 258 placements from two angles locally in about one second on the first render and 0.3 seconds on a repeat. Tests exercised front and back occlusion, color inheritance, and a complete Pip build with a simulated model response and real PNG output.

## Not verified

A live OpenAI generation and the effect on build quality across a set of prompts have not been measured.

## Where it lives

[Pip renderer](../../backend/fable_agent/software_render.py) and [LDraw installer](../../backend/setup_ldraw.py).
