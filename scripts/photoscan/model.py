"""DINOv2 crop classifier and a self-contained inference checkpoint."""
import argparse
import json
import os
import tempfile
from pathlib import Path

import numpy as np
import torch
from PIL import Image
from transformers import Dinov2Config, Dinov2Model

from .imaging import PREPROCESS, fit_crop


def tensor(image, settings=PREPROCESS):
    pixels = np.asarray(image, dtype=np.float32) * np.float32(settings["scale"])
    pixels -= np.asarray(settings["mean"], dtype=np.float32)
    pixels /= np.asarray(settings["std"], dtype=np.float32)
    return torch.from_numpy(pixels).permute(2, 0, 1)


def load_crop(path, settings=PREPROCESS):
    with Image.open(path) as image:
        return tensor(fit_crop(image, settings), settings)


class Classifier(torch.nn.Module):
    def __init__(self, backbone, parts):
        super().__init__()
        self.backbone = backbone
        self.parts = list(parts)
        self.head = torch.nn.Linear(backbone.config.hidden_size, len(parts))

    def forward(self, images):
        return self.head(self.backbone(images).last_hidden_state[:, 0])


def atomic_save(data, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        temp = Path(f.name)
    try:
        torch.save(data, temp)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def save_bundle(model, path, threshold=None, **metadata):
    atomic_save(dict(config=model.backbone.config.to_dict(), parts=model.parts,
                     preprocessing=PREPROCESS, threshold=threshold, metadata=metadata,
                     weights={k: v.detach().cpu() for k, v in model.state_dict().items()}), path)


def load_bundle(path, device="mps"):
    bundle = torch.load(path, map_location="cpu", weights_only=True)
    model = Classifier(Dinov2Model(Dinov2Config.from_dict(bundle["config"])), bundle["parts"])
    model.load_state_dict(bundle["weights"])
    return model.eval().to(device), bundle


@torch.inference_mode()
def predict(model, settings, path, device):
    scores = model(load_crop(path, settings).unsqueeze(0).to(device)).softmax(1)[0]
    values, indices = scores.topk(min(5, len(model.parts)))
    return [dict(part_id=model.parts[i], score=v) for i, v in zip(indices.tolist(), values.tolist())]


def recognize(model, bundle, crop, device):
    best = predict(model, bundle["preprocessing"], crop, device)[0]
    threshold = bundle["threshold"]
    unknown = threshold is None or best["score"] < threshold
    return dict(part_id=None if unknown else best["part_id"], score=best["score"], unknown=unknown)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkpoint", type=Path)
    parser.add_argument("crop", type=Path)
    args = parser.parse_args()
    model, bundle = load_bundle(args.checkpoint)
    print(json.dumps(recognize(model, bundle, args.crop, "mps"), indent=2))


if __name__ == "__main__":
    main()
