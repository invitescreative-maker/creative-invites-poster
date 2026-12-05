"""One-time LinkedIn login (personal profile posting). Needs LI_CLIENT_ID and LI_CLIENT_SECRET in ../.env.local
and the redirect URL http://127.0.0.1:8766/ added on the app's Auth tab.   python linkedin_auth.py
Appends LI_ACCESS_TOKEN and LI_PERSON_URN to ../.env.local. Prints nothing secret.
"""
import http.server
import urllib.parse
import webbrowser
from pathlib import Path

import requests

ENV = Path(__file__).resolve().parent.parent / ".env.local"
env = dict(l.split("=", 1) for l in ENV.read_text(encoding="utf-8").splitlines() if "=" in l and not l.startswith("#"))
cid, secret = env["LI_CLIENT_ID"].strip(), env["LI_CLIENT_SECRET"].strip()
PORT = 8766
REDIRECT = f"http://127.0.0.1:{PORT}/"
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


srv = http.server.HTTPServer(("127.0.0.1", PORT), H)
webbrowser.open("https://www.linkedin.com/oauth/v2/authorization?" + urllib.parse.urlencode({
    "response_type": "code", "client_id": cid, "redirect_uri": REDIRECT, "state": "ci",
    "scope": "openid profile w_member_social"}))
while "code" not in got and "error" not in got:
    srv.handle_request()
if "error" in got:
    raise SystemExit("Login failed: " + got["error"])
tok = requests.post("https://www.linkedin.com/oauth/v2/accessToken", data={
    "grant_type": "authorization_code", "code": got["code"], "redirect_uri": REDIRECT,
    "client_id": cid, "client_secret": secret}, timeout=30).json()
if "access_token" not in tok:
    raise SystemExit("No token: " + str(tok.get("error_description", tok.get("error"))))
me = requests.get("https://api.linkedin.com/v2/userinfo", headers={"Authorization": "Bearer " + tok["access_token"]}, timeout=30).json()
with ENV.open("a", encoding="utf-8") as fh:
    fh.write(f"\nLI_ACCESS_TOKEN={tok['access_token']}\nLI_PERSON_URN=urn:li:person:{me['sub']}\n")
print(f"Saved LinkedIn token (valid about {tok.get('expires_in', 0) // 86400} days) to .env.local")
