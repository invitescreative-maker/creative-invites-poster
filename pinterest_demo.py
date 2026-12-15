"""Demo app for Pinterest's Standard access review video. Run: python pinterest_demo.py  -> http://localhost:8767/
Real OAuth sign-in and board list (production); the Pin itself is created in Pinterest's Sandbox, which is all a
Trial app may write to. Needs PIN_CLIENT_ID, PIN_CLIENT_SECRET, PIN_SANDBOX_TOKEN in ../.env.local.
Tokens are kept in memory only and never shown.
"""
import base64
import html
import http.server
import json
import secrets
import subprocess
import tempfile
import time
import urllib.parse
import webbrowser
from pathlib import Path

import requests

HERE = Path(__file__).resolve().parent
env = dict(l.strip().split("=", 1) for l in (HERE.parent / ".env.local").read_text(encoding="utf-8").splitlines()
           if "=" in l and not l.startswith("#"))
PORT, REDIRECT = 8767, "http://localhost:8767/"
SCOPE = "pins:read,pins:write,boards:read,boards:write,user_accounts:read"
API, SANDBOX = "https://api.pinterest.com/v5", "https://api-sandbox.pinterest.com/v5"
STATE = secrets.token_hex(8)
session = {}
VIDEO = HERE / "media" / "12-14_web-aaina-mahal_hd.mp4"

CSS = """body{font-family:Segoe UI,sans-serif;background:#f7f0e3;color:#0a261e;margin:0;padding:32px;font-size:18px}
main{max-width:720px;margin:auto;background:#fff;border-radius:16px;padding:32px;box-shadow:0 6px 30px #0001}
h1{margin-top:0}button,a.b{background:#e60023;color:#fff;border:0;border-radius:24px;padding:14px 28px;font-size:18px;
text-decoration:none;cursor:pointer;display:inline-block}input,textarea{width:100%;padding:10px;font-size:16px;
box-sizing:border-box;margin:4px 0 14px}small{color:#666}code{background:#eee;padding:2px 6px;border-radius:6px}"""


def page(body):
    return (f"<!doctype html><meta charset=utf-8><title>Creative Invites Poster</title><style>{CSS}</style><main>"
            f"<h1>Creative Invites Poster</h1><p><small>Schedules The Creative Invites' own videos to its own "
            f"Pinterest account.</small></p>{body}</main>")


def check(r, what):
    if r.status_code not in (200, 201):
        raise RuntimeError(f"{what}: {r.status_code} {r.json().get('message', '')}")
    return r.json()


def home():
    if "token" not in session:
        url = "https://www.pinterest.com/oauth/?" + urllib.parse.urlencode({
            "client_id": env["PIN_CLIENT_ID"], "redirect_uri": REDIRECT, "response_type": "code",
            "scope": SCOPE, "state": STATE})
        return page(f"<p>Step 1: connect your Pinterest account. You will approve access on Pinterest.</p>"
                    f"<a class=b href='{html.escape(url)}'>Connect Pinterest</a>")
    h = {"Authorization": "Bearer " + session["token"]}
    me = check(requests.get(f"{API}/user_account", headers=h, timeout=30), "account")
    boards = check(requests.get(f"{API}/boards", headers=h, timeout=30), "boards").get("items", [])
    names = ", ".join(html.escape(b["name"]) for b in boards[:12])
    return page(f"<p>Connected as <b>{html.escape(me.get('username', ''))}</b></p><p><b>Your boards:</b> {names}</p>"
                f"<hr><p>Step 2: publish a video Pin <small>(Pinterest Sandbox)</small></p>"
                f"<form method=post><label>Video</label><input value='{VIDEO.name}' readonly>"
                f"<label>Title</label><input name=title value='Aaina Mahal nikah website invite'>"
                f"<label>Description</label><textarea name=description rows=3>Nikah ka dawatnama, aaina mahal ke andaaz "
                f"mein. Website wedding invitation.</textarea><label>Link</label>"
                f"<input name=link value='https://thecreativeinvites.com'>"
                f"<button onclick=\"this.textContent='Publishing, please wait...'\">Publish Pin</button></form>")


