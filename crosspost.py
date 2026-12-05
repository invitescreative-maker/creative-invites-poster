"""Cross-post a job's video to YouTube and LinkedIn after Instagram. Each function returns a link or raises.
Secrets (env): YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN, LI_ACCESS_TOKEN, LI_PERSON_URN
Job fields: "also": ["youtube", "linkedin"], optional "yt_title", "yt_description", "li_text", "ai".
"""
import os
import re
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent
LI_VERSION = os.environ.get("LI_VERSION", "202511")


def _fail(what, r):
    try:
        d = r.json()
    except Exception:
        d = {}
    msg = (d.get("error", {}) or {}).get("message") if isinstance(d.get("error"), dict) else d.get("message") or d.get("error")
    raise RuntimeError(f"{what} {r.status_code}: {msg or r.text[:200]}")


# ------------------------------------------------------------ YouTube
def youtube(job):
    env = os.environ
    tok = requests.post("https://oauth2.googleapis.com/token", data={
        "client_id": env["YT_CLIENT_ID"], "client_secret": env["YT_CLIENT_SECRET"],
        "refresh_token": env["YT_REFRESH_TOKEN"], "grant_type": "refresh_token"}, timeout=30)
    if tok.status_code != 200:
        _fail("YouTube token", tok)
    h = {"Authorization": "Bearer " + tok.json()["access_token"]}
    path = ROOT / job["video"]
    desc = job.get("yt_description") or re.sub(r"\n+📲.*", "", job.get("caption", ""), flags=re.S).strip()
    desc += "\n\n📲 WhatsApp: 8959226985\n🌐 thecreativeinvites.com\n#Shorts"
    body = {"snippet": {"title": (job.get("yt_title") or job["title"])[:95], "description": desc, "categoryId": "22"},
            "status": {"privacyStatus": job.get("yt_privacy", "private"), "selfDeclaredMadeForKids": False,
                       "containsSyntheticMedia": bool(job.get("ai"))}}
    init = requests.post("https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
                         headers={**h, "X-Upload-Content-Type": "video/mp4", "X-Upload-Content-Length": str(path.stat().st_size)},
                         json=body, timeout=60)
    if init.status_code != 200:
        _fail("YouTube init", init)
    with path.open("rb") as fh:
        up = requests.put(init.headers["Location"], data=fh, headers={"Content-Type": "video/mp4"}, timeout=900)
    if up.status_code not in (200, 201):
        _fail("YouTube upload", up)
    return "https://youtu.be/" + up.json()["id"]


# ------------------------------------------------------------ LinkedIn (personal profile)
def linkedin(job):
    env = os.environ
    owner = env["LI_PERSON_URN"]
    h = {"Authorization": "Bearer " + env["LI_ACCESS_TOKEN"], "LinkedIn-Version": LI_VERSION,
         "X-Restli-Protocol-Version": "2.0.0"}
    path = ROOT / job["video"]
    size = path.stat().st_size
    r = requests.post("https://api.linkedin.com/rest/videos?action=initializeUpload", headers=h, timeout=60,
                      json={"initializeUploadRequest": {"owner": owner, "fileSizeBytes": size,
                                                        "uploadCaptions": False, "uploadThumbnail": False}})
    if r.status_code != 200:
        _fail("LinkedIn init", r)
    v = r.json()["value"]
    etags = []
    with path.open("rb") as fh:
        for part in v["uploadInstructions"]:
            fh.seek(part["firstByte"])
            chunk = fh.read(part["lastByte"] - part["firstByte"] + 1)
            u = requests.put(part["uploadUrl"], data=chunk, headers={"Content-Type": "application/octet-stream"}, timeout=600)
            if u.status_code not in (200, 201):
                _fail("LinkedIn upload", u)
            etags.append(u.headers["etag"])
    f = requests.post("https://api.linkedin.com/rest/videos?action=finalizeUpload", headers=h, timeout=60,
                      json={"finalizeUploadRequest": {"video": v["video"], "uploadToken": v.get("uploadToken", ""),
                                                      "uploadedPartIds": etags}})
    if f.status_code not in (200, 201):
        _fail("LinkedIn finalize", f)
    text = job.get("li_text") or re.sub(r"\n+📲.*", "", job.get("caption", ""), flags=re.S).strip()
    text += "\n\nWhatsApp: 8959226985 | thecreativeinvites.com"
    p = requests.post("https://api.linkedin.com/rest/posts", headers=h, timeout=60, json={
        "author": owner, "commentary": text[:2900], "visibility": "PUBLIC",
        "distribution": {"feedDistribution": "MAIN_FEED", "targetEntities": [], "thirdPartyDistributionChannels": []},
        "content": {"media": {"title": job["title"][:100], "id": v["video"]}},
        "lifecycleState": "PUBLISHED", "isReshareDisabledByAuthor": False})
    if p.status_code not in (200, 201):
        _fail("LinkedIn post", p)
    urn = p.headers.get("x-restli-id", "")
    return f"https://www.linkedin.com/feed/update/{urn}/" if urn else "posted"


PLATFORMS = {"youtube": youtube, "linkedin": linkedin}
