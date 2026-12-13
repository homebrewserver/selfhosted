#!/usr/bin/env python3
"""Upload the test library to Immich v3 via POST /api/assets (managed mode).

Test-harness tool: drives the app's own REST API exactly as the web/CLI uploader
does (the app itself stays 100% Docker). fileCreatedAt comes from each file's own
EXIF DateTimeOriginal, falling back to the file mtime — no invented dates.
Live Photo pairs: video uploaded first, still references it via livePhotoVideoId.

Usage:
  upload-library.py --test N    upload first N non-pair files, print results
  upload-library.py --all       upload everything (4 workers), log to research/logs/immich-upload.log
"""
import argparse
import concurrent.futures as cf
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

BASE = "http://localhost:2283/api"
LIB = Path(os.path.expanduser("./library"))
LOG = Path(os.path.expanduser("./logs/immich-upload.log"))
EXIF = Path("./library-exif.json")
VID_EXT = {".mp4", ".mov", ".m4v"}
STILL_EXT = {".jpg", ".jpeg", ".heic"}
LOCAL_OFF = datetime.now().astimezone().utcoffset() or timedelta(0)


def log(msg):
    line = f"[{datetime.now().astimezone().isoformat(timespec='seconds')}] {msg}"
    print(line, flush=True)
    with LOG.open("a") as f:
        f.write(line + "\n")


def iso(dt):
    """Local wall-clock datetime -> RFC3339 with explicit local offset.

    The v3 API validator requires the offset (Z or ±HH:MM); isoformat() on this
    build omits it, so the offset is appended by hand."""
    secs = int(LOCAL_OFF.total_seconds())
    sign = "+" if secs >= 0 else "-"
    secs = abs(secs)
    return dt.strftime("%Y-%m-%dT%H:%M:%S") + f"{sign}{secs // 3600:02d}:{secs % 3600 // 60:02d}"


def jwt():
    creds = Path(os.path.expanduser(
        "./credentials.txt")).read_text()
    field = lambda p: next(l.split(": ", 1)[1] for l in creds.splitlines() if l.startswith(p))
    body = json.dumps({"email": field("email: "), "password": field("password: ")}).encode()
    out = subprocess.run(
        ["curl", "-s", "--max-time", "30", "-X", "POST", BASE + "/auth/login",
         "-H", "Content-Type: application/json", "-d", body.decode()],
        capture_output=True, text=True).stdout
    return json.loads(out)["accessToken"]


def exif_dates():
    """path -> ISO created string, from EXIF DateTimeOriginal/CreateDate, else mtime."""
    data = json.loads(EXIF.read_text())
    out = {}
    for entry in data:
        p = entry.get("SourceFile")
        if not p:
            continue
        raw = entry.get("DateTimeOriginal") or entry.get("CreateDate")
        iso_s = None
        if raw:  # 'YYYY:MM:DD HH:MM:SS' naive local capture time
            try:
                iso_s = iso(datetime.strptime(
                    raw.strip()[:19].replace(":", "-", 2).replace(" ", "T"),
                    "%Y-%m-%dT%H:%M:%S"))
            except ValueError:
                iso_s = None  # zero/placeholder EXIF date (e.g. 0000:00:00) -> mtime
        if iso_s is None:
            iso_s = iso(datetime.fromtimestamp(os.path.getmtime(p)))
        out[p] = iso_s
    return out


def upload(token, path, created, modified, live_video_id=None):
    cmd = ["curl", "-s", "-w", "\n%{http_code}", "--max-time", "180", "-X", "POST",
           BASE + "/assets", "-H", f"Authorization: Bearer {token}",
           "-F", f"assetData=@{path}",
           "-F", f"fileCreatedAt={created}", "-F", f"fileModifiedAt={modified}"]
    if live_video_id:
        cmd += ["-F", f"livePhotoVideoId={live_video_id}"]
    out = subprocess.run(cmd, capture_output=True, text=True).stdout
    body, _, code = out.rpartition("\n")
    return code, body


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", type=int, default=0)
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--pairs", action="store_true",
                    help="only the 5 Live Photo pairs (singles already uploaded)")
    ap.add_argument("--src", default=None,
                    help="override source dir (e.g. dataset/incremental for the incremental-index test)")
    args = ap.parse_args()
    if args.src:
        LIB = Path(args.src)

    dates = exif_dates()
    files = sorted(p for p in LIB.rglob("*") if p.is_file())
    pairs, singles = [], []
    seen = {}
    for p in files:
        seen.setdefault(str(p.with_suffix("")), []).append(p)
    for group in seen.values():
        vids = [p for p in group if p.suffix.lower() in VID_EXT]
        stills = [p for p in group if p.suffix.lower() in STILL_EXT]
        if len(vids) == 1 and len(stills) == 1:
            pairs.append((vids[0], stills[0]))
        else:
            singles.extend(group)
    log(f"library: {len(files)} files = {len(singles)} singles + {len(pairs)} live-photo pairs")

    token = jwt()
    log(f"login ok (token {token[:12]}…)")

    def one(path):
        created = dates.get(str(path)) or iso(datetime.fromtimestamp(path.stat().st_mtime))
        modified = iso(datetime.fromtimestamp(path.stat().st_mtime))
        code, body = upload(token, path, created, modified)
        return (str(path), code, body[:200])

    t0 = time.time()
    if args.test:
        for path in singles[:args.test]:
            r = one(path)
            log(f"TEST {r[0]} -> HTTP {r[1]} {r[2]}")
        return
    if not (args.all or args.pairs):
        ap.print_help()
        sys.exit(1)

    fails = []
    if not args.pairs:
        with cf.ThreadPoolExecutor(max_workers=4) as ex:
            for path, code, body in ex.map(one, singles):
                if not code.startswith("2"):
                    fails.append((path, code, body))
                    log(f"FAIL {path} -> HTTP {code} {body}")
        log(f"singles uploaded in {time.time() - t0:.1f}s, {len(fails)} failures")

    for vid, still in pairs:
        _, code, body = one(vid)
        if not code.startswith("2"):
            fails.append((str(vid), code, body))
            log(f"FAIL video {vid} -> HTTP {code} {body}")
            continue
        vid_id = json.loads(body).get("id")
        created = dates.get(str(still)) or iso(datetime.fromtimestamp(still.stat().st_mtime))
        modified = iso(datetime.fromtimestamp(still.stat().st_mtime))
        code2, body2 = upload(token, still, created, modified, vid_id)
        if not code2.startswith("2"):
            fails.append((str(still), code2, body2))
            log(f"FAIL still {still} -> HTTP {code2} {body2}")
        else:
            log(f"live photo paired: {still.name} -> {vid.name} ({vid_id})")
    scope = f"{len(files)} files" if not args.pairs else f"{len(pairs)} live-photo pairs"
    log(f"DONE ({scope}): {len(fails)} failures, wall {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
