# Pip agent carries measured joint results between edit rounds

- **Date** 2026-12-04
- **Agent** Pip agent (`fable-lean-v2-gpt-6.2-sol` and recovery-enabled variants)
- **Pull request** [#473](https://github.com/for-real-labs/brickbuilder-ai/pull/473)

## What changed

For repeated structures, Pip asks the builder to identify the fixed anchors, vary the stock length or anchor position, and verify one complete connection path. The builder can search neighboring positions when a candidate fails, refit each copy, and check the requested count by region. Its round notes carry the tested fit, measured result and remaining work.

For rigid suspension hangers, the existing recipe prompt tells Pip to retain placement IDs for the actual main cable and deck. The shared LDraw writer preserves the positions and orientations the checker measured, including when the script omitted explicit joint requirements.

## Why

Two models published bridge edits with 28 shafts. After reopening either export, only four complete cable-to-deck paths could be measured. Restoring the checked precision to those same scripts recovered 26 paths for Sol and all 28 for Astra. The Sol script had also changed some original cable fittings.

## Results

Independent eight-round replays used the same original model and script, a 1,000-piece limit and the same edit request. The first replays using the generic fitting advice cost $0.35 for Sol and $1.09 for Astra. Both took seven calls. A second pair that explicitly requested the worked fitting recipe delivered all 28 paths in six calls for Sol ($0.25) and four for Astra ($0.59). With the revised edit guidance and export fix, Sol delivered all 28 in eight calls ($0.32) and Astra in five ($0.66).

A final pair also asked the builders to carry the tested anchors and open joints in their existing round notes. Sol delivered in six calls ($0.1997, 788 pieces), and Astra delivered in five ($0.4393, 790 pieces). Sol used its notes to identify two missing center stations per side. The final runs had roughly 69% and 78% cached input respectively. Two earlier Astra repeat attempts encountered stream errors before receiving the last call's usage. Across all ten attempts, the 52 receipted calls cost $4.3093. The run reservations bound the total at $11.8996, including both missing receipts. All model calls were builder calls.

The check reopened each exported file, ran the physical and assembly checks, compared the inherited geometry and traced each black axle through measured connections in opposite directions to the original cable and deck. The verified edits each delivered 14 per side across three spans. Different valid deck stations produced different part counts.

## Scope

The agent IDs and deterministic delivery rules remain compatible with saved scripts. These numbers describe one repeated edit on one bridge. Provider receipts measure replay usage. The experiment did not measure physical load capacity or the production success rate.

## Where it lives

- [Pip edit rounds](../../backend/fable_agent/lean.py)
- [Pip fitting guidance](../../backend/fable_agent/app.py)
- [LDraw writer](../../backend/fable_agent/kit.py)
