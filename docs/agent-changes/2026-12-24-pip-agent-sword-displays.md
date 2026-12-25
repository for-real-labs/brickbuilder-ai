# Pip Premium adds two removable sword designs and enables Opus review

- **Date** 2026-12-24
- **Agent** Pip Premium (`pip-agent`, `claude-opus-5-6-premium`)
- **Pull request** [#638](https://github.com/for-real-labs/brickbuilder-ai/pull/638)

## What changed

- New Premium web builds use the [visual review method](2026-12-24-pip-agent-opus-refinement.md) by default. Each job shares one $2.00 model budget. Set `PIP_PREMIUM_METHOD=single-pass` to restore the prior $1.50 method.
- “Master sword from Zelda” starts with the 885-piece silver display. “Master Sword from Zelda with a four-sided grip” selects the alternate display. It has a horizontal core, 20 raised diamonds, a tapered pommel and longer wedges on both blade faces.
- Both presets go through stock, collision, instruction, lift and visual checks. Approval ends the job without an optional redesign. Photos and custom descriptions go to the observer. A parts limit or selected inventory keeps the freeform construction path.

## Why

The first two web trials left the choice of features to the observer. Both missed the triangle emblem despite passing review. The presets keep the two tested combinations reproducible.

## What stayed the same

Pip Premium keeps its ID, permissions, 100-credit reservation and refund handling. All model calls in this path use Claude Opus 5.6. Standard builds and edits keep their existing routing. The CLI uses visual review with `--refine`.

## Results

Four local jobs used the web adapter and live Opus 5.6. The two pre-fix jobs took 18 and 11 calls, cost $1.23 and $0.69 in estimated usage, and returned 768 and 831 pieces. Both missed the emblem.

After the change, the classic and four-sided prompts each took one review call. The estimates were $0.0188 and $0.0187, respectively, with about 80 seconds per run including local rendering. These are two observations. The earlier six-run mean of $0.23 included optional revisions. Infrastructure costs are separate.

The 78 cm classic model matched the earlier 885-piece file exactly. The four-sided model measured 80.88 cm and used 1,008 pieces. Both have two retaining studs and nine gold triangle tiles. An initial tip design had eight collisions. The revised tip passed both mesh resolutions. All 472 and 525 full-model steps and both pairs of separate assembly plans replayed without detected obstructions at 0.4 mm spacing.

## Not verified

No physical assembly, bending, balance, clutch or repeated lifting tests. The supplier catalog can change. The local web trials do not measure performance across other subjects or production traffic.

## Where it lives

- [Profile selection](../../backend/pip_premium/subject.py)
- [Sword and mount](../../backend/pip_premium/blade.py)
- [Approval and revisions](../../backend/pip_premium/refinement.py)
- [Default web method](../../backend/pip_premium/generation.py)
- [Geometry tests](../../backend/tests/test_pip_premium_refinement.py)
