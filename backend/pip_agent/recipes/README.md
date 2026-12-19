# Contribute a Pip construction fix

Start with a short description someone else can test. For the bridge, a user calls the uprights “beams.” On the selected revision the hangers touch the roadway but miss the cable. A successful repair seats each hanger at both ends. “Fix the girders underneath the roadway” is a different request.

| What the fix needs | Where it goes |
| --- | --- |
| A worked way to build the component | `<name>.py`. Describe the user's problem in the module docstring. Show how to build and check one complete unit before repeating it. Semantic search reads the docstring. |
| Help choosing a component for a broad edit | `<name>.target.json` beside the recipe, when an existing measurement covers the problem. Pip discovers the matching files at startup. |
| A new kind of physical evidence | Implement and test the measurement in the physical checker first. For example, verifying that a crane can rotate needs a motion check. Then expose that measurement to catalogue rules and add an example below. |

## Add a Pip recipe

Add a public Python file such as `hinged_jaw.py` in this directory. Use an underscore prefix for private utilities. In the module docstring, name the kind of model, the component the recipe changes, and the problem a user would describe in their own words. Include a nearby edit the recipe does not address if the distinction is easy to miss. Put the worked build script below the docstring. The [pinned hanger recipe](pinned_hanger.py) is a complete example.

Test the construction with real parts and the physical checker. Check that an open-ended request gets the recipe in the first builder prompt. Try changing an adjacent component or only its color to check for false matches. The [real-part fitting tests](../../tests/test_pip_helpers_real.py) and [Pip recipe retrieval tests](../../tests/test_pip_agent_lean.py) show both checks.

## How Pip finds recipes

Pip discovers the public Python files in this directory at startup. Each filename
supplies its lookup name (`hinged_jaw.py` becomes `hinged jaw recipe`), and the
module docstring tells search when to use it.

- A generation searches the user's brief. A photo-only generation also searches
  a short description of the photo's subject and construction. An edit searches the current request
  with the selected model's title and section labels. Pip can adapt individual
  parts or steps from the matching recipe.
- Validation searches the selected draft's archived physical findings with its
  title and section labels. The builder gets the fresh checker result after
  loading the geometry. The archived report stays useful for choosing recipes
  whose repair may already have run during loading.
- Jev scores the descriptions once per request. Explicit names, matching
  measurement rules, and local topic and intent matches can work without Jev.
  The matches and their search usage are recorded in the run's `recipe_search`.
  Worked code is included in Pip's builder prompt.

| Recipe | Construction |
| --- | --- |
| [Wheel arch](wheel_arch.py) | Mount curved fenders around a rolling tire and blend them into sloped bodywork. See the [Corvette fit and Brickwith fallback](wheel_arch.md). |
| [Engine compartment](engine_compartment.py) | Place visible air intakes on powered vehicles with reserved wall openings and exposed roof studs. |
| [Waterline bow](waterline_bow.py) | Hulls, deckhouses, paired derricks and marked flight decks. |
| [Polar-class cutter](polar_class_cutter.py) | A checked station-by-station layout for the named heavy icebreakers. |
| [Cable splice](cable_splice.py) | Join adjacent angled Technic axle runs. |
| [Pinned pylon](pinned_pylon.py) | Build a narrow roof support with rigid 5-12-13 and 6-8-10 braces. |
| [Pinned hanger](pinned_hanger.py) | Seat a bridge hanger at the deck and cable. |
| [Attached diorama details](attached_diorama_details.py) | Seat small details and translucent effects on the terrain or figure core. |
| [Sculpted diorama figures](sculpted_diorama_figures.py) | Add distinguishable silhouettes and surface detail using measured stud mounts. |

Run `pytest -q tests/test_pip_agent_lean.py tests/test_pip_recipe_targets.py` from
`backend/` to check retrieval and exercise worked examples with the official
LDraw parts library.

A worked example may start with `# include: <catalogue name>` when it uses another recipe’s callable functions. Retrieving that example also supplies its definitions-only dependency. When the example defines a callable assembly, its include freezes both sources and Pip sees the outer interface. A raw worked example instead shows its short placement script. For a whole-model example that only fits particular named subjects, use a `# subjects:` line listing their names or identifiers, separated by commas. Add a one-line callable example with `# start:` to give a matching new build a runnable starting script. For a named starter with a distinctive default variant, an optional `# starter cues:` line lists comma-separated phrases that must all appear in the brief before Pip loads and checks the default. Text-only new builds without an inventory or part limit can use this starting point. Generic component recipes stay eligible across subjects. Search keeps the top three optional semantic suggestions, along with named blueprints, explicitly identified repairs and the definitions they require.

## Copy a measured fix

The existing measurement finds repeated assemblies attached at one end that miss the other. Copy the [hanger rule](pinned_hanger.target.json) and the [three-file example](../../tests/fixtures/pip_recipe_targets/pinned_hanger/), using your recipe's filename stem for both. For example, a display stand could use this rule.

```json
{
  "aliases": ["braces", "supports"],
  "members": ["braces"],
  "first_anchor": ["base"],
  "second_anchor": ["arch"],
  "instruction": "Fit one brace between the base and the arch, check both ends, then repeat it on the remaining braces."
}
```

Use everyday component names for the aliases. The shared matcher accepts broad requests such as “fix the braces” and “make the supports more realistic.” For the other three lists, use words from actual section names in the exported model. Exactly one member section must match. More than half its connected assemblies must touch the first anchor and lack a measured connection to the second. If two rules qualify, Pip leaves the choice open. A fresh edit gets a fresh measurement.

## Show the rule works

Under `backend/tests/fixtures/pip_recipe_targets/<name>/`, add these three files.

| File | What to put in it |
| --- | --- |
| `broken.ldr` | A small, flat model with named sections and the actual missing joint. |
| `repaired.ldr` | The same example with the physical joint repaired. Keep the section names. |
| `case.json` | The broad `request`, its `expected_section`, and an explicit `other_request` that should bypass this repair. |

The shared test discovers each rule and runs all three cases. It checks that the broken model selects the intended fix from the catalogue, that the repaired model passes the physical checks and stops triggering it, and that the explicit request takes priority. The [real-part construction tests](../../tests/test_pip_helpers_real.py) show how to check that the proposed build seats every required joint. The hanger example uses a ten-piece assembly with the cable moved out of its connector in the broken version.

Run from the backend directory with the official LDraw library installed.

```sh
uv run --group dev pytest -q tests/test_pip_recipe_targets.py
```

The pull request's physical regression job runs this same test with the official parts library. This check uses no paid model calls.
