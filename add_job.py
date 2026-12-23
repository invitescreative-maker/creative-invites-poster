"""Queue a post (same idea as Decoded Bharat's cloud_send.py). Telegram preview is sent by the cloud runner.

  python add_job.py "Title" --video path/to/reel.mp4 --caption-file cap.txt --at "2026-11-27 19:30" [--kind reel|story]
"""
import argparse, json, re, shutil, subprocess, uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
IST = timezone(timedelta(hours=5, minutes=30))


def git(*a):
    subprocess.run(["git", "-C", str(ROOT), *a], check=True)


ap = argparse.ArgumentParser()
ap.add_argument("title")
ap.add_argument("--video", required=True)
ap.add_argument("--caption-file")
ap.add_argument("--at", required=True, help='"YYYY-MM-DD HH:MM" IST')
ap.add_argument("--kind", default="reel", choices=["reel", "story"])
ap.add_argument("--ai", action="store_true", help="video contains AI-generated scenes: post with Instagram's AI label")
ap.add_argument("--also", default="", help="comma list: facebook,youtube,linkedin,pinterest,gbp")
ap.add_argument("--cover", help="1080x1920 jpg used as the Instagram cover")
a = ap.parse_args()

src = Path(a.video).resolve()
if not src.exists():
    raise SystemExit("video missing")
import quality
info, problems, notes = quality.check(src)
print(f"{src.name}: {info['w']}x{info['h']} {info['fps']:.0f}fps {info['mbps']:.1f}Mbps {info['dur']:.0f}s {info['size'] / 1048576:.0f}MB")
for n in notes:
    print("  note:", n)
if problems:
    raise SystemExit("Fix first: " + "; ".join(problems))
when = datetime.strptime(a.at, "%Y-%m-%d %H:%M").replace(tzinfo=IST)
caption = Path(a.caption_file).read_text(encoding="utf-8").strip() if a.caption_file else ""
git("pull", "--rebase", "-q")
name = re.sub(r"[^A-Za-z0-9._-]+", "-", src.name)
dest = ROOT / "media" / name
if dest.resolve() != src:
    shutil.copy2(src, dest)
preview = None
if src.stat().st_size > quality.TELEGRAM_LIMIT:      # post the full-quality file; only the Telegram preview is small
    preview = f"media/preview-{dest.stem}.mp4"
    quality.make_preview(src, ROOT / preview)
jid = uuid.uuid4().hex[:8]
(ROOT / "jobs").mkdir(exist_ok=True)
job = {"id": jid, "kind": a.kind, "title": a.title, "caption": caption, "video": f"media/{name}",
       "post_at": when.isoformat(), "status": "pending"}
if preview:
    job["preview"] = preview
if a.cover:
    job["cover"] = f"media/cover-{jid}.jpg"
    shutil.copy2(a.cover, ROOT / job["cover"])
if a.ai:
    job["ai"] = True
if a.also:
    job["also"] = [x for x in a.also.split(",") if x]
if "gbp" in job.get("also", []):      # Business Profile takes a photo, not video
    job["gbp_photo"] = f"media/gbp-{jid}.jpg"
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", "4", "-i", str(dest), "-frames:v", "1",
                    "-vf", "crop=1080:1440:0:110", "-q:v", "2", str(ROOT / job["gbp_photo"])], check=True)
if any(x != "gbp" for x in job.get("also", [])):
    import safe_audio
    if safe_audio.make(dest, ROOT / "media" / f"safe-{jid}.mp4"):
        job["safe_video"] = f"media/safe-{jid}.mp4"
    else:
        print("WARNING: no tracks in ../music, so only Instagram (and Google) will be posted")
(ROOT / "jobs" / f"{jid}.json").write_text(json.dumps(job, indent=2, ensure_ascii=False), encoding="utf-8")
git("add", "-A", "media", "jobs")
git("commit", "-q", "-m", f"add {a.kind} {jid}: {a.title}")
git("push", "-q")
print(f"queued {jid} for {when.isoformat()}")
