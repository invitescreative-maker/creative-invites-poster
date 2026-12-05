"""One-time Pinterest login. Needs PIN_CLIENT_ID and PIN_CLIENT_SECRET in ../.env.local and the redirect URL
http://localhost:8767/ added to the app.   python pinterest_auth.py
Appends PIN_REFRESH_TOKEN (and PIN_BOARD_ID if a board is found) to ../.env.local. Prints no secrets.
"""
import base64
import http.server
import urllib.parse
import webbrowser
from pathlib import Path

import requests

ENV = Path(__file__).resolve().parent.parent / ".env.local"
env = dict(l.split("=", 1) for l in ENV.read_text(encoding="utf-8").splitlines() if "=" in l and not l.startswith("#"))
cid, secret = env["PIN_CLIENT_ID"].strip(), env["PIN_CLIENT_SECRET"].strip()
PORT = 8767
REDIRECT = f"http://localhost:{PORT}/"
got = {}


class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        got.update({k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).items()})
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(b"<h2>Done. You can close this tab.</h2>")

    def log_message(self, *a):
        pass


srv = http.server.HTTPServer(("localhost", PORT), H)
webbrowser.open("https://www.pinterest.com/oauth/?" + urllib.parse.urlencode({
    "client_id": cid, "redirect_uri": REDIRECT, "response_type": "code", "state": "ci",
    "scope": "pins:read,pins:write,boards:read,user_accounts:read"}))
while "code" not in got and "error" not in got:
    srv.handle_request()
if "error" in got:
    raise SystemExit("Login failed: " + got["error"])
basic = base64.b64encode(f"{cid}:{secret}".encode()).decode()
tok = requests.post("https://api.pinterest.com/v5/oauth/token", headers={"Authorization": "Basic " + basic},
                    data={"grant_type": "authorization_code", "code": got["code"], "redirect_uri": REDIRECT}, timeout=30).json()
if "refresh_token" not in tok:
    raise SystemExit("No token: " + str(tok.get("message", tok)))
boards = requests.get("https://api.pinterest.com/v5/boards", headers={"Authorization": "Bearer " + tok["access_token"]}, timeout=30).json().get("items", [])
lines = f"\nPIN_REFRESH_TOKEN={tok['refresh_token']}\n"
print("Boards:")
for b in boards:
    print(f"  {b['id']}  {b['name']}")
pick = next((b for b in boards if "wedding" in b["name"].lower() or "invit" in b["name"].lower()), None)
if pick:
    lines += f"PIN_BOARD_ID={pick['id']}\n"
    print("Using board:", pick["name"])
with ENV.open("a", encoding="utf-8") as fh:
    fh.write(lines)
print("Saved Pinterest token to .env.local")
