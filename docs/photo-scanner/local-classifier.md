# Local PhotoScan classifier evaluation

The fine-tuned 100-part pilot produced a five-ID shortlist in 13.3 ms per crop. Its first choice was correct for 19 of 92 in-catalog test crops, compared with 63 for Brickognize. The validation-selected pilot threshold sent every test crop to review. At 1,000 parts, the fine-tuned model accepted 11 of 154 test crops and got eight of those IDs wrong. These results favor retaining Brickognize for app recognition.

## Held-out results

All three recognizers saw the same 154 scanner crops. Top-1 and top-5 use only crops with a verified ID in the evaluated catalog. Wrong at 0.8 counts raw incorrect first choices across all 154 crops. Models have different score scales. Review and accepted-error counts use each model’s own validation-selected threshold. Latency is the median for a single crop. Local timing uses a warm, resident model and includes image loading. Held-out Brickognize timing includes the upload, service response and a fresh HTTP session per crop.

### 100 parts

Known IDs account for 92 of the 154 crops.

| Recognizer | Top-1 | Top-5 | Median ms | Wrong at 0.8 | Sent to review | Accepted wrong |
|---|---:|---:|---:|---:|---:|---:|
| Frozen DINOv2 | 17.4% | 48.9% | 13.1 | 60 | 154 | 0 |
| Last two blocks tuned | 20.7% | 57.6% | 13.3 | 73 | 154 | 0 |
| Brickognize | 68.5% | 69.6% | 506.5 | 9 | 89 | 2 |

Both local models sent every crop to review. Brickognize’s threshold of 0.536899 left at least one crop for review in 15 of 18 held-out capture groups.

### 1,000 parts

Known IDs account for 132 of the 154 crops.

| Recognizer | Top-1 | Top-5 | Median ms | Wrong at 0.8 | Sent to review | Accepted wrong |
|---|---:|---:|---:|---:|---:|---:|
| Frozen DINOv2 | 12.1% | 30.3% | 14.3 | 67 | 154 | 0 |
| Last two blocks tuned | 13.6% | 32.6% | 13.8 | 58 | 143 | 8 |
| Brickognize | 77.3% | 78.0% | 506.5 | 9 | 59 | 1 |

The frozen model sent every crop to review. The fine-tuned threshold was 0.995956, and all 18 capture groups still had at least one crop for review. Brickognize’s threshold of 0.691768 left crops for review in 15 groups.

## Data and selection

A native arm64 Python 3.12.9 environment on an Apple M1 Max with 32 GiB unified memory ran PyTorch in float32 on MPS. Batch 8 passed a forward and optimizer check before the full render download began. Batch 16 passed the same check after memory pressure stayed normal. The frozen features came from the DINOv2 Small CLS token. Each of the 1,000 part IDs had 100 seeded views, with 10,000 of those views forming the 100-part pilot. Linear training used 24 epochs. Partial fine-tuning used three epochs, batch 16, a backbone learning rate of 0.00001 and a head learning rate of 0.0001. Checkpoints were selected on in-catalog validation top-1.

The 126 public camera photos came from 42 part-specific capture groups. The same part group and every crop from its original photos stayed in one split. A local SAM 3 implementation used the scanner’s LEGO piece prompt on whole frames resized to at most 1,000 pixels. PhotoScan’s own mask-to-crop function created the white-backed JPEGs. This evaluates recognition of detected crops on tabletop photographs. Coverage of production lighting, segmentation failures and pile photographs remains unmeasured.

A seeded sample capped each part at 10 detections. The 318 candidate crops were visually reviewed against source part IDs before model scoring. Fifteen ambiguous fragments or decorated variants were excluded. The resulting 303 labels span 36 groups and 105 original photos. Validation has 149 crops across 18 groups, including 35 partials. Test has 154 crops across 18 other groups, including 26 partials. Six source groups yielded no selected detections.

Camera photographs by Tomasz Maria Boiński and Sławomir Zaraziński were oriented, resized, segmented and cropped. [Tagged images with LEGO bricks part 2](https://doi.org/10.34808/7kk9-tn08) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

Synthetic renders came from [LegoBricks](https://huggingface.co/datasets/pvrancx/legobricks). The encoder came from [DINOv2 Small](https://huggingface.co/facebook/dinov2-small).

- For 100 parts, validation top-1 went from 11.3% frozen to 17.5% after fine-tuning.
- For 1,000 parts, validation top-1 went from 9.3% frozen to 8.5% after fine-tuning.

The warm frozen-feature benchmark included PNG loading and normalization. It ran 300 batches of 16 at 118.2 images/s after 10 warm-up batches. Partial-training benchmarks used the same warm-up and timed 300 batches. Pilot batch 8 reached 64.4 images/s, and full-catalog batch 16 reached 135.0 images/s.

Doubling the pilot sample to 200 renders per part lowered frozen validation top-1 from 11.3% to 9.3% and left top-5 at 47.4%. The full training run therefore used 100 renders per part. The fine-tuned pilot and frozen 1,000-part baseline had the higher validation top-1 in their respective catalogs.
