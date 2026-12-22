# Premium reference data

[The original notice](NOTICE.md) and [CC BY-SA 4.0 license](LICENSE-CC-BY-SA-4.0.md) accompany `models.zip`. The ZIP is a snapshot of the [last library before PR #593](https://github.com/for-real-labs/brickbuilder-ai/tree/37e3a31ec2b62734bbb9e15fcd1fdf74a172af46/backend/pip_agent/examples/library). It includes the 1,261 whole models, 15,471 subassemblies, index, links and per-file attribution. The data comes from the LDraw Official Model Repository and Carlos Antelo's descriptions and example atlases. See [SOURCES.md in that revision](https://github.com/for-real-labs/brickbuilder-ai/blob/37e3a31ec2b62734bbb9e15fcd1fdf74a172af46/backend/pip_agent/examples/library/SOURCES.md) or the same file inside the archive. Each script also identifies its author, source, terms and changes. The source terms are separate from the MIT license on BrickBuilder code.

Only Premium reads this archive. Pip opens the index once, uses current descriptions where IDs overlap with the curated library and reads selected examples as text. The old check flags have no authority. Scripts produced by Pip go through the current sandbox, inventory rules and native joint checker. No Nova runtime, connector tables or building guides are included.

Reproduce from the repository root with full Git history and a Git version that supports `archive --mtime`.

```sh
TZ=UTC git archive --format=zip -9 --mtime=2026-12-18T22:13:37Z \
  -o backend/pip_agent/examples/archive/models.zip \
  37e3a31ec2b62734bbb9e15fcd1fdf74a172af46:backend/pip_agent/examples/library
```

The committed ZIP has SHA-256 `f536f8d5e824ac464c1c053789b03ead390d58e288d7036a1442aa3058b9ea28`. Compression may differ between Git versions. The catalog test checks the source and license fields, script sizes, and exclusion of held-out cars. Preserve the source permissions, notices and exclusions when updating the data.
