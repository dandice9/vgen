"""Cookie-session auth for H3 Studio.

Credentials come from config.json (auth_user / auth_password), defaulting to
aiken / aiken123. The session cookie is HMAC-signed and valid for 7 days.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import html
import json
import secrets
import time
from pathlib import Path
from urllib.parse import parse_qs, quote

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from starlette.middleware.base import BaseHTTPMiddleware

BASE = Path(__file__).resolve().parent
SECRET_FILE = BASE / ".session_secret"
COOKIE_NAME = "h3_session"
SESSION_TTL = 7 * 24 * 3600
PUBLIC_PATHS = {"/login", "/logout", "/favicon.ico"}
API_PREFIXES = ("/api/", "/outputs/")

CFG = json.loads((BASE / "config.json").read_text())
AUTH_USER = CFG.get("auth_user", "aiken")
AUTH_PASSWORD = CFG.get("auth_password", "aiken123")


def _load_secret() -> bytes:
    if SECRET_FILE.exists():
        return SECRET_FILE.read_bytes().strip()
    secret = secrets.token_hex(32).encode()
    SECRET_FILE.write_bytes(secret)
    SECRET_FILE.chmod(0o600)
    return secret


SECRET = _load_secret()


def _sign(payload: bytes) -> str:
    return hmac.new(SECRET, payload, hashlib.sha256).hexdigest()


def make_token(user: str) -> str:
    payload = f"{user}|{int(time.time()) + SESSION_TTL}|{secrets.token_hex(8)}".encode()
    b64 = base64.urlsafe_b64encode(payload).decode().rstrip("=")
    return f"{b64}.{_sign(payload)}"


def verify_token(token: str) -> str | None:
    try:
        b64, sig = token.rsplit(".", 1)
        payload = base64.urlsafe_b64decode(b64 + "=" * (-len(b64) % 4))
        if not hmac.compare_digest(sig, _sign(payload)):
            return None
        user, exp, _ = payload.decode().split("|")
        if int(exp) < time.time():
            return None
        return user
    except Exception:  # noqa: BLE001
        return None


def check_credentials(user: str, password: str) -> bool:
    return hmac.compare_digest(user, AUTH_USER) and hmac.compare_digest(password, AUTH_PASSWORD)


def _safe_next(nxt: str) -> str:
    if not nxt or not nxt.startswith("/") or nxt.startswith("//"):
        return "/"
    return nxt


LOGIN_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Sign in · H3 Studio</title>
<style>
  :root { --bg:#0b0e14; --panel:#131722; --panel2:#1a2030; --border:#262e42; --text:#e6e9f0; --muted:#8b93a7; --accent:#6c8cff; --accent2:#a06cff; --red:#ff5c7a; }
  * { box-sizing:border-box; margin:0; padding:0; }
  body { background:var(--bg); color:var(--text); font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Inter,sans-serif; min-height:100vh; display:flex; align-items:center; justify-content:center; padding:24px; }
  .card { width:100%; max-width:380px; background:var(--panel); border:1px solid var(--border); border-radius:16px; padding:32px; box-shadow:0 20px 60px rgba(0,0,0,.45); }
  .logo { font-size:20px; font-weight:700; background:linear-gradient(90deg,var(--accent),var(--accent2)); -webkit-background-clip:text; background-clip:text; color:transparent; text-align:center; margin-bottom:6px; }
  .sub { text-align:center; color:var(--muted); font-size:13px; margin-bottom:24px; }
  label { display:block; font-size:12px; color:var(--muted); margin:14px 0 6px; }
  input { width:100%; background:var(--panel2); border:1px solid var(--border); border-radius:10px; padding:11px 12px; color:var(--text); font-size:14px; outline:none; }
  input:focus { border-color:var(--accent); }
  button { width:100%; margin-top:22px; padding:12px; border:none; border-radius:10px; background:linear-gradient(90deg,var(--accent),var(--accent2)); color:#fff; font-size:14px; font-weight:600; cursor:pointer; }
  button:hover { filter:brightness(1.08); }
  .err { margin-top:16px; padding:10px 12px; border-radius:10px; background:rgba(255,92,122,.12); border:1px solid rgba(255,92,122,.35); color:var(--red); font-size:13px; text-align:center; }
</style>
</head>
<body>
  <form class="card" method="post" action="/login">
    <div class="logo">⚡ H3 Studio</div>
    <div class="sub">Sign in to continue</div>
    <input type="hidden" name="next" value="{next}">
    <label for="username">Username</label>
    <input id="username" name="username" autocomplete="username" autofocus required>
    <label for="password">Password</label>
    <input id="password" name="password" type="password" autocomplete="current-password" required>
    <button type="submit">Sign in</button>
    {error}
  </form>
<script>
(function(){
  var f = document.querySelector('form');
  if (!f) return;
  f.addEventListener('submit', async function(e){
    e.preventDefault();
    var body = {username: f.username.value, password: f.password.value, next: f.next.value || '/'};
    try {
      var r = await fetch('/login', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(body)});
      if (!r.ok) { location.reload(); return; }
      var j = await r.json();
      try { localStorage.setItem('h3_token', j.token); } catch (e) {}
      document.cookie = 'h3_session=' + j.token + '; path=/; max-age=' + (j.expires_in || 604800) + '; SameSite=Lax';
      var nxt = body.next || '/';
      location.href = nxt + (nxt.indexOf('?') >= 0 ? '&' : '?') + 'token=' + encodeURIComponent(j.token);
    } catch (err) { f.submit(); }
  });
})();
</script>
</body>
</html>
"""

