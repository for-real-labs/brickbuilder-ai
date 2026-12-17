# Contributing Pip fixes

Follow the [recipe contribution guide](README.md) when adding a construction fix. Start with the user's words, the condition you can measure on the selected revision, and the geometry that would demonstrate a repair.

Put construction steps in the public recipe. For a supported measurement, add a matching catalogue rule and copy the [regression example](../../tests/fixtures/pip_recipe_targets/pinned_hanger/). Keep part names and model-specific instructions in the recipe files. If the physical checker needs a new capability, test the measurement independently before using it to choose an edit target.
