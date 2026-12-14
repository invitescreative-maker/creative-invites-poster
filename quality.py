"""Quality gate for videos before they are queued. The posted file is never re-compressed here: it goes to every
platform as it is. Only the Telegram preview (50 MB limit) is made smaller.

  python quality.py video.mp4
"""
import json
import subprocess
import sys
from pathlib import Path

TELEGRAM_LIMIT = 49 * 1024 * 1024
GITHUB_LIMIT = 95 * 1024 * 1024      # GitHub rejects files over 100 MB


def probe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                          "stream=codec_type,codec_name,width,height,r_frame_rate,bit_rate,sample_rate:format=duration,bit_rate,size",
                          "-of", "json", str(path)], capture_output=True, text=True, check=True).stdout
    d = json.loads(out)
    v = next(s for s in d["streams"] if s["codec_type"] == "video")
    a = next((s for s in d["streams"] if s["codec_type"] == "audio"), None)
    n, m = v["r_frame_rate"].split("/")
    return {"w": v["width"], "h": v["height"], "fps": float(n) / float(m), "codec": v["codec_name"],
            "dur": float(d["format"]["duration"]), "size": int(d["format"]["size"]),
            "mbps": int(d["format"].get("bit_rate", 0)) / 1e6, "audio": a["codec_name"] if a else None}


def check(path):
    """Returns (info, problems, notes). Problems should be fixed before posting."""
    i = probe(path)
    bad, notes = [], []
    if (i["w"], i["h"]) != (1080, 1920):
        bad.append(f"size is {i['w']}x{i['h']}; all platforms want 1080x1920 (9:16)")
    if i["codec"] != "h264":
        bad.append(f"codec is {i['codec']}; use H.264")
    if i["audio"] is None:
        bad.append("no audio track")
    if i["fps"] < 29:
        notes.append(f"{i['fps']:.0f} fps (30 is best)")
    if i["mbps"] < 6:
        notes.append(f"bitrate {i['mbps']:.1f} Mbps is lowish; 8-12 Mbps keeps fine detail after the platforms recompress")
    if i["dur"] > 90:
        notes.append(f"{i['dur']:.0f}s is over Facebook Reels' 90 s limit")
    if i["dur"] > 180:
        bad.append("over 3 minutes: too long for YouTube Shorts")
    if i["size"] > GITHUB_LIMIT:
        bad.append(f"{i['size'] / 1048576:.0f} MB is over GitHub's file limit (about 95 MB): re-export at 10 Mbps")
    return i, bad, notes


def make_preview(src, dest):
    """Copy for the Telegram preview only (never posted): 1080p, sized just under Telegram's 50 MB limit."""
    rate = int(min(9000, 44 * 8192 / probe(Path(src))["dur"] - 200))
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(src), "-c:v", "libx264", "-preset", "medium",
                    "-b:v", f"{rate}k", "-maxrate", f"{rate}k", "-bufsize", f"{rate * 2}k", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(dest)], check=True)


if __name__ == "__main__":
    for p in sys.argv[1:]:
        info, bad, notes = check(Path(p))
        print(p, f"{info['w']}x{info['h']} {info['fps']:.0f}fps {info['mbps']:.1f}Mbps {info['dur']:.0f}s {info['size'] / 1048576:.0f}MB")
        for x in bad:
            print("  PROBLEM:", x)
        for x in notes:
            print("  note:", x)
