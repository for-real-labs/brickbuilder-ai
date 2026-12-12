import csv
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from transformers import Dinov2Config, Dinov2Model

from scripts.photoscan.baseline import RenderSet
from scripts.photoscan.evaluate import brickognize, calibrate, evaluate, read_manifest
from scripts.photoscan.imaging import PREPROCESS, fit_crop
from scripts.photoscan.model import Classifier, load_bundle, predict, recognize, save_bundle
from scripts.photoscan.prepare import PILOT, render_ids


class TestClassifier(unittest.TestCase):
    def test_aspect_ratio_and_transparency(self):
        image = Image.new("RGBA", (40, 20), (255, 0, 0, 255))
        image.putpixel((20, 10), (0, 0, 0, 0))
        result = fit_crop(image)
        self.assertEqual(result.size, (224, 224))
        self.assertEqual(result.getpixel((112, 40)), (255, 255, 255))
        self.assertEqual(result.getpixel((60, 100)), (255, 0, 0))
        self.assertGreater(result.getpixel((114, 114))[1], 200)

    def test_nested_balanced_sample(self):
        parts = PILOT.read_text().split()
        self.assertEqual(len(set(parts)), 100)
        for part in parts:
            sample = render_ids(part, 100)
            self.assertEqual(sample, render_ids(part, 200)[:100])
            self.assertEqual(len(set(sample)), 100)
            self.assertTrue(set(sample) <= set(range(400)))

    def test_expanding_a_cached_render_set_only_reads_new_views(self):
        root = Path("renders")
        first = RenderSet(root, ["3001"], 100).rows
        extra = RenderSet(root, ["3001"], 200, start=100).rows
        self.assertEqual(first + extra, RenderSet(root, ["3001"], 200).rows)
        self.assertFalse(set(first) & set(extra))

    def test_standalone_inference(self):
        parts = [f"p{i}" for i in range(7)]
        model = Classifier(Dinov2Model(Dinov2Config(hidden_size=16, num_hidden_layers=1,
                           num_attention_heads=2, image_size=224, patch_size=16)), parts).eval()
        with tempfile.TemporaryDirectory() as temp:
            image = Path(temp) / "crop.png"
            Image.new("RGB", (10, 20)).save(image)
            path = Path(temp) / "bundle.pt"
            save_bundle(model, path, threshold=0.7)
            copy, saved = load_bundle(path, "cpu")
            actual = predict(copy, saved["preprocessing"], image, "cpu")
            self.assertEqual(actual, predict(model, PREPROCESS, image, "cpu"))
            self.assertEqual(len(actual), 5)
            self.assertEqual(saved["threshold"], 0.7)
            self.assertLessEqual(sum(x["score"] for x in actual), 1.00001)

    def test_single_piece_decision(self):
        ranked = [dict(part_id="3001", score=.75), dict(part_id="3002", score=.2)]
        with patch("scripts.photoscan.model.predict", return_value=ranked):
            for threshold, expected_id in [(.75, "3001"), (.8, None), (None, None)]:
                with self.subTest(threshold=threshold):
                    result = recognize(None, dict(preprocessing=PREPROCESS, threshold=threshold),
                                       Path("one-piece.jpg"), "cpu")
                    self.assertEqual(result, dict(part_id=expected_id, score=.75,
                                                  unknown=expected_id is None))

    def test_reject_split_leak(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "labels.csv"
            with path.open("w", newline="") as f:
                writer = csv.writer(f)
                writer.writerows([["path", "session", "split", "part_id"],
                                  ["a.jpg", "one", "validation", "3001"],
                                  ["b.jpg", "one", "test", "3001"]])
            with self.assertRaisesRegex(ValueError, "crosses"):
                read_manifest(path)

    def test_brickognize_receives_crop_mime_and_caches_response(self):
        with tempfile.TemporaryDirectory() as temp, patch("requests.Session.post") as post:
            root = Path(temp)
            path = root / "crop.jpg"
            Image.new("RGB", (30, 20)).save(path)
            post.return_value.status_code = 200
            post.return_value.json.return_value = {"items": [{"type": "part", "id": "3001", "score": .8}]}
            rows = [dict(path=path, session="a", part_id="3001")]
            first = brickognize(rows, root / "cache")
            self.assertEqual(first, brickognize(rows, root / "cache"))
            post.assert_called_once()
            self.assertEqual(post.call_args.kwargs["files"]["query_image"],
                             ("crop.jpg", path.read_bytes(), "image/jpeg"))

    def test_threshold_and_denominators(self):
        def row(truth, *candidates):
            return dict(truth=truth, ms=10, candidates=[
                dict(part_id=k, score=v) for k, v in candidates])
        known = ["a", "b"]
        records = [row("a", ("a", .9)), row("b", ("a", .6), ("b", .4)),
                   row("outside", ("a", .7)), row("other", ("other", .95))]
        threshold = calibrate(records, known)
        self.assertEqual(threshold, .9)
        metrics = evaluate(records, known, threshold)
        self.assertEqual(metrics["known_top1"], .5)
        self.assertEqual(metrics["known_top5"], 1.)
        self.assertEqual(metrics["review"], 3)
        self.assertEqual(metrics["confidently_wrong"], 0)
        self.assertEqual(metrics["raw_wrong_at_0_8"], 0)
        self.assertEqual(metrics["all_top1"], .5)
        self.assertEqual(evaluate(records, known, .6)["confidently_wrong"], 2)


if __name__ == "__main__":
    unittest.main()
