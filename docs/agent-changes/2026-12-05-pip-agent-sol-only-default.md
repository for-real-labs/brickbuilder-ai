# Pip keeps hosted repairs on Sol by default

Default hosted Pip builds and edits use GPT-6.2 Sol for every builder round, including repeated attempts to repair a joint or a request for a different construction. Pip keeps its existing agent ID, physical checks, and round limits of six for edits and twelve for new builds. Explicit model selection still runs the selected model.

Six recent bridge experiments with automatic handoff available used 49 Sol builder calls and zero Astra calls. A separate live edit used Astra once at an estimated cost of $0.2852 out of $0.5987 for the entire edit. That edit passed its physical checks. Its outcome and total cost with Sol on the fourth round are unknown.

An offline regression exercises two unsuccessful Sol repairs at the same connection and verifies that Sol can complete the edit in the following rounds. The [hosted routing configuration](../../backend/src/requests/fableToBricks.py) treats an unset value or `PIP_ESCALATION_MODE=off` as single-model routing. The `handoff` and `finish` modes are available for explicit comparisons.
