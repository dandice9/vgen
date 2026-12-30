# H3 Studio

Local client for the DGX Spark **MiniMax H3** vLLM-Omni servers.

```
Node 45 (192.168.1.45:8000)  ── MiniMax-H3 video   (/v1/videos/sync)
Node 71 (192.168.1.71:8000)  ── MiniMax-H3-Image   (/v1/images/generations)
        ▲
        │ HTTP  (Authorization: Bearer sk-aikenx)
H3 Studio (this project) ──► generates, saves MP4/PNG to ./outputs
```

## Setup

```bash
cd ~/projects/h3-studio
./setup.sh --video-host 192.168.1.45 --video-port 8000 \
           --image-host 192.168.1.71 --image-port 8000 \
           --api-key sk-aikenx --port 8080
```

`setup.sh` creates the venv, installs `requirements.txt`, writes `config.json`
and health-checks both servers. Add `--start` to launch the web UI right away.

Flags (each also reads an env var):

| Flag | Env | Default |
|---|---|---|
| `--video-host` | `VIDEO_HOST` | `192.168.1.45` |
| `--video-port` | `VIDEO_PORT` | `8000` |
| `--image-host` | `IMAGE_HOST` | `192.168.1.71` |
| `--image-port` | `IMAGE_PORT` | `8000` |
| `--api-key` | `API_KEY` | `sk-aikenx` |
| `--host` | `UI_HOST` | `127.0.0.1` |
| `--port` | `UI_PORT` | `8080` |
| `--outputs-dir` | `OUTPUTS_DIR` | `outputs` |
| `--start` | — | off |
| `--skip-venv` | — | off |

Manual setup:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

## Run the web UI

```bash
.venv/bin/uvicorn server:app --host 127.0.0.1 --port 8080
# open http://127.0.0.1:8080
```

Sign in with **aiken / aiken123** (change via `auth_user` / `auth_password` in
`config.json`, or `./setup.sh --user … --password …`). The session cookie is
HMAC-signed and lasts 7 days; `/logout` signs out.

## CLI

```bash
.venv/bin/python cli.py health
.venv/bin/python cli.py video "a samurai walking through a dark forest" --duration 4 --steps 10
.venv/bin/python cli.py image "a lighthouse at dawn" --size 1024x1024
```

## Config

`config.json`:

```json
{
  "video_url": "http://192.168.1.45:8000",
  "image_url": "http://192.168.1.71:8000",
  "api_key": "sk-aikenx",
  "outputs_dir": "outputs",
  "host": "127.0.0.1",
  "port": 8080
}
```

Point `video_url` / `image_url` at the dedicated PC when you move the project there.

## API

| Method | Path | Body | Returns |
|---|---|---|---|
| POST | `/api/video` | `{prompt, width, height, aspect_ratio, duration, steps, seed}` | `{file, url, seconds}` |
| POST | `/api/image` | `{prompt, size, seed}` | `{file, url, seconds}` |
| GET | `/api/health` | — | `{video:{ok}, image:{ok}}` |
| GET | `/api/outputs` | — | `{files:[...]}` |
| GET | `/outputs/{name}` | — | file |

## Notes

- Video generation on one GB10 takes minutes (10 steps ≈ 4–8 min, 50 steps ≈ 40 min).
- H3 video outputs H.264 + 32 kHz stereo AAC in an MP4.
- H3-Image is CFG-distilled: 6 steps, no negative prompt.
