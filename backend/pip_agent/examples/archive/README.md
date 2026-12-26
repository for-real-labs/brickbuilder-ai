# Pip Premium reference sets

Pip Premium reads the index of 1,525 sets and 17,162 sections from `models.zip`. It opens individual MPDs on demand as **data only**. The [notice](NOTICE.md) and [CC BY-SA 4.0 license](LICENSE-CC-BY-SA-4.0.md) apply to the reference data independently of the application license.

The archive replaces the former flattened script examples with nested MPDs for inspection, rendering and measurement. Build from `backend/` with the [pinned annotated data](https://github.com/jjohnson5253/ldraw-nova/tree/54e8ddf0e3a3f9b18cf80ef91487411495bb5d5b/data/models-annotated). Preserve the existing set links.

```sh
unzip -p pip_agent/examples/archive/models.zip omr-links.json > /tmp/omr-links.json
PYTHONPATH=. uv run python scripts/build_premium_references.py \
  /path/to/ldraw-nova/data/models-annotated pip_agent/examples/archive/models.zip /tmp/omr-links.json
```

The packer skips held-out vehicle sets, files over the workspace size limit, unlicensed sections, models with incompatible terms and models it cannot expand. It drops embedded part definitions to use the installed LDraw meshes. The links come from the original [archived library](https://github.com/for-real-labs/brickbuilder-ai/tree/37e3a31ec2b62734bbb9e15fcd1fdf74a172af46/backend/pip_agent/examples/library).

## Measured connection hints

`connections.csv` indexes pairs of stocked parts in non-root sections of
`models.zip`. The same [notice](NOTICE.md) and CC BY-SA 4.0 terms apply.
Each row gives a shelf key, zero-based section ordinal in the packaged index,
fit type, two part IDs, whether a plate mount was found, and section size.
The file stores no placements. The first row binds the lookup to the exact
archive bytes. Regenerate from `backend/` with the local LDraw library and
supplier snapshot available.

```sh
PYTHONPATH=. uv run python scripts/build_premium_connections.py
```

The lookup suggests candidates for further measurement. It neither certifies
the surrounding source assembly nor changes the physical checks.
