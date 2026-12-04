"""Run the isolated, persistent, local SHMS walkthrough with a role selector."""

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument(
        "--detector", choices=("mock", "yolo"), default="yolo" if (ROOT / "models/sh17_yolo9e.pt").is_file() else "mock"
    )
    parser.add_argument("--weights", default=str(ROOT / "models/sh17_yolo9e.pt"))
    args = parser.parse_args()
    folder = ROOT / "review-instance"
    folder.mkdir(exist_ok=True)
    os.environ.update(
        {
            "SHMS_REVIEW_MODE": "1",
            "SHMS_DEMO_MODE": "0",
            "SHMS_DEMO_HEADER_AUTH": "0",
            "SHMS_DATABASE_URL": f"sqlite:///{folder / 'shms_review.db'}",
            "SHMS_UPLOAD_DIR": str(folder / "uploads"),
            "SHMS_MAIL_OUTBOX": str(folder / "outbox"),
            "SHMS_INSTANCE_DIR": str(folder / "instance"),
            "SHMS_DETECTOR": args.detector,
            "SHMS_YOLO_WEIGHTS": args.weights,
        }
    )
    import uvicorn

    print(f"SHMS walkthrough: http://127.0.0.1:{args.port}/welcome", flush=True)
    print(f"Synthetic data; persistent local review database. AI backend: {args.detector}.")
    uvicorn.run("shms.asgi:app", host="127.0.0.1", port=args.port, proxy_headers=False)


if __name__ == "__main__":
    main()
