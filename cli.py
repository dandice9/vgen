#!/usr/bin/env python3
"""H3 Studio CLI — generate video or image from the command line.

  python cli.py video "a samurai walking through a dark forest" --duration 4 --steps 10
  python cli.py image "a lighthouse at dawn" --size 1024x1024
"""
import argparse
import json
import time
import uuid
from pathlib import Path

from h3client import H3Client

BASE = Path(__file__).resolve().parent
CFG = json.loads((BASE / "config.json").read_text())
OUT = BASE / CFG.get("outputs_dir", "outputs")
OUT.mkdir(exist_ok=True)


def main() -> None:
    ap = argparse.ArgumentParser(description="H3 Studio CLI")
    sub = ap.add_subparsers(dest="cmd", required=True)

    v = sub.add_parser("video", help="generate a video")
    v.add_argument("prompt")
    v.add_argument("--width", type=int, default=960)
    v.add_argument("--height", type=int, default=576)
    v.add_argument("--aspect", default="16:9")
    v.add_argument("--duration", type=float, default=4.0)
    v.add_argument("--steps", type=int, default=10)
    v.add_argument("--seed", type=int, default=1101)
    v.add_argument("--fps", type=int, default=24)
    v.add_argument("--task", default="t2va")
    v.add_argument("--image", action="append", default=[], help="image path (repeatable: 1=first frame, 2=first+last, 3+=references)")
    v.add_argument("--long", action="store_true", help="long video (up to 30 s full / 300 s continuation)")
    v.add_argument("--long-mode", default="continuation", choices=["full", "continuation"],
                   help="long video mode (full=<=30s on FL2VA, continuation=<=300s needs ref2va)")

    i = sub.add_parser("image", help="generate an image")
    i.add_argument("prompt")
    i.add_argument("--size", default="1024x1024")
    i.add_argument("--seed", type=int, default=None)

    sub.add_parser("health", help="check both servers")

    a = ap.parse_args()
    c = H3Client(CFG["video_url"], CFG["image_url"], CFG.get("api_key"))

    if a.cmd == "health":
        print(json.dumps(c.health(), indent=2))
        return

    t0 = time.time()
    if a.cmd == "video":
        imgs = [Path(p).read_bytes() for p in a.image]
        data = c.generate_video(
            prompt=a.prompt, width=a.width, height=a.height, aspect_ratio=a.aspect,
            duration=a.duration, steps=a.steps, seed=a.seed, fps=a.fps, task=a.task,
            images=imgs, long_video=a.long, long_video_mode=a.long_mode,
        )
        name = f"{uuid.uuid4().hex[:12]}.mp4"
    else:
        data = c.generate_image(prompt=a.prompt, size=a.size, seed=a.seed)
        name = f"{uuid.uuid4().hex[:12]}.png"

    path = OUT / name
    path.write_bytes(data)
    print(f"saved {path} ({len(data)/1e6:.1f} MB) in {time.time()-t0:.1f}s")


if __name__ == "__main__":
    main()
