"""Tune the final two DINOv2 blocks and select an epoch on real validation crops."""
import argparse
import hashlib
import json
import time
from pathlib import Path

import torch

from .baseline import RenderSet
from .evaluate import read_manifest, timed_local
from .model import atomic_save, load_bundle, save_bundle


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("renders", type=Path)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--epochs", type=int, default=3)
    parser.add_argument("--batch", type=int, choices=(8, 16), default=8)
    parser.add_argument("--benchmark", type=int, help="Time training batches and discard the updates")
    args = parser.parse_args()
    rows = [r for r in read_manifest(args.manifest) if r["split"] == "validation"]
    output = args.baseline.parent
    model, bundle = load_bundle(args.baseline)
    known = [r for r in rows if r["part_id"] in model.parts]
    if not known:
        raise ValueError("Need labeled in-catalog validation crops")
    model.backbone.requires_grad_(False)
    blocks = model.backbone.encoder.layer[-2:].requires_grad_(True)
    optimizer = torch.optim.AdamW([{"params": blocks.parameters(), "lr": 1e-5},
                                   {"params": model.head.parameters(), "lr": 1e-4}])
    count = bundle["metadata"]["per_part"]
    dataset = RenderSet(args.renders, model.parts, count)
    with args.baseline.open("rb") as f:
        fingerprint = hashlib.file_digest(f, "sha256")
    fingerprint.update(str(args.batch).encode())
    for row in rows:
        fingerprint.update(json.dumps([row["session"], row["part_id"], str(row["path"])]).encode())
        fingerprint.update(row["path"].read_bytes())
    run_id = fingerprint.hexdigest()
    trainable = {name: param for name, param in model.named_parameters() if param.requires_grad}
    start, best = 0, -1.0
    resume = output / "finetune-last.pt"
    if resume.exists() and not args.benchmark:
        state = torch.load(resume, weights_only=True, map_location="cpu")
        if state["run_id"] != run_id:
            raise ValueError("Incompatible fine-tuning resume checkpoint")
        model.load_state_dict(state["weights"], strict=False)
        optimizer.load_state_dict(state["optimizer"])
        start, best = state["epoch"], state["best"]
    for epoch in range(start, args.epochs):
        model.eval()
        blocks.train()
        model.head.train()
        generator = torch.Generator().manual_seed(1234 + epoch)
        loader = torch.utils.data.DataLoader(dataset, batch_size=args.batch, shuffle=True, generator=generator)
        if args.benchmark and len(loader) < args.benchmark + 10:
            raise ValueError("Too few batches to benchmark")
        for i, (images, labels) in enumerate(loader):
            optimizer.zero_grad(set_to_none=True)
            logits = model(images.to("mps"))
            loss = torch.nn.functional.cross_entropy(logits, labels.to("mps"))
            loss.backward()
            optimizer.step()
            if args.benchmark:
                torch.mps.synchronize()
                if i == 9:
                    started = time.perf_counter()
                if i == args.benchmark + 9:
                    elapsed = time.perf_counter() - started
                    print(json.dumps(dict(batch_size=args.batch, timed_batches=args.benchmark,
                                          elapsed_s=elapsed, images_per_s=args.benchmark*args.batch/elapsed)))
                    return
        model.eval()
        predictions = timed_local(model, bundle["preprocessing"], known)
        accuracy = sum(r["candidates"][0]["part_id"] == r["truth"] for r in predictions) / len(known)
        if accuracy > best:
            best = accuracy
            save_bundle(model, output / "finetuned.pt", validation_top1=best, epoch=epoch+1,
                        feature_key=bundle["metadata"]["feature_key"], per_part=count)
        atomic_save(dict(run_id=run_id, epoch=epoch+1, best=best,
                         weights={k: v.detach().cpu() for k, v in trainable.items()},
                         optimizer=optimizer.state_dict()), resume)
        print(json.dumps(dict(epoch=epoch+1, validation_top1=accuracy, best=best)), flush=True)


if __name__ == "__main__":
    main()
