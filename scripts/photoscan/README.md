# Local PhotoScan part recognition

Run these commands from the repository root on Apple Silicon. Put large files outside the worktree. The training and evaluation commands run independently of the web and mobile apps. See the [held-out comparison](../../docs/photo-scanner/local-classifier.md) for measured accuracy, latency and review rates.

```sh
uv venv --python python3.12 .venv
uv pip install --python .venv/bin/python -r scripts/photoscan/requirements.txt
source .venv/bin/activate
export SCAN_ROOT="$HOME/brickbuilder-photoscan"
python -m scripts.photoscan.download "$SCAN_ROOT"
python -m scripts.photoscan.prepare "$SCAN_ROOT/parquet" "$SCAN_ROOT/renders"
python -m scripts.photoscan.baseline "$SCAN_ROOT"
```

The download checks a float32 DINOv2 optimizer step on MPS first. Preparation draws 100 views per part from the 400 available, using a deterministic shuffle per part ID. The pilot includes 100 explicit IDs in `pilot.txt`. White padding preserves the crop's aspect ratio at 224 × 224. The classifier consumes normalized RGB and the DINOv2 CLS embedding. Frozen features are cached per part under a key derived from the backbone, preprocessing and sample count. The standalone checkpoint includes the encoder, linear head, part-ID order, preprocessing and review threshold.

## Real-photo validation and test

Use a CSV with columns `path,session,split,part_id`. Paths are relative to the CSV. Assign each complete scan session to either `validation` or `test`. Enter the verified part ID even for out-of-catalog pieces. Exclude visually unresolved identities from accuracy and record them separately. Keep all views from one capture session together. Labels are independent of model predictions.

```sh
pilot="$SCAN_ROOT/run-100-100"
labels="$SCAN_ROOT/real/labels.csv"
python -m scripts.photoscan.finetune "$pilot/baseline.pt" "$SCAN_ROOT/renders" "$labels" --batch 8
python -m scripts.photoscan.evaluate "$labels" "$pilot/comparison" \
    "$pilot/baseline.pt" "$pilot/finetuned.pt" --brickognize --test
python -m scripts.photoscan.model "$pilot/comparison/baseline-calibrated.pt" /path/to/crop.jpg
```

Fine-tuning updates the last two blocks at 0.00001 and the head at 0.0001. It keeps the epoch with the best in-catalog real-validation top-1 accuracy. Start with batch 8. Use batch 16 when the memory-pressure check and smoke test allow it. Re-running a training command in the same output directory resumes from the last completed epoch. Use a separate run directory for a new fine-tuning configuration.

Give the recognizer one photo cropped to a single piece. It returns one part ID when the best match meets the checkpoint threshold. Otherwise it returns `part_id: null` and `unknown: true`. The score is the highest softmax score for that crop. A raw checkpoint sends all predictions to review until calibration. Each recognizer gets a separate threshold maximizing the equally weighted average of correct in-catalog acceptance and outside-catalog rejection on validation. If validation favors sending every crop to review, the selected threshold is just above 1.0. A Brickognize top candidate outside the catalog goes to review. The comparison reports how many sessions contain a review crop, exact ID top-1/top-5 for the in-catalog subset and for all crops, the number of accepted incorrect IDs, wrong raw predictions scoring at least 0.8, review coverage and elapsed single-crop latency. Live Brickognize results are cached per crop with their original network latency. Omit `--test` during development. Only include it after locking settings.

## Scaling

```sh
python -m scripts.photoscan.prepare "$SCAN_ROOT/parquet" "$SCAN_ROOT/renders" --all
python -m scripts.photoscan.baseline "$SCAN_ROOT" --all --benchmark 300
python -m scripts.photoscan.baseline "$SCAN_ROOT" --all
```

Use `--per-part 200` on both preparation and baseline training to double the sample. The first 100 views are retained. The matching run directory becomes `run-1000-200`. If pilot fine-tuning improves real validation, benchmark the larger training run with `finetune --benchmark 300` before training. Classifier fitting and partial fine-tuning both checkpoint after each epoch.

The renders come from [pvrancx/legobricks](https://huggingface.co/datasets/pvrancx/legobricks). The backbone comes from [facebook/dinov2-small](https://huggingface.co/facebook/dinov2-small). Exact IDs distinguish visually similar mold variants.