def publish(form):
    h = {"Authorization": "Bearer " + env["PIN_SANDBOX_TOKEN"]}
    boards = check(requests.get(f"{SANDBOX}/boards", headers=h, timeout=30), "sandbox boards").get("items", [])
    board = boards[0] if boards else check(requests.post(f"{SANDBOX}/boards", headers=h, timeout=30,
                                                         json={"name": "Website Invites " + secrets.token_hex(2)}), "create board")
    media = check(requests.post(f"{SANDBOX}/media", headers=h, json={"media_type": "video"}, timeout=60), "register video")
    with VIDEO.open("rb") as fh:
        up = requests.post(media["upload_url"], data=media["upload_parameters"],
                           files={"file": (VIDEO.name, fh, "video/mp4")}, timeout=900)
    if up.status_code not in (200, 201, 204):
        raise RuntimeError(f"upload: {up.status_code}")
    for _ in range(60):
        st = requests.get(f"{SANDBOX}/media/{media['media_id']}", headers=h, timeout=30).json().get("status")
        if st == "succeeded":
            break
        if st == "failed":
            raise RuntimeError("video processing failed")
        time.sleep(5)
    cover = Path(tempfile.gettempdir()) / "pin_cover.jpg"
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", "2", "-i", str(VIDEO), "-frames:v", "1", str(cover)],
                   check=True)
    pin = check(requests.post(f"{SANDBOX}/pins", headers=h, timeout=60, json={
        "board_id": board["id"], "title": form["title"], "description": form["description"], "link": form["link"],
        "media_source": {"source_type": "video_id", "media_id": media["media_id"],
                         "cover_image_content_type": "image/jpeg",
                         "cover_image_data": base64.b64encode(cover.read_bytes()).decode()}}), "create pin")
    shown = {k: pin.get(k) for k in ("id", "title", "board_id", "link", "created_at")}
    image = base64.b64encode(cover.read_bytes()).decode()
    return page(f"<p><b>Pin published</b> to board <b>{html.escape(board['name'])}</b> (Sandbox).</p>"
                f"<img src='data:image/jpeg;base64,{image}' style='width:240px;border-radius:12px'>"
                f"<pre>{html.escape(json.dumps(shown, indent=2))}</pre><a class=b href='/'>Back</a>")


class H(http.server.BaseHTTPRequestHandler):
    def send(self, body):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(body.encode())

    def do_GET(self):
        q = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).items()}
        try:
            if "code" in q and q.get("state") == STATE:
                basic = base64.b64encode(f"{env['PIN_CLIENT_ID']}:{env['PIN_CLIENT_SECRET']}".encode()).decode()
                tok = check(requests.post(f"{API}/oauth/token", headers={"Authorization": "Basic " + basic}, timeout=30,
                                          data={"grant_type": "authorization_code", "code": q["code"],
                                                "redirect_uri": REDIRECT}), "sign-in")
                session["token"] = tok["access_token"]
                self.send_response(302)          # drop the one-time code from the address bar
                self.send_header("Location", "/")
                self.end_headers()
                return
            self.send(home())
        except Exception as e:
            self.send(page(f"<p>Error: {html.escape(str(e))}</p>"))

    def do_POST(self):
        # only this page may trigger a publish
        if self.headers.get("Origin") not in (None, "http://localhost:8767"):
            self.send_error(403)
            return
        raw = self.rfile.read(int(self.headers.get("Content-Length", 0))).decode()
        form = {k: v[0] for k, v in urllib.parse.parse_qs(raw).items()}
        try:
            self.send(publish(form))
        except Exception as e:
            self.send(page(f"<p>Error: {html.escape(str(e))}</p><a class=b href='/'>Back</a>"))

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    srv = http.server.HTTPServer(("localhost", PORT), H)
    webbrowser.open(REDIRECT)
    print("Demo running at", REDIRECT, flush=True)
    srv.serve_forever()
