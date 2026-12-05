"""One-time YouTube login. Opens the browser, you approve, the refresh token is appended to ../.env.local.
Nothing is printed except success.   python youtube_auth.py
"""
import http.server
import json
import threading
import urllib.parse
import webbrowser
from pathlib import Path

import requests

HERE = Path(__file__).resolve().parent
ENV = HERE.parent / ".env.local"
cfg = json.loads((HERE / "youtube_client.json").read_text())["installed"]
PORT = 8765
REDIRECT = f"http://127.0.0.1:{PORT}/"
SCOPE = "https://www.googleapis.com/auth/youtube.upload"

got = {}


class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        got.update({k: v[0] for k, v in q.items()})
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(b"<h2>Done. You can close this tab.</h2>")

    def log_message(self, *a):
        pass


srv = http.server.HTTPServer(("127.0.0.1", PORT), H)
url = cfg["auth_uri"] + "?" + urllib.parse.urlencode({
    "client_id": cfg["client_id"], "redirect_uri": REDIRECT, "response_type": "code",
    "scope": SCOPE, "access_type": "offline", "prompt": "consent"})
webbrowser.open(url)
while "code" not in got and "error" not in got:
    srv.handle_request()
if "error" in got:
    raise SystemExit("Login failed: " + got["error"])
r = requests.post(cfg["token_uri"], data={
    "code": got["code"], "client_id": cfg["client_id"], "client_secret": cfg["client_secret"],
    "redirect_uri": REDIRECT, "grant_type": "authorization_code"}, timeout=30)
tok = r.json()
if "refresh_token" not in tok:
    raise SystemExit("No refresh token returned: " + tok.get("error", "unknown"))
with ENV.open("a", encoding="utf-8") as fh:
    fh.write(f"\nYT_CLIENT_ID={cfg['client_id']}\nYT_CLIENT_SECRET={cfg['client_secret']}\nYT_REFRESH_TOKEN={tok['refresh_token']}\n")
print("Saved YouTube credentials to .env.local")
