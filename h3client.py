"""Client for the vLLM-Omni MiniMax H3 video and H3-Image servers.

Video:  POST {video_url}/v1/videos/sync   (multipart) -> MP4 bytes
Image:  POST {image_url}/v1/images/generations (JSON)  -> b64_json PNG
"""
from __future__ import annotations

import base64
import json

import httpx

VIDEO_TIMEOUT = 7200.0   # a 50-step H3 run can take ~40 min on one GB10
IMAGE_TIMEOUT = 600.0


class H3Client:
    def __init__(self, video_url: str, image_url: str, api_key: str | None = None):
        self.video_url = video_url.rstrip("/")
        self.image_url = image_url.rstrip("/")
        self.api_key = api_key

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}

    # ---------------------------------------------------------------- video
    def _video_payload(
        self,
        prompt: str,
        width: int = 960,
        height: int = 576,
        aspect_ratio: str = "16:9",
        duration: float = 4.0,
        steps: int = 10,
        flow_shift: float = 12.0,
        seed: int = 1101,
        fps: int = 24,
        audio_flow_shift: float = 3.0,
        task: str = "t2va",
        images: list[bytes] | None = None,
        long_video: bool = False,
        long_video_mode: str | None = None,
        continuation_window_frames: int | None = None,
        continuation_overlap_frames: int | None = None,
        preencode_mp4: bool = True,
    ):
        extra: dict = {"task": task, "duration": duration, "audio_flow_shift": audio_flow_shift}
        files = None
        imgs = list(images or [])

        if len(imgs) == 1:
            # one image -> first frame (fl2va)
            extra["task"] = "fl2va"
            files = [("input_reference", ("image1.png", imgs[0], "image/png"))]
        elif len(imgs) == 2:
            # two images -> first + last frame (fl2va)
            extra["task"] = "fl2va"
            extra["frame_indices"] = [0, -1]
            files = [
                ("input_references", ("image1.png", imgs[0], "image/png")),
                ("input_references", ("image2.png", imgs[1], "image/png")),
            ]
        elif len(imgs) >= 3:
            # three or more -> reference-to-video (ref2va, needs the Ref2VA partition)
            extra["task"] = "ref2va"
            files = [
                ("input_references", (f"image{i + 1}.png", b, "image/png"))
                for i, b in enumerate(imgs)
            ]

        if long_video:
            extra["long_video"] = True
            extra["long_video_mode"] = long_video_mode or "continuation"
            if continuation_window_frames:
                extra["continuation_window_frames"] = continuation_window_frames
            if continuation_overlap_frames:
                extra["continuation_overlap_frames"] = continuation_overlap_frames
            if preencode_mp4:
                extra["preencode_mp4"] = True

        data = {
            "prompt": prompt,
            "width": str(width),
            "height": str(height),
            "aspect_ratio": aspect_ratio,
            "fps": str(fps),
            "num_inference_steps": str(steps),
            "flow_shift": str(flow_shift),
            "seed": str(seed),
            "extra_params": json.dumps(extra),
        }
        if long_video:
            # continuation requires request execution (uncached denoising)
            data["quality"] = "lossless"
        return data, files

    def generate_video(self, **kw) -> bytes:
        """Generate a video synchronously (H.264 + 32 kHz stereo AAC) -> MP4 bytes."""
        data, files = self._video_payload(**kw)
        with httpx.Client(timeout=VIDEO_TIMEOUT) as c:
            r = c.post(f"{self.video_url}/v1/videos/sync", data=data, files=files, headers=self._headers())
            if r.status_code >= 400:
                raise RuntimeError(f"video {r.status_code}: {r.text[:400]}")
            return r.content

    # ---------------------------------------------------------------- async video
    def create_video_job(self, **kw) -> dict:
        """POST /v1/videos — start an async job, returns {id, status, ...}."""
        data, files = self._video_payload(**kw)
        with httpx.Client(timeout=120.0) as c:
            r = c.post(f"{self.video_url}/v1/videos", data=data, files=files, headers=self._headers())
            if r.status_code >= 400:
                raise RuntimeError(f"video {r.status_code}: {r.text[:400]}")
            return r.json()

    def get_video_job(self, job_id: str) -> dict:
        with httpx.Client(timeout=30.0) as c:
            r = c.get(f"{self.video_url}/v1/videos/{job_id}", headers=self._headers())
            if r.status_code >= 400:
                raise RuntimeError(f"job {r.status_code}: {r.text[:400]}")
            return r.json()

    def cancel_video_job(self, job_id: str) -> dict:
        with httpx.Client(timeout=60.0) as c:
            r = c.delete(f"{self.video_url}/v1/videos/{job_id}", headers=self._headers())
            if r.status_code >= 400:
                raise RuntimeError(f"cancel {r.status_code}: {r.text[:400]}")
            return r.json() if r.content else {}

    def download_video(self, job_id: str) -> bytes:
        with httpx.Client(timeout=VIDEO_TIMEOUT) as c:
            r = c.get(f"{self.video_url}/v1/videos/{job_id}/content", headers=self._headers())
            if r.status_code >= 400:
                raise RuntimeError(f"content {r.status_code}: {r.text[:400]}")
            return r.content

    # ---------------------------------------------------------------- image
    def generate_image(
        self,
        prompt: str,
        size: str = "1024x1024",
        seed: int | None = None,
        model: str | None = None,
    ) -> bytes:
        """Generate an image and return the PNG bytes."""
        payload = {
            "prompt": prompt,
            "size": size,
            "response_format": "b64_json",
        }
        if model:
            payload["model"] = model
        if seed is not None:
            payload["seed"] = seed
        with httpx.Client(timeout=IMAGE_TIMEOUT) as c:
            r = c.post(f"{self.image_url}/v1/images/generations", json=payload, headers=self._headers())
            if r.status_code >= 400:
                raise RuntimeError(f"image {r.status_code}: {r.text[:400]}")
            j = r.json()
            return base64.b64decode(j["data"][0]["b64_json"])

    # ---------------------------------------------------------------- health
    def health(self) -> dict:
        out = {}
        for name, url in (("video", self.video_url), ("image", self.image_url)):
            try:
                with httpx.Client(timeout=5.0) as c:
                    r = c.get(f"{url}/health", headers=self._headers())
                out[name] = {"ok": r.status_code < 400, "status": r.status_code}
            except Exception as e:  # noqa: BLE001
                out[name] = {"ok": False, "error": str(e)}
        return out
