"""Compare glove-check localization on tight and wider views of the same annotated hand.

This development diagnostic uses SH17 training-split images. It does not evaluate
refinery performance. No generated crops are retained or used for training.
"""

from __future__ import annotations

import argparse
import csv
import json
import tempfile
from collections import Counter
from pathlib import Path

from PIL import Image, ImageOps

from shms.detection.base import Box, DetectorResult
from shms.detection.rules import hazards_from_boxes
from shms.detection.yolo import YoloDetector
from shms.taxonomy import file_digest

from .sh17 import find_layout, read_boxes, read_list

ROOT = Path(__file__).resolve().parent
MANIFEST = ROOT / "data/sh17_dev_manifest.csv"
PROTOCOL = "sh17-development-hand-framing-v1"


def pixels(box: Box, width: int, height: int) -> tuple[float, float, float, float]:
    return box.x1 * width, box.y1 * height, box.x2 * width, box.y2 * height


def choose_target(boxes: list[Box], size: tuple[int, int]) -> tuple[str, Box] | None:
    """One target per source. Prefer gloves to retain rare covered controls."""
    bare = [b for s in hazards_from_boxes(boxes) if s.code == "no_gloves" for b in s.evidence]
    for label, candidates in (("annotated_glove", [b for b in boxes if b.label == "gloves"]), ("reference_bare", bare)):
        for b in sorted(candidates, key=lambda item: -item.area):
            x1, y1, x2, y2 = pixels(b, *size)
            if min(x2 - x1, y2 - y1) >= 24:
                return label, b
    return None


def framed(image: Image.Image, target: Box, mode: str) -> tuple[Image.Image, Box]:
    """Crop around the annotated object and transform its box into the new view."""
    x1, y1, x2, y2 = pixels(target, *image.size)
    factor = 3.0 if mode == "wider" else 1.25
    dx, dy = (factor - 1) * (x2 - x1) / 2, (factor - 1) * (y2 - y1) / 2
    left, top = max(0, round(x1 - dx)), max(0, round(y1 - dy))
    right, bottom = min(image.width, round(x2 + dx)), min(image.height, round(y2 + dy))
    result = image.crop((left, top, right, bottom))
    xpad = ypad = 0
    if mode == "padded":
        xpad, ypad = result.width // 2, result.height // 2
        result = ImageOps.expand(result, (xpad, ypad), fill=(114, 114, 114))
    local = Box(
        target.label,
        1,
        (x1 - left + xpad) / result.width,
        (y1 - top + ypad) / result.height,
        (x2 - left + xpad) / result.width,
        (y2 - top + ypad) / result.height,
    )
    return result, local


def matches(a: Box, b: Box) -> bool:
    intersection = max(0, min(a.x2, b.x2) - max(a.x1, b.x1)) * max(0, min(a.y2, b.y2) - max(a.y1, b.y1))
    union = a.area + b.area - intersection
    return union > 0 and intersection / union >= 0.30


def outcome(result: DetectorResult, target: Box) -> str:
    if result.error:
        raise RuntimeError(f"Detector failed: {result.error}")
    if any(matches(target, b) for s in result.suggestions if s.code == "no_gloves" for b in s.evidence):
        return "missing_glove_suggested"
    if any(matches(target, b) for b in result.visible_parts.get("no_gloves", [])):
        return "hand_assessed_without_alert"
    return "no_matching_hand_assessment"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True, help="Unpacked SH17 directory")
    parser.add_argument("--weights", type=Path, default=Path("models/sh17_yolo9e.pt"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    layout = find_layout(args.root)
    with MANIFEST.open() as f:
        names = [r["image"] for r in csv.DictReader(f)]
    if not layout.train_list or not layout.test_list:
        raise ValueError("SH17 train and held-out lists are required")
    if not set(names) <= set(read_list(layout.train_list)) or set(names) & set(read_list(layout.test_list)):
        raise ValueError("Development filenames must be in the training split only")
    detector = YoloDetector(args.weights, conf=0.35, device="cpu", imgsz=640)
    samples = []
    with tempfile.TemporaryDirectory() as temporary:
        photo = Path(temporary) / "view.png"
        for name in names:
            label_path = layout.labels / (Path(name).stem + ".txt")
            if not label_path.is_file():
                raise FileNotFoundError(label_path)
            with Image.open(layout.images / name) as original:
                target = choose_target(read_boxes(label_path), original.size)
                if target is None:
                    continue
                label, box = target
                image = original.convert("RGB")
                observations = {}
                for mode in ("tight", "padded", "wider"):
                    view, local = framed(image, box, mode)
                    view.save(photo)
                    observations[mode] = outcome(detector.detect(photo), local)
            samples.append(
                {
                    "image": name,
                    "reference": label,
                    "box_xyxy": [box.x1, box.y1, box.x2, box.y2],
                    "outcomes": observations,
                }
            )
    counts = {
        label: {
            mode: dict(Counter(s["outcomes"][mode] for s in samples if s["reference"] == label))
            for mode in ("tight", "padded", "wider")
        }
        for label in ("reference_bare", "annotated_glove")
    }
    summary = {
        "protocol": PROTOCOL,
        "manifest_sha256": file_digest(MANIFEST),
        "weights_sha256": detector.weights_sha256,
        "confidence_threshold": 0.35,
        "input_size": 640,
        "device": "cpu",
        "source_images": len(names),
        "eligible_images": len(samples),
        "counts": counts,
        "samples": samples,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(counts, indent=2))


if __name__ == "__main__":
    main()
