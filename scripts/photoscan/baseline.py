"""Cache frozen features per part, then fit an MPS linear classifier."""
import argparse
import hashlib
import json
import time
from pathlib import Path

import torch
from PIL import Image
from transformers import Dinov2Model

from .imaging import PREPROCESS
from .model import Classifier, atomic_save, save_bundle, tensor
from .prepare import PILOT, REVISION, render_ids


class RenderSet(torch.utils.data.Dataset):
    def __init__(self, root, parts, count, start=0):
        self.rows = [(root / part / f"{idx}.png", label) for label, part in enumerate(parts)
                     for idx in render_ids(part, count)[start:]]

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, index):
        path, label = self.rows[index]
        with Image.open(path) as image:
            return tensor(image), label


def benchmark(backbone, data, batch, steps):
    loader = torch.utils.data.DataLoader(data, batch_size=batch, drop_last=True)
    if len(loader) < steps + 10:
        raise ValueError("Benchmark needs more prepared renders")
    with torch.inference_mode():
        for i, (images, _) in enumerate(loader):
            backbone(images.to("mps")).last_hidden_state[:, 0]
            torch.mps.synchronize()
            if i == 9:
                start = time.perf_counter()
            if i == steps + 9:
                break
    elapsed = time.perf_counter() - start
    return dict(batch_size=batch, timed_batches=steps, warmup_batches=10,
                elapsed_s=elapsed, images_per_s=steps * batch / elapsed)


def cache_key(backbone, count):
    digest = hashlib.sha256()
    for filename in ["config.json", "model.safetensors"]:
        with (backbone / filename).open("rb") as f:
            digest.update(hashlib.file_digest(f, "sha256").digest())
    digest.update(json.dumps([REVISION, PREPROCESS, count, "cls-render-v1"], sort_keys=True).encode())
    return digest.hexdigest()


@torch.inference_mode()
def extract(backbone, data, batch):
    vectors = []
    for images, _ in torch.utils.data.DataLoader(data, batch_size=batch):
        vectors.append(backbone(images.to("mps")).last_hidden_state[:, 0].cpu())
    return torch.cat(vectors)


def train_head(model, vectors, labels, output, key, epochs):
    head = model.head.to("mps")
    optimizer = torch.optim.AdamW(head.parameters(), lr=0.002)
    checkpoint = output / "linear-last.pt"
    start = 0
    if checkpoint.exists():
        saved = torch.load(checkpoint, weights_only=True, map_location="cpu")
        if (saved["parts"], saved["key"]) != (model.parts, key):
            raise ValueError("Linear resume checkpoint belongs to a different run")
        head.load_state_dict(saved["head"])
        optimizer.load_state_dict(saved["optimizer"])
        start = saved["epoch"]
    for epoch in range(start, epochs):
        generator = torch.Generator().manual_seed(2409 + epoch)
        for ids in torch.randperm(len(labels), generator=generator).split(256):
            optimizer.zero_grad(set_to_none=True)
            logits = head(vectors[ids].to("mps"))
            torch.nn.functional.cross_entropy(logits, labels[ids].to("mps")).backward()
            optimizer.step()
        atomic_save(dict(parts=model.parts, key=key, epoch=epoch+1,
                         head=head.state_dict(), optimizer=optimizer.state_dict()), checkpoint)
    save_bundle(model, output / "baseline.pt", feature_key=key, per_part=len(labels)//len(model.parts), epochs=max(start, epochs))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--per-part", type=int, default=100, choices=range(1, 401), metavar="1..400")
    parser.add_argument("--batch", type=int, default=16)
    parser.add_argument("--epochs", type=int, default=24)
    parser.add_argument("--benchmark", type=int, metavar="BATCHES")
    args = parser.parse_args()
    torch.manual_seed(2409)
    parts = PILOT.read_text().split()
    if args.all:
        metadata = json.loads((args.root / "parquet/dataset.json").read_text())
        parts = sorted(metadata["cardData"]["dataset_info"]["features"][1]["dtype"]["class_label"]["names"].values())
    output = args.root / f"run-{len(parts)}-{args.per_part}"
    source = args.root / "dinov2-small"
    backbone = Dinov2Model.from_pretrained(source).eval().to("mps").requires_grad_(False)
    renders = args.root / "renders"
    if args.benchmark:
        result = benchmark(backbone, RenderSet(renders, parts, args.per_part), args.batch, args.benchmark)
        print(json.dumps(result), flush=True)
        return
    key = cache_key(source, args.per_part)
    cache = args.root / "features" / key
    # Expanded samples retain their original order, so cached smaller runs are
    # exact prefixes. Standard pilot/scale sizes can share all existing vectors.
    smaller_caches = [args.root / "features" / cache_key(source, n)
                      for n in (200, 100, 50) if n < args.per_part]
    vectors = []
    for part in parts:
        path = cache / f"{part}.pt"
        if not path.exists():
            prefix = torch.empty(0, backbone.config.hidden_size)
            for smaller in smaller_caches:
                candidate = smaller / path.name
                if candidate.exists():
                    prefix = torch.load(candidate, weights_only=True)
                    break
            new_views = RenderSet(renders, [part], args.per_part, start=len(prefix))
            atomic_save(torch.cat([prefix, extract(backbone, new_views, args.batch)]), path)
        vectors.append(torch.load(path, weights_only=True))
    labels = torch.arange(len(parts)).repeat_interleave(args.per_part)
    model = Classifier(backbone, parts)
    train_head(model, torch.cat(vectors), labels, output, key, args.epochs)
    print(output / "baseline.pt")


if __name__ == "__main__":
    main()
