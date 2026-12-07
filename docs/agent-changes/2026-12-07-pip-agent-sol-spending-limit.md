# Pip removes the default Sol spending cap

Default single-model Pip builds, edits and draft validation can continue after spending $0.40. Pip records model usage and still applies its round, time and per-call token limits. Other model configurations keep their own budgets.

A local regression test charges $3 to the run and verifies the next model call receives its requested token allowance. This change has only been tested locally.
