"""H3 Studio — local web UI + API for the DGX MiniMax H3 vLLM servers.

Run:  uvicorn server:app --host 127.0.0.1 --port 8080
"""
from __future__ import annotations

import base64
import json
import threading
import time
import uuid
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel

from h3client import H3Client
from auth import AuthMiddleware, router as auth_router

BASE = Path(__file__).resolve().parent
CFG = json.loads((BASE / "config.json").read_text())
OUT = BASE / CFG.get("outputs_dir", "outputs")
OUT.mkdir(exist_ok=True)

client = H3Client(CFG["video_url"], CFG["image_url"], CFG.get("api_key"))
app = FastAPI(title="H3 Studio")
app.add_middleware(AuthMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    max_age=600,
)
app.include_router(auth_router)


class VideoRequest(BaseModel):
    prompt: str
    width: int = 960
    height: int = 576
    aspect_ratio: str = "16:9"
    duration: float = 4.0
    steps: int = 10
    flow_shift: float = 12.0
    seed: int = 1101
    fps: int = 24
    audio_flow_shift: float = 3.0
    task: str = "t2va"
    images_b64: Optional[list] = None
    long_video: bool = False


class ImageRequest(BaseModel):
    prompt: str
    size: str = "1024x1024"
    seed: Optional[int] = None


@app.get("/")
def index():
    return FileResponse(BASE / "static" / "index.html")


@app.get("/api/config")
def api_config():
    return {"video_url": CFG["video_url"], "image_url": CFG["image_url"]}


@app.get("/api/health")
def api_health():
    return client.health()


JOBS: dict = {}


def _run_video_job(job_id: str, req: VideoRequest) -> None:
    job = JOBS[job_id]
    try:
        imgs = [base64.b64decode(s.split(",", 1)[-1]) for s in (req.images_b64 or [])]
        remote = client.create_video_job(
            prompt=req.prompt.strip(),
            width=req.width,
            height=req.height,
            aspect_ratio=req.aspect_ratio,
            duration=req.duration,
            steps=req.steps,
            flow_shift=req.flow_shift,
            seed=req.seed,
            fps=req.fps,
            audio_flow_shift=req.audio_flow_shift,
            task=req.task,
            images=imgs,
            long_video=req.long_video,
        )
        job["remote_id"] = remote.get("id")
        job["status"] = remote.get("status", "queued")
        while True:
            if job.get("cancel"):
                job["status"] = "cancelled"
                return
            st = client.get_video_job(job["remote_id"])
            job["status"] = st.get("status", "in_progress")
            if job["status"] == "completed":
                data = client.download_video(job["remote_id"])
                name = f"{uuid.uuid4().hex[:12]}.mp4"
                (OUT / name).write_bytes(data)
                job["file"] = name
                job["url"] = f"/outputs/{name}"
                job["seconds"] = round(time.time() - job["started"], 1)
                return
            if job["status"] in ("failed", "cancelled"):
                job["error"] = st.get("error") or job["status"]
                return
            time.sleep(2)
    except Exception as e:  # noqa: BLE001
        job["status"] = "failed"
        job["error"] = str(e)


@app.post("/api/video")
def api_video(req: VideoRequest):
    if not req.prompt.strip():
        raise HTTPException(400, "prompt is required")
    job_id = uuid.uuid4().hex[:12]
    JOBS[job_id] = {"id": job_id, "status": "starting", "started": time.time(), "remote_id": None}
    threading.Thread(target=_run_video_job, args=(job_id, req), daemon=True).start()
    return {"job_id": job_id}


@app.get("/api/jobs/{job_id}")
def api_job(job_id: str):
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(404, "job not found")
    out = dict(job)
    out["elapsed"] = round(time.time() - job["started"], 1)
    return out


@app.post("/api/jobs/{job_id}/cancel")
def api_cancel(job_id: str):
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(404, "job not found")
    job["cancel"] = True
    if job.get("remote_id"):
        try:
            client.cancel_video_job(job["remote_id"])
        except Exception as e:  # noqa: BLE001
            job["error"] = str(e)
    return {"ok": True, "status": job.get("status")}


@app.post("/api/image")
def api_image(req: ImageRequest):
    if not req.prompt.strip():
        raise HTTPException(400, "prompt is required")
    t0 = time.time()
    try:
        data = client.generate_image(prompt=req.prompt.strip(), size=req.size, seed=req.seed)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, str(e))
    name = f"{uuid.uuid4().hex[:12]}.png"
    (OUT / name).write_bytes(data)
    return {"file": name, "url": f"/outputs/{name}", "seconds": round(time.time() - t0, 1)}


@app.get("/outputs/{name}")
def api_output(name: str):
    p = OUT / name
    if not p.exists():
        raise HTTPException(404, "not found")
    return FileResponse(p)


@app.get("/api/outputs")
def api_outputs():
    files = sorted(OUT.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True)
    return {"files": [{"name": p.name, "url": f"/outputs/{p.name}", "size": p.stat().st_size} for p in files[:60]]}
