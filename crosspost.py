"""Cross-post a job's video to YouTube and LinkedIn after Instagram. Each function returns a link or raises.
Secrets (env): YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN, LI_ACCESS_TOKEN, LI_PERSON_URN
Job fields: "also": ["youtube", "linkedin"], optional "yt_title", "yt_description", "li_text", "ai".
"""
import json
import os
import re
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent
LI_VERSION = os.environ.get("LI_VERSION", "202611")


def joined(prefix, fallback):
    """Long tokens are stored as several short secrets (prefix_1, prefix_2, ...) because pasting more than ~280
    characters into GitHub's secret box got cut off. Falls back to the single secret."""
    parts = [os.environ.get(f"{prefix}_{i}", "") for i in range(1, 6)]
    return "".join(parts) if parts[0] else os.environ[fallback]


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
    h = {"Authorization": "Bearer " + joined("LI_TOKEN", "LI_ACCESS_TOKEN"), "LinkedIn-Version": LI_VERSION,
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


# ------------------------------------------------------------ Pinterest (API v5; needs Standard access to be public)
def pinterest(job):
    import subprocess
    import time
    env = os.environ
    import base64
    base = env.get("PIN_API", "https://api.pinterest.com/v5")
    basic = base64.b64encode(f"{env['PIN_CLIENT_ID']}:{env['PIN_CLIENT_SECRET']}".encode()).decode()
    t = requests.post(f"{base}/oauth/token", headers={"Authorization": "Basic " + basic},
                      data={"grant_type": "refresh_token", "refresh_token": joined("PIN_RT", "PIN_REFRESH_TOKEN")}, timeout=30)
    if t.status_code != 200:
        _fail("Pinterest token", t)
    h = {"Authorization": "Bearer " + t.json()["access_token"]}
    path = ROOT / job["video"]
    reg = requests.post(f"{base}/media", headers=h, json={"media_type": "video"}, timeout=60)
    if reg.status_code not in (200, 201):
        _fail("Pinterest media", reg)
    m = reg.json()
    with path.open("rb") as fh:
        up = requests.post(m["upload_url"], data=m["upload_parameters"], files={"file": (path.name, fh, "video/mp4")}, timeout=900)
    if up.status_code not in (200, 201, 204):
        _fail("Pinterest upload", up)
    for _ in range(60):
        st = requests.get(f"{base}/media/{m['media_id']}", headers=h, timeout=30).json().get("status")
        if st == "succeeded":
            break
        if st == "failed":
            raise RuntimeError("Pinterest media processing failed")
        time.sleep(10)
    else:
        raise RuntimeError("Pinterest media processing timed out")
    cover = ROOT / "media" / (path.stem + "_cover.jpg")
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", "1", "-i", str(path), "-frames:v", "1", str(cover)], check=True)
    import base64
    body = {"board_id": job.get("pin_board") or env["PIN_BOARD_ID"], "title": (job.get("pin_title") or job["title"])[:100],
            "description": (job.get("pin_description") or job.get("caption", "").split("📲")[0].strip())[:500],
            "link": job.get("pin_link", "https://thecreativeinvites.com"),
            "media_source": {"source_type": "video_id", "media_id": m["media_id"],
                             "cover_image_content_type": "image/jpeg",
                             "cover_image_data": base64.b64encode(cover.read_bytes()).decode()}}
    p = requests.post(f"{base}/pins", headers=h, json=body, timeout=60)
    if p.status_code not in (200, 201):
        _fail("Pinterest pin", p)
    return "https://www.pinterest.com/pin/" + p.json()["id"]


# ------------------------------------------------------------ Facebook Page (Reels API, same hosted-file method as Instagram)
def facebook(job):
    import time
    import urllib.parse
    env = os.environ
    graph = "https://graph.facebook.com/v23.0"
    page = env.get("FB_PAGE_ID", "103443302570086")
    r = requests.get(f"{graph}/{page}", params={"fields": "access_token", "access_token": env["FB_ACCESS_TOKEN"]}, timeout=30)
    if r.status_code != 200 or "access_token" not in r.json():
        _fail("Facebook page token", r)
    tok = r.json()["access_token"]
    s = requests.post(f"{graph}/{page}/video_reels", data={"upload_phase": "start", "access_token": tok}, timeout=60)
    if s.status_code != 200:
        _fail("Facebook start", s)
    vid, up_url = s.json()["video_id"], s.json()["upload_url"]
    repo = env.get("GITHUB_REPOSITORY", "invitescreative-maker/creative-invites-poster")
    file_url = f"https://raw.githubusercontent.com/{repo}/main/{urllib.parse.quote(job['video'])}"
    u = requests.post(up_url, headers={"Authorization": "OAuth " + tok, "file_url": file_url}, timeout=300)
    if u.status_code != 200:
        _fail("Facebook upload", u)
    text = job.get("fb_text") or job.get("caption", "")
    f = requests.post(f"{graph}/{page}/video_reels", data={
        "upload_phase": "finish", "video_id": vid, "video_state": "PUBLISHED", "description": text[:2000],
        "title": job["title"][:100], "access_token": tok}, timeout=120)
    if f.status_code != 200:
        _fail("Facebook publish", f)
    for _ in range(60):
        st = requests.get(f"{graph}/{vid}", params={"fields": "status", "access_token": tok}, timeout=30).json().get("status", {})
        phase = (st.get("publishing_phase") or {}).get("status") or st.get("video_status")
        if phase in ("complete", "ready"):
            break
        if phase == "error":
            raise RuntimeError("Facebook processing failed: " + json.dumps(st)[:200])
        time.sleep(10)
    return f"https://www.facebook.com/reel/{vid}"


# ------------------------------------------------------------ Google Business Profile (photo + text + link; no video support)
def gbp(job):
    import urllib.parse
    env = os.environ
    cid, csec = env["YT_CLIENT_ID"], env["YT_CLIENT_SECRET"]
    t = requests.post("https://oauth2.googleapis.com/token", data={"client_id": cid, "client_secret": csec,
                      "refresh_token": env["GBP_REFRESH_TOKEN"], "grant_type": "refresh_token"}, timeout=30)
    if t.status_code != 200:
        _fail("Business Profile token", t)
    image = job.get("gbp_photo") or job.get("cover")
    if not image:
        raise RuntimeError("Business Profile needs a photo: set job['gbp_photo'] (jpg committed in the repo)")
    repo = env.get("GITHUB_REPOSITORY", "invitescreative-maker/creative-invites-poster")
    photo = f"https://raw.githubusercontent.com/{repo}/main/{urllib.parse.quote(image)}"
    text = (job.get("gbp_text") or job.get("caption", "").split("📲")[0].strip())[:1400]
    body = {"languageCode": "en", "topicType": "STANDARD", "summary": text,
            "callToAction": {"actionType": "LEARN_MORE", "url": job.get("pin_link", "https://thecreativeinvites.com")},
            "media": [{"mediaFormat": "PHOTO", "sourceUrl": photo}]}
    r = requests.post(f"https://mybusiness.googleapis.com/v4/{env['GBP_LOCATION']}/localPosts",
                      headers={"Authorization": "Bearer " + t.json()["access_token"]}, json=body, timeout=60)
    if r.status_code not in (200, 201):
        _fail("Business Profile post", r)
    return r.json().get("searchUrl") or r.json().get("name", "posted")


PLATFORMS = {"facebook": facebook, "youtube": youtube, "linkedin": linkedin, "pinterest": pinterest, "gbp": gbp}
