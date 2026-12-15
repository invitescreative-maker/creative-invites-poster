"""One-time Google Business Profile login. Sign in with the Google account that manages the business profile.
Appends GBP_REFRESH_TOKEN (and GBP_LOCATION when exactly one location is found) to ../.env.local. Prints no secrets.
   python gbp_auth.py
"""
import http.server
import json
import urllib.parse
import webbrowser
from pathlib import Path

import requests

HERE = Path(__file__).resolve().parent
ENV = HERE.parent / ".env.local"
cfg = json.loads((HERE / "youtube_client.json").read_text())["installed"]
PORT = 8768
REDIRECT = f"http://127.0.0.1:{PORT}/"
SCOPE = "https://www.googleapis.com/auth/business.manage"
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
webbrowser.open(cfg["auth_uri"] + "?" + urllib.parse.urlencode({
    "client_id": cfg["client_id"], "redirect_uri": REDIRECT, "response_type": "code",
    "scope": SCOPE, "access_type": "offline", "prompt": "consent"}))
while "code" not in got and "error" not in got:
    srv.handle_request()
if "error" in got:
    raise SystemExit("Login failed: " + got["error"])
tok = requests.post(cfg["token_uri"], data={
    "code": got["code"], "client_id": cfg["client_id"], "client_secret": cfg["client_secret"],
    "redirect_uri": REDIRECT, "grant_type": "authorization_code"}, timeout=30).json()
if "refresh_token" not in tok:
    raise SystemExit("No refresh token returned: " + str(tok.get("error", tok)))
h = {"Authorization": "Bearer " + tok["access_token"]}
acc = requests.get("https://mybusinessaccountmanagement.googleapis.com/v1/accounts", headers=h, timeout=30)
print("accounts:", acc.status_code, acc.text[:300] if acc.status_code != 200 else "")
lines = f"\nGBP_REFRESH_TOKEN={tok['refresh_token']}\n"
locs = []
for a in acc.json().get("accounts", []) if acc.status_code == 200 else []:
    print("account:", a["name"], a.get("accountName"), a.get("type"))
    r = requests.get(f"https://mybusinessbusinessinformation.googleapis.com/v1/{a['name']}/locations",
                     params={"readMask": "name,title,storefrontAddress"}, headers=h, timeout=30)
    print("  locations:", r.status_code, r.text[:300] if r.status_code != 200 else "")
    for loc in r.json().get("locations", []) if r.status_code == 200 else []:
        locs.append((a["name"], loc["name"], loc.get("title")))
        print("  ", a["name"] + "/" + loc["name"], loc.get("title"))
if len(locs) == 1:
    lines += f"GBP_LOCATION={locs[0][0]}/{locs[0][1]}\n"
    print("Using the only location:", locs[0][2])
with ENV.open("a", encoding="utf-8") as fh:
    fh.write(lines)
print("Saved Business Profile token to .env.local")
