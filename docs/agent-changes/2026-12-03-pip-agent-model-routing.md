# Pip routes difficult construction changes to Astra

- **Date** 2026-12-03
- **Agent** Pip agent (`pip-agent`)
- **Pull request** [#473](https://github.com/for-real-labs/brickbuilder-ai/pull/473)

## What changed

Sol starts each hosted Pip request. For a loose connection, it receives the checker's finding, affected parts, positions and available connector axes. Two completed patches that leave the same joint failing trigger Astra. When a customer explicitly rejects an existing construction, Sol can send that section directly to Astra on the first edit round.

In `handoff` mode Astra installs replacement geometry and records its attachment points and how to repeat it. Sol takes over after the model passes the physical checks and the replacement includes a new part placement. In `finish` mode Astra carries the replacement through the rest of the design. Both routes charge their calls to the original run budget. Sol independently reviews the final result against the request. An edit must also differ from the selected revision.

## Why

A small attachment repair can be solved from a checker finding. A rejected design may need a different construction across the entire model. We compared who should finish that work using total model spend per verified request, counting each failed attempt and retry.

## Scope

The hosted default uses the existing Pip agent ID. Personal billing and explicit model selections keep their selected model. Each attempt retains the existing round limit, physical checks and draft behavior.

## Results

We replayed two difficult edits from their selected revisions and a synthetic roof redesign locally. Both routes received the same inputs and limits of 12 builder rounds and $2 per attempt. Each failed edit could retry once from its original input. Passing required both code-based physical checks and an independent Sol review. Spend includes every recorded builder and reviewer call, including failed attempts.

| Route | Attempts | Verified requests | Total estimated spend | Spend per verified request |
|---|---:|---:|---:|---:|
| Astra builds one section, Sol finishes | 5 | 2/3 | $3.39 | $1.70 |
| Astra finishes | 4 | 2/3 | $4.07 | $2.03 |

Each route verified a different difficult edit. The handoff route delivered a 552-piece redesign on its second attempt. Astra finishing delivered a 753-piece redesign on its first attempt. Both reached round 12. Across just these two cases, spend per verified request was $3.32 with handoff and $3.96 with Astra finishing. Both routes finished the roof in three builder rounds plus review, for $0.067 and $0.103 respectively. A separate loose-part control passed in two builder rounds and a Sol review for $0.067, using Sol throughout.

Handoff is the hosted default because it reached the same delivery count at a lower cost in this small comparison. Set `PIP_ESCALATION_MODE=finish` to compare the alternative. These results cover two difficult requests on one model and one smaller redesign. Customer satisfaction and live production performance were not measured.

## Reproducing the comparison

From `backend` with the usual Pip API key and LDraw setup, run `python -m experiments.pip_routing.compare experiments/pip_routing/fixtures/cases.json /tmp/roof-runs` using a fresh output directory. The bundled example is synthetic. The runner records per-attempt costs, reasons, sessions and aggregate cost per verified edit. The routing code lives in `backend/fable_agent/pip_routing.py` and `backend/fable_agent/lean.py`.
