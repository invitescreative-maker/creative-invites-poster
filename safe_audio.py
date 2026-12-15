"""Copyright-safe copy of a reel for every platform except Instagram: same picture, licensed music instead of the
original sound. Tracks live in ../music/ (only put royalty-free tracks there).
   python safe_audio.py                 # make copies for every queued job that needs one
"""
import json
import subprocess
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MUSIC = ROOT.parent / "music"


def make(src, dest):
    """Returns False when there is no licensed track to use."""
    tracks = sorted(MUSIC.glob("*.mp3"))
    if not tracks:
        return False
    track = tracks[zlib.crc32(Path(src).name.encode()) % len(tracks)]
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(src)],
                               capture_output=True, text=True, check=True).stdout)
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(src), "-stream_loop", "-1", "-i", str(track),
                    "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
                    "-af", f"loudnorm=I=-14:TP=-1.5,afade=t=in:d=0.3,afade=t=out:st={dur - 1.5:.2f}:d=1.5",
                    "-t", f"{dur:.3f}", "-movflags", "+faststart", str(dest)], check=True)
    return True


if __name__ == "__main__":
    for p in sorted((ROOT / "jobs").glob("*.json")):
        job = json.loads(p.read_text(encoding="utf-8"))
        others = [x for x in job.get("also", []) if x != "gbp"]      # gbp is a photo, no audio
        if job.get("status") not in ("pending", "scheduled") or not others or not job.get("video") or job.get("safe_video"):
            continue
        rel = f"media/safe-{job['id']}.mp4"
        if not make(ROOT / job["video"], ROOT / rel):
            raise SystemExit(f"No tracks in {MUSIC}")
        job["safe_video"] = rel
        p.write_text(json.dumps(job, indent=2, ensure_ascii=False), encoding="utf-8")
        print("made", rel, job["title"])
