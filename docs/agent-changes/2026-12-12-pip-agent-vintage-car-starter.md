# Pip agent: load the Brickwith Vintage Car as a starting model

- **Date:** 2026-12-12
- **Agent:** Pip agent (`pip-agent`)
- **Pull request:** [#562](https://github.com/for-real-labs/brickbuilder-ai/pull/562)

## What changed

- Pip loads the approved 183-piece Brickwith Vintage Car by its name, set number, or a short description such as “red convertible car.” Named vehicles take priority over descriptive matches, and the donor must fit the piece limit.
- The car enters the approved-car workflow with its original placements and labeled chassis, wheels, seats, windscreen, steering, lights, mirrors, and bodywork. An open-top request already satisfied by the donor can retain its geometry.

## Why

The [first release](2026-12-12-pip-agent-piece-limit-examples.md) made the Vintage Car searchable as a reference. Loading the actual placements lets the customer start with the validated car and edit it.

## Results

The regression suite exercises the exact website prompt through the approved-car path and checks the published model against all 183 validated placements. Catalog coverage verifies stock, source credit, and behavior at the piece limit.

## Not verified

Physical construction and billed production generations were outside the regression tests.

## Where it lives

[Approved car catalog](../../backend/fable_agent/examples/vehicles/catalog-cars.json) · [Vintage Car MPD](../../backend/fable_agent/examples/vehicles/40448-1-brickwith.mpd) · [Vehicle regressions](../../backend/tests/test_pip_full_vehicle.py)