router = APIRouter()


def _render_login(next_path: str = "/", error: str = "") -> HTMLResponse:
    err_html = f'<div class="err">{html.escape(error)}</div>' if error else ""
    page = LOGIN_HTML.replace("{next}", html.escape(_safe_next(next_path), quote=True)).replace("{error}", err_html)
    return HTMLResponse(page)


@router.get("/login")
async def login_page(request: Request, next: str = "/"):
    token = request.cookies.get(COOKIE_NAME)
    if token and verify_token(token):
        return RedirectResponse(_safe_next(next), status_code=303)
    return _render_login(next)


@router.post("/login")
async def login_submit(request: Request):
    ctype = request.headers.get("content-type", "")
    raw = (await request.body()).decode("utf-8", "replace")
    is_json = "application/json" in ctype
    if is_json:
        try:
            data = json.loads(raw or "{}")
        except Exception:  # noqa: BLE001
            data = {}
        username = str(data.get("username", ""))
        password = str(data.get("password", ""))
        nxt = str(data.get("next", "/"))
    else:
        form = parse_qs(raw)
        username = (form.get("username") or [""])[0]
        password = (form.get("password") or [""])[0]
        nxt = (form.get("next") or ["/"])[0]
    if not check_credentials(username, password):
        if is_json:
            return JSONResponse({"detail": "invalid username or password"}, status_code=401)
        return _render_login(nxt, "Invalid username or password")
    token = make_token(username)
    if is_json:
        resp = JSONResponse({"ok": True, "user": username, "token": token, "expires_in": SESSION_TTL})
    else:
        resp = RedirectResponse(_safe_next(nxt), status_code=303)
    resp.set_cookie(COOKIE_NAME, token, max_age=SESSION_TTL, httponly=True, samesite="lax", path="/")
    return resp


@router.get("/logout")
async def logout():
    resp = RedirectResponse("/login", status_code=303)
    resp.delete_cookie(COOKIE_NAME, path="/")
    return resp


@router.get("/api/auth/me")
async def auth_me(request: Request):
    return {"user": getattr(request.state, "user", None)}


class AuthMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        if path in PUBLIC_PATHS:
            return await call_next(request)
        user = None
        token = request.cookies.get(COOKIE_NAME)
        if token:
            user = verify_token(token)
        if not user:
            qtok = request.query_params.get("token")
            if qtok:
                user = verify_token(qtok)
        if not user:
            auth_header = request.headers.get("authorization", "")
            if auth_header.lower().startswith("bearer "):
                user = verify_token(auth_header.split(" ", 1)[1].strip())
        if not user:
            if path.startswith(API_PREFIXES):
                return JSONResponse({"detail": "authentication required"}, status_code=401)
            return RedirectResponse(f"/login?next={quote(path)}", status_code=303)
        request.state.user = user
        return await call_next(request)
