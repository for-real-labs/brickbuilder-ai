"""Verify the actual fine-tuning path before fetching any renders."""
import json
import platform
import sys
from pathlib import Path

import torch
from transformers import Dinov2Model


def run(backbone, batch_size):
    if (platform.machine(), sys.version_info[:2]) != ("arm64", (3, 12)):
        raise RuntimeError("Use native arm64 Python 3.12")
    if not torch.backends.mps.is_available():
        raise RuntimeError("PyTorch MPS is unavailable")
    model = Dinov2Model.from_pretrained(backbone).to("mps").requires_grad_(False)
    model.encoder.layer[-2:].requires_grad_(True)
    head = torch.nn.Linear(model.config.hidden_size, 100).to("mps")
    optimizer = torch.optim.AdamW([
        {"params": model.encoder.layer[-2:].parameters(), "lr": 1e-5},
        {"params": head.parameters(), "lr": 1e-4},
    ])
    images = torch.randn(batch_size, 3, 224, 224, device="mps")
    before = head.weight.detach().clone()
    logits = head(model(images).last_hidden_state[:, 0])
    loss = torch.nn.functional.cross_entropy(logits, torch.arange(batch_size, device="mps") % 100)
    loss.backward()
    optimizer.step()
    torch.mps.synchronize()
    if not torch.isfinite(loss) or torch.equal(before, head.weight):
        raise RuntimeError("Training step failed")
    print(json.dumps(dict(mps_available=True, device=str(logits.device), dtype=str(logits.dtype),
                          batch=batch_size, loss=loss.item(), torch=torch.__version__,
                          driver_mb=torch.mps.driver_allocated_memory() // 2**20)))


if __name__ == "__main__":
    run(Path(sys.argv[1]), int(sys.argv[2]) if len(sys.argv) > 2 else 8)
