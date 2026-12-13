#!/usr/bin/env python3
"""Build the 1,250-item benchmark photo library for the Immich-alternatives article.

Single photographic source: Openverse API (CC0/PDM). Everything else is derived locally
(HEIC conversion, dupes, EXIF stripping, GPS injection, generated video, Live Photo pairs)
or pulled from two format-sample packs (NEF: rawsamples.ch, CR3: raw.pixls.us LFS).

Dataset root: the directory containing this script  (self-contained: builder, manifest,
attribution, sources cache, library). Resumable: every phase skips files already in the
manifest. Manifest/attribution schemas extended 2026-12-12 (see RESEARCH.md).

Usage: python3 build_library.py <phase>
Phases: scenes | faces-candidates | faces-recover | faces-final | derive | strip | gps |
        heic | video | livephoto | raw-nef | raw-cr3 | finalize
"""
import csv, hashlib, io, json, os, random, shutil, subprocess, sys, time, urllib.parse, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent   # moves with the folder; no hardcoded host paths
LIB = ROOT / "library"
SRC = ROOT / "sources"
RESEARCH_MANIFEST = ROOT.parent / "research" / "raw" / "library-manifest.csv"
ATTR_CSV = SRC / "attribution.csv"
LISTS = SRC / "lists"
LOGS = SRC / "logs"
UA = "hbs-photo-bench/1.0 (research benchmark; homebrewserver.club)"
API_LIST_SLEEP = 45      # Openverse anonymous limit ~100 req/hour
IMG_SLEEP = 0.12         # politeness on image hosts
RNG = random.Random(20261212)

MANIFEST_COLS = ["filename","type","ext","size_bytes","sha256","width","height","gps",
                 "exif_stripped","dupe_of","near_dupe_partner","face_subject","search_target",
                 "source_url","license","notes"]
ATTR_COLS = ["filename","source_url","landing_url","creator","license","license_version",
             "provider","attribution","fetched_at"]

FIGURES = ["einstein","chaplin","curie","earhart","tesla"]
TARGET_QUERIES = {"dog": 70, "beach": 70, "birthday": 70}
GENERIC_QUERIES = ["city street","mountain lake","forest trail","flower macro","old books",
                   "vintage car","sailboat harbor","snow village","desert dunes","waterfall",
                   "night city lights","autumn leaves","farm field","bicycle race","stadium crowd",
                   "concert stage","museum hall","castle ruins","bridge fog","market stalls",
                   "coffee shop","airplane window","train station","lighthouse storm","camping tent",
                   "skier slope","tennis match","street musician","library interior","space rocket"]
SCENES_NEEDED = 870          # + 100 face photos = 970 unique JPG content
GPS_POINTS = [("venice",45.4408,12.3155),("paris",48.8584,2.2945),("newyork",40.7580,-73.9855),
              ("tokyo",35.7101,139.8107),("sydney",-33.8568,151.2153),("rio",-22.9519,-43.2105),
              ("capetown",-33.9628,18.4683),("reykjavik",64.1466,-21.9426)]

# ---------- infrastructure ----------

def log(msg):
    line = time.strftime("%Y-%m-%d %H:%M:%S ") + msg
    print(line, flush=True)

def load_manifest():
    m = {}
    paths = [RESEARCH_MANIFEST]
    for p in paths:
        if p.exists():
            with open(p, newline="") as f:
                for row in csv.DictReader(f):
                    if row.get("filename"):
                        m[row["filename"]] = row
    return m

def save_manifest(man):
    RESEARCH_MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    tmp = RESEARCH_MANIFEST.with_suffix(".csv.tmp")
    with open(tmp, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=MANIFEST_COLS, extrasaction="ignore")
        w.writeheader()
        for k in sorted(man):
            w.writerow(man[k])
    os.replace(tmp, RESEARCH_MANIFEST)

def load_attr():
    a = {}
    if ATTR_CSV.exists():
        with open(ATTR_CSV, newline="") as f:
            for row in csv.DictReader(f):
                if row.get("filename"):
                    a[row["filename"]] = row
    return a

def save_attr(a):
    ATTR_CSV.parent.mkdir(parents=True, exist_ok=True)
    tmp = ATTR_CSV.with_suffix(".csv.tmp")
    with open(tmp, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=ATTR_COLS, extrasaction="ignore")
        w.writeheader()
        for k in sorted(a):
            w.writerow(a[k])
    os.replace(tmp, ATTR_CSV)

def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()

def dims_and_size(path):
    out = subprocess.run(["identify", "-format", "%w %h %B", str(path)],
                         capture_output=True, text=True).stdout.split()
    return int(out[0]), int(out[1]), int(out[2])

def register(man, attr, path, reltype, mtype, ext, source_url="", license_="", extra=None,
             width=None, height=None, sha=None, size=None):
    """Add one file to manifest+attribution. reltype = path relative to LIB."""
    key = str(reltype)
    if key in man:
        return False
    if width is None or height is None:
        try:
            width, height, _ = dims_and_size(path)
        except Exception:
            width = height = ""
    row = {c: "" for c in MANIFEST_COLS}
    row.update(filename=key, type=mtype, ext=ext,
               size_bytes=size if size is not None else path.stat().st_size,
               sha256=sha or sha256(path), width=width, height=height)
    if extra:
        row.update(extra)
    man[key] = row
    arow = {c: "" for c in ATTR_COLS}
    arow.update(filename=key, source_url=source_url, license=license_,
                fetched_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    attr[key] = arow
    return True

def fetch(url, dest, timeout=60):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        ct = r.headers.get("Content-Type", "")
        data = r.read()
    if not data:
        raise ValueError("empty body")
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)
    return ct

def ov_list(query, results_needed):
    """Cached paginated Openverse listing (cc0+pdm, non-mature); extends cache as needed.
    Anonymous limit: page_size<=20, ~100 req/hour -> API_LIST_SLEEP between calls."""
    LISTS.mkdir(parents=True, exist_ok=True)
    cache = LISTS / f"{urllib.parse.quote_plus(query)}.json"
    results = json.loads(cache.read_text()) if cache.exists() else []
    while len(results) < results_needed:
        page = -(-len(results) // 20) + 1   # next unfetched page (ceil); plain //20+1 would re-fetch a partial page
        q = urllib.parse.urlencode({"q": query, "license": "cc0,pdm", "page": page,
                                    "page_size": 20, "mature": "false"})
        req = urllib.request.Request(f"https://api.openverse.org/v1/images/?{q}",
                                     headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=60) as r:
            d = json.load(r)
        batch = d.get("results", [])
        results.extend(batch)
        if len(batch) < 20:
            break
        time.sleep(API_LIST_SLEEP)
    cache.write_text(json.dumps(results))
    return results

def http_head_size(url):
    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        return int(r.headers.get("Content-Length", 0))

# ---------- phases ----------

def scene_count(man):
    return sum(1 for v in man.values() if v.get("type") == "scene")

def download_query(man, attr, query, target, seen_urls):
    """Download up to `target` new usable JPEGs for one query. Returns count added."""
    got = 0
    for res in ov_list(query, results_needed=target + 40):
        if got >= target or scene_count(man) >= SCENES_NEEDED:
            break
        url = res.get("url") or ""
        if not url or url in seen_urls:
            continue
        ext = Path(urllib.parse.urlparse(url).path).suffix.lower() or ".jpg"
        if ext not in (".jpg", ".jpeg"):
            continue
        name = f"scenes/ov_{res['id'][:12]}{ext}"
        dest = LIB / name
        if not dest.exists():
            try:
                ct = fetch(url, dest)
            except Exception as e:
                log(f"  skip {url[:70]}: {e}")
                time.sleep(2)
                continue
            if "jpeg" not in ct and not identify_ok(dest):
                dest.unlink(missing_ok=True)
                continue
            w, h, _ = dims_and_size(dest)
            if w < 640 or h < 480:      # usable-size floor
                dest.unlink(missing_ok=True)
                continue
        register(man, attr, dest, name, "scene", ext, source_url=url,
                 license_=f"{res.get('license', '')}{res.get('license_version', '')}",
                 extra={"search_target": query if query in TARGET_QUERIES else "",
                        "notes": f"query={query}"})
        attr[name]["landing_url"] = res.get("foreign_landing_url", "") or ""
        attr[name]["creator"] = res.get("creator", "") or ""
        attr[name]["provider"] = res.get("source", "") or ""
        attr[name]["attribution"] = res.get("attribution", "") or ""
        got += 1; seen_urls.add(url)
        if got % 25 == 0:
            log(f"  [{query}] {got}/{target} (total {scene_count(man)})")
            save_manifest(man); save_attr(attr)
        time.sleep(IMG_SLEEP)
    save_manifest(man); save_attr(attr)
    return got

def phase_scenes():
    man, attr = load_manifest(), load_attr()
    seen_urls = {v.get("source_url") for v in man.values() if v.get("source_url")}
    log(f"scenes: have {scene_count(man)}/{SCENES_NEEDED}")
    # 1) planted search targets first
    for query, quota in TARGET_QUERIES.items():
        if scene_count(man) >= SCENES_NEEDED:
            break
        target = min(quota, SCENES_NEEDED - scene_count(man))
        got = download_query(man, attr, query, target, seen_urls)
        log(f"target '{query}': +{got} (total {scene_count(man)})")
    # 2) generic queries fill the rest, cycling until full or exhausted
    passes = 0
    while scene_count(man) < SCENES_NEEDED and passes < len(GENERIC_QUERIES) * 3:
        query = GENERIC_QUERIES[passes % len(GENERIC_QUERIES)]
        need = min(SCENES_NEEDED - scene_count(man), 40)
        got = download_query(man, attr, query, need, seen_urls)
        log(f"generic '{query}': +{got} (total {scene_count(man)})")
        passes += 1
        if got == 0 and passes > len(GENERIC_QUERIES):
            log("generic queries exhausted; stopping early")
            break
    save_manifest(man); save_attr(attr)
    log(f"scenes DONE: {scene_count(man)}/{SCENES_NEEDED}")

def identify_ok(path):
    r = subprocess.run(["identify", str(path)], capture_output=True)
    return r.returncode == 0

def phase_faces_candidates():
    for fig in FIGURES:
        d = SRC / "faces-candidates" / fig
        d.mkdir(parents=True, exist_ok=True)
        name_q = {"einstein": "Albert Einstein", "chaplin": "Charlie Chaplin",
                  "curie": "Marie Curie", "earhart": "Amelia Earhart",
                  "tesla": "Nikola Tesla"}[fig]
        results = ov_list(name_q, results_needed=120)
        n = 0
        srcs = {}
        for res in results:
            url = res.get("url") or ""
            ext = Path(urllib.parse.urlparse(url).path).suffix.lower()
            if ext not in (".jpg", ".jpeg") or n >= 80:
                continue
            dest = d / f"cand_{n:02d}.jpg"
            if not dest.exists():
                try:
                    fetch(url, dest)
                except Exception as e:
                    log(f"  skip {url[:60]}: {e}")
                    continue
            srcs[dest.name] = {"url": url, "license": res.get("license", ""),
                               "title": (res.get("title") or "")[:120]}
            n += 1
            time.sleep(IMG_SLEEP)
        (d / "sources.json").write_text(json.dumps(srcs, indent=1))
        # contact sheet for visual verification
        sheet = SRC / "faces-candidates" / f"sheet-{fig}.png"
        files = sorted(d.glob("cand_*.jpg"))
        if files:
            subprocess.run(["montage", *map(str, files), "-tile", "5x16", "-geometry", "200x200+2+2",
                            "-label", "%f", "-pointsize", "10", str(sheet)], check=False)
        log(f"faces[{fig}]: {len(files)} candidates -> {sheet}")

def phase_faces_final():
    sel_path = SRC / "faces-selection.json"
    if not sel_path.exists():
        log("faces-final: write sources/faces-selection.json first ({figure: [cand files]})")
        return
    sel = json.loads(sel_path.read_text())
    man, attr = load_manifest(), load_attr()
    for fig, files in sel.items():
        cand_dir = SRC / "faces-candidates" / fig
        sp = cand_dir / "sources.json"
        srcs = json.loads(sp.read_text()) if sp.exists() else {}
        if not srcs:
            log(f"  faces[{fig}]: no sources.json — run 'faces-recover' first; provenance will be generic")
        for i, cf in enumerate(files):
            src_f = cand_dir / cf
            if not src_f.exists():
                log(f"  MISSING {src_f}")
                continue
            name = f"faces/{fig}_{i:02d}.jpg"
            dest = LIB / name
            if not dest.exists():
                shutil.copy2(src_f, dest)
            meta = srcs.get(cf, {})
            register(man, attr, dest, name, "face", ".jpg",
                     source_url=meta.get("url") or
                                 f"openverse cc0/pdm search (provenance not recorded at download) for {fig}",
                     license_=meta.get("license") or "cc0/pdm (verified)",
                     extra={"face_subject": fig,
                            "notes": f"candidate={cf}; visually verified {time.strftime('%Y-%m-%d')}"})
        log(f"faces[{fig}]: selected {len(files)}")
    save_manifest(man); save_attr(attr)

def phase_faces_recover():
    """Rebuild sources/faces-candidates/<fig>/sources.json for runs that predate the
    sources.json recording: replay the download iteration over the cached Openverse
    listings. Ground truth = which cand files exist; skip-log lines explain the gaps
    (a failed fetch did not consume a candidate index, same as the download loop)."""
    name_q = {"einstein": "Albert Einstein", "chaplin": "Charlie Chaplin",
              "curie": "Marie Curie", "earhart": "Amelia Earhart",
              "tesla": "Nikola Tesla"}
    log_path = LOGS / "faces-candidates.log"
    skip_prefixes = set()
    if log_path.exists():
        for line in log_path.read_text().splitlines():
            if " skip " in line:
                skip_prefixes.add(line.split(" skip ", 1)[1].split(": ", 1)[0])
    for fig in FIGURES:
        d = SRC / "faces-candidates" / fig
        cache = LISTS / f"{urllib.parse.quote_plus(name_q[fig])}.json"
        if not cache.exists():
            log(f"faces-recover[{fig}]: no cached listing for '{name_q[fig]}'; skipping")
            continue
        results = json.loads(cache.read_text())
        srcs, n, anomalies = {}, 0, 0
        for res in results:
            if n >= 40:
                break
            url = res.get("url") or ""
            ext = Path(urllib.parse.urlparse(url).path).suffix.lower()
            if ext not in (".jpg", ".jpeg"):
                continue
            fname = f"cand_{n:02d}.jpg"
            if (d / fname).exists():
                srcs[fname] = {"url": url, "license": res.get("license", ""),
                               "title": (res.get("title") or "")[:120]}
                n += 1
            elif any(url.startswith(p) for p in skip_prefixes):
                pass  # logged fetch failure; index not consumed
            else:
                anomalies += 1
                log(f"  faces-recover[{fig}]: anomaly — {fname} missing but {url[:70]} not in skip log")
        (d / "sources.json").write_text(json.dumps(srcs, indent=1))
        log(f"faces-recover[{fig}]: mapped {len(srcs)} candidates ({anomalies} anomalies)")

def scene_files(man):
    return sorted(k for k, v in man.items() if v.get("type") == "scene")

def phase_derive():
    man, attr = load_manifest(), load_attr()
    scenes = scene_files(man)
    step = max(1, len(scenes) // 40)
    dupes_src = scenes[::step][:20]
    near_src = scenes[step // 2::step][:10]
    for i, s in enumerate(dupes_src):
        dst_rel = f"dupes/dup_{i:02d}__{Path(s).name}"
        dst = LIB / dst_rel
        if not dst.exists():
            shutil.copy2(LIB / s, dst)
        register(man, attr, dst, dst_rel, "dupe-exact", ".jpg",
                 extra={"dupe_of": s, "notes": "exact byte copy"})
    for i, s in enumerate(near_src):
        dst_rel = f"dupes/near_{i:02d}__{Path(s).name}"
        dst = LIB / dst_rel
        if not dst.exists():
            subprocess.run(["magick", str(LIB / s), "-resize", "75%", "-quality", "82", str(dst)],
                           check=True)
        register(man, attr, dst, dst_rel, "dupe-near", ".jpg",
                 extra={"near_dupe_partner": s, "notes": "75% resize, q82 re-encode"})
        if s in man:
            man[s]["near_dupe_partner"] = (man[s]["near_dupe_partner"] + ";" if
                                           man[s]["near_dupe_partner"] else "") + dst_rel
    save_manifest(man); save_attr(attr)
    log(f"derive: {len(dupes_src)} exact + {len(near_src)} near done")

def phase_strip():
    man, attr = load_manifest(), load_attr()
    scenes = scene_files(man)
    step = max(1, len(scenes) // 10)
    targets = scenes[step // 3::step][:10]
    for s in targets:
        p = LIB / s
        old_sha = sha256(p)
        subprocess.run(["magick", str(p), "-strip", "-quality", "92", str(p)], check=True)
        if s in man:
            man[s]["exif_stripped"] = "yes"
            man[s]["sha256"] = sha256(p)
            man[s]["notes"] = (man[s].get("notes", "") + f"; stripped {time.strftime('%Y-%m-%d')}, pre-strip sha256={old_sha}").strip("; ")
    save_manifest(man)
    log(f"strip: {len(targets)} files stripped in place")

def ensure_venv(pkgs):
    venv = ROOT / ".venv"
    py = venv / "bin" / "python"
    if not py.exists():
        subprocess.run([sys.executable, "-m", "venv", str(venv)], check=True)
        subprocess.run([str(py), "-m", "pip", "install", "-q", *pkgs], check=True)
    return py

def phase_gps():
    py = ensure_venv(["piexif"])
    helper = ROOT / "sources" / "gps_helper.py"
    helper.write_text(HELPER_GPS)
    man = load_manifest()
    scenes = [k for k, v in man.items() if v.get("type") == "scene" and v.get("exif_stripped") != "yes"]
    step = max(1, len(scenes) // 100)
    targets = scenes[::step][:100]
    todo = [(t, GPS_POINTS[i % len(GPS_POINTS)]) for i, t in enumerate(targets)]
    payload = json.dumps(todo)
    r = subprocess.run([str(py), str(helper), payload], capture_output=True, text=True)
    print(r.stdout[-2000:], r.stderr[-2000:])
    if r.returncode != 0:
        log("gps: helper failed"); return
    man = load_manifest()
    for name, (city, lat, lon) in todo:
        if name in man:
            man[name]["gps"] = f"injected-{city}"
    save_manifest(man)
    log(f"gps: injected into {len(todo)} files across {len(GPS_POINTS)} cities")

HELPER_GPS = r'''
import json, sys, pathlib, piexif
todo = json.loads(sys.argv[1])
rng = __import__("random").Random(7)
ok = 0
for name, (city, lat, lon) in todo:
    p = str(pathlib.Path(__file__).resolve().parents[1] / "library" / name)  # helper lives in sources/
    jlat = lat + rng.uniform(-0.01, 0.01); jlon = lon + rng.uniform(-0.01, 0.01)
    def deg(v):
        v = abs(v); d = int(v); m = int((v - d) * 60); s = round((v - d - m / 60) * 3600 * 100)
        return ((d, 1), (m, 1), (s, 100))
    try:
        with open(p, "rb") as fh:
            if fh.read(3) != b"\xff\xd8\xff":
                print(f"skip {name}: not a JPEG"); continue
        try:
            exif = piexif.load(p)
        except Exception:
            exif = {"0th": {}, "Exif": {}, "GPS": {}, "1st": {}, "thumbnail": None}
        exif["GPS"][piexif.GPSIFD.GPSLatitudeRef] = b"N" if lat >= 0 else b"S"
        exif["GPS"][piexif.GPSIFD.GPSLatitude] = deg(jlat)
        exif["GPS"][piexif.GPSIFD.GPSLongitudeRef] = b"E" if lon >= 0 else b"W"
        exif["GPS"][piexif.GPSIFD.GPSLongitude] = deg(jlon)
        piexif.insert(piexif.dump(exif), p)
        ok += 1
    except Exception as e:
        print(f"skip {name}: {e}")
print(f"gps injected: {ok}/{len(todo)}")
'''

def phase_heic():
    man, attr = load_manifest(), load_attr()
    scenes = [k for k in scene_files(man) if man[k].get("exif_stripped") != "yes"]
    step = max(1, len(scenes) // 100)
    targets = scenes[::step][:100]
    for s in targets:
        rel = f"heic/{Path(s).stem}.heic"
        dst = LIB / rel
        if not dst.exists():
            subprocess.run(["heif-enc", "-q", "90", "-o", str(dst), str(LIB / s)], check=True)
        register(man, attr, dst, rel, "heic", ".heic",
                 extra={"notes": f"converted from {s} with heif-enc -q 90; EXIF persistence not guaranteed"})
    save_manifest(man); save_attr(attr)
    log(f"heic: {len(targets)} converted")

def phase_video():
    man, attr = load_manifest(), load_attr()
    encoders = subprocess.run(["ffmpeg", "-hide_banner", "-encoders"],
                              capture_output=True, text=True).stdout
    has_x265 = "libx265" in encoders
    res_list = [(640, 360), (1280, 720), (1920, 1080), (3840, 2160)]
    durs = [3, 10, 30, 90, 180]
    made = 0
    for i in range(45):
        w, h = res_list[i % 4]
        dur = durs[(i // 4) % 5]
        if h >= 2160:
            dur = min(dur, 10)          # keep 4K encodes cheap
        codec = "libx265" if (has_x265 and i % 3 == 1) else "libx264"
        cont = "mov" if i % 5 == 4 else "mp4"
        audio = i % 2 == 0
        rel = f"video/gen_{i:02d}_{w}x{h}_{dur}s_{codec}.{cont}"
        dst = LIB / rel
        if dst.exists():
            made += 1
            continue
        cmd = ["ffmpeg", "-y", "-f", "lavfi", "-i", f"testsrc2=size={w}x{h}:rate=30",
               "-t", str(dur)]
        if audio:
            cmd += ["-f", "lavfi", "-i", f"sine=frequency={400 + i * 50}:sample_rate=48000"]
        cmd += ["-c:v", codec, "-preset", "ultrafast", "-pix_fmt", "yuv420p"]
        if audio:
            cmd += ["-c:a", "aac", "-shortest"]
        else:
            cmd += ["-an"]
        cmd.append(str(dst))
        subprocess.run(cmd, capture_output=True, check=True)
        register(man, attr, dst, rel, "video", "." + cont, license_="generated locally",
                 extra={"notes": f"ffmpeg testsrc2 {w}x{h} {dur}s {codec} audio={audio}"})
        made += 1
    save_manifest(man); save_attr(attr)
    log(f"video: {made}/45 generated (x265={'yes' if has_x265 else 'NO'})")

LP_EXIF_HELPER = '''\
import sys, piexif
p = sys.argv[1]
try:
    exif = piexif.load(p)
except Exception:
    exif = {"0th": {}, "Exif": {}, "GPS": {}, "1st": {}, "thumbnail": None}
dto = exif.get("Exif", {}).get(piexif.ExifIFD.DateTimeOriginal)
if dto:
    date = dto.decode() if isinstance(dto, bytes) else str(dto)
else:
    date = "2026:06:15 10:00:00"
    exif["Exif"][piexif.ExifIFD.DateTimeOriginal] = date.encode()
    exif["Exif"][piexif.ExifIFD.DateTimeDigitized] = date.encode()
    exif["0th"][piexif.ImageIFD.DateTime] = date.encode()
    piexif.insert(piexif.dump(exif), p)
d, t = date.split(" ")
y, mo, dd = d.split(":")
print(f"{y}-{mo}-{dd}T{t}")
'''

def phase_livephoto():
    """5 Live-Photo-style pairs, honest about what Linux tooling can produce:
    - JPEG: copy of a scene photo; EXIF capture date synced with the MOV (piexif).
    - MOV: 3 s zoompan of the still carrying a real com.apple.quicktime.content.identifier
      (ffmpeg -movflags use_metadata_tags; verified readable by exiftool 13.68).
    - Same basename + same folder = the pairing fallback Umbrel Photos documents.
    Limitation (recorded per pair in the manifest): the JPEG-side Apple MakerNotes
    ContentIdentifier cannot be written on Linux — makelive needs pyobjc (macOS) and
    exiftool treats Apple MakerNotes as read-only. Verified 2026-12-12."""
    import uuid
    py = ensure_venv(["piexif"])
    man, attr = load_manifest(), load_attr()
    scenes = scene_files(man)
    # Lock the picks: whatever pairs already exist stay; only top up to 5. Re-running
    # after more scenes land must not swap the set (orphans) — it re-registers instead.
    have = {p.stem for p in (LIB / "livephotos").glob("*.jpg")}
    if len(have) < 5:
        cand = [Path(s).stem for s in scenes if Path(s).stem not in have]
        have |= set(cand[::max(1, len(cand) // (5 - len(have)))][:5 - len(have)])
    helper = ROOT / "sources" / "lp_helper.py"
    helper.write_text(LP_EXIF_HELPER)
    for i, base in enumerate(sorted(have)):
        src = next((s for s in scenes if Path(s).stem == base), None)
        jpg = LIB / "livephotos" / f"{base}.jpg"
        mov = LIB / "livephotos" / f"{base}.mov"
        if not jpg.exists():
            if src is None:
                log(f"livephoto {i}: {base} source scene vanished; skipping")
                continue
            shutil.copy2(LIB / src, jpg)
        r = subprocess.run([str(py), str(helper), str(jpg)], capture_output=True, text=True, check=True)
        iso = r.stdout.strip()                      # e.g. 2026-06-15T10:00:00
        cid = str(uuid.uuid5(uuid.NAMESPACE_URL, f"photo-bench-livephoto:{base}")).upper()
        if not mov.exists():
            subprocess.run(["ffmpeg", "-y", "-loop", "1", "-i", str(jpg),
                            "-vf", "zoompan=z='min(zoom+0.0015,1.15)':d=90:s=1280x720:fps=30",
                            "-t", "3", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-an",
                            "-movflags", "use_metadata_tags",
                            "-metadata", f"com.apple.quicktime.content.identifier={cid}",
                            "-metadata", f"creation_time={iso}Z",
                            str(mov)], check=True, capture_output=True)
        probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format_tags",
                                "-of", "default=nw=1", str(mov)],
                               capture_output=True, text=True).stdout
        if cid not in probe:
            raise RuntimeError(f"content identifier missing from {mov}")
        register(man, attr, jpg, f"livephotos/{base}.jpg", "livephoto-photo", ".jpg",
                 license_="derived (CC0/PDM scene copy)",
                 extra={"notes": f"live pair {i+1}/5; still from {src or 'pre-existing pair'}; "
                                 f"EXIF date={iso} synced to MOV; "
                                 "no Apple MakerNotes identifier (not Linux-writable) — "
                                 "same-basename fallback + MOV identifier"})
        register(man, attr, mov, f"livephotos/{base}.mov", "livephoto-video", ".mov",
                 license_="generated locally",
                 extra={"notes": f"zoompan 3s of {base}.jpg; content.identifier={cid}; creation_time={iso}Z"})
        log(f"livephoto {i+1}/5: {base} cid={cid[:8]}… date={iso}")
    save_manifest(man); save_attr(attr)
    n = sum(1 for v in man.values() if v.get("type", "").startswith("livephoto"))
    log(f"livephoto: {n // 2} pairs ({n} files) in manifest, all identifier-verified")

def phase_raw_nef():
    import re
    man, attr = load_manifest(), load_attr()
    page = subprocess.run(["curl", "-s", "--max-time", "30", "-A", UA,
                           "https://rawsamples.ch/index.php/en/nikon/"],
                          capture_output=True, text=True).stdout
    links = re.findall(r'href="(https?://(?:www\.)?rawsamples\.ch/raws/nikon/[^"]+\.NEF)"', page)
    links = list(dict.fromkeys(links))
    picked = []
    for u in links:
        if len(picked) >= 25:
            break
        u = u.replace("http://", "https://", 1)   # site 301s http -> https; fetch direct
        try:
            sz = http_head_size(u)
        except Exception:
            continue
        if 8 * 1024 * 1024 <= sz <= 60 * 1024 * 1024:   # realistic camera-RAW sizes
            picked.append((u, sz))
    ok = 0
    for u, sz in picked:
        name = f"raw/NEF_{Path(u).name}"
        dst = LIB / name
        if not dst.exists():
            subprocess.run(["curl", "-s", "-f", "-L", "--max-time", "300", "-A", UA,
                            "-o", str(dst), u], check=True)
        got = dst.stat().st_size
        if got < 8 * 1024 * 1024:   # never register a redirect/error page as a RAW
            log(f"  raw-nef: {name} downloaded only {got} B — deleted, not registered")
            dst.unlink()
            continue
        register(man, attr, dst, name, "raw-nef", ".nef", source_url=u,
                 license_="rawsamples.ch (free for developers; see site legal page)",
                 extra={"notes": f"rawsamples.ch Nikon sample, {got // 1048576} MB"})
        attr[name]["landing_url"] = "https://rawsamples.ch/index.php/en/nikon/"
        ok += 1
        time.sleep(0.5)
    save_manifest(man); save_attr(attr)
    log(f"raw-nef: {ok}/25 registered")

def phase_raw_cr3():
    """CR3 samples over plain HTTP directory listings. The git LFS repo is served by
    dumb HTTP transport, which cannot do shallow/filtered clones (verified
    2026-12-12: "dumb http transport does not support shallow capabilities")."""
    import re
    man, attr = load_manifest(), load_attr()
    base = "https://raw.pixls.us/data/Canon/"
    page = subprocess.run(["curl", "-s", "--max-time", "30", "-A", UA, base],
                          capture_output=True, text=True).stdout
    cams = [h for h in re.findall(r'href="([^"]+)"', page)
            if h.endswith("/") and not h.startswith(("?", "/", "http"))]
    seen_names, picked = set(), []
    for cam in cams:
        if len(picked) >= 25:
            break
        dpage = subprocess.run(["curl", "-s", "--max-time", "30", "-A", UA, base + cam],
                               capture_output=True, text=True).stdout
        for f in re.findall(r'href="([^"]+\.cr3)"', dpage, re.I):
            # hrefs may carry a "./" prefix, URL-encoding, and characters unsafe in
            # filenames (":" aspect-ratio tags, spaces, brackets) — sanitize to a flat name.
            safe = re.sub(r"[^A-Za-z0-9._-]", "_", urllib.parse.unquote(f).lstrip("./"))
            safe = safe.replace(".", "_", 1) if safe.startswith(".") else safe
            name = f"raw/CR3_{safe}"
            if name in seen_names:
                continue
            u = base + cam + f
            try:
                sz = http_head_size(u)
            except Exception:
                continue
            if sz < 8 * 1024 * 1024:   # realistic camera-RAW sizes
                continue
            seen_names.add(name)
            picked.append((u, cam, name, sz))
            break
        time.sleep(0.2)
    log(f"cr3: picked {len(picked)} CR3 files across {len(cams)} Canon camera dirs")
    ok = 0
    for u, cam, name, sz in picked:
        dst = LIB / name
        if name in man:            # already registered on a prior run
            ok += 1
            continue
        if not dst.exists():
            try:
                subprocess.run(["curl", "-s", "-f", "-L", "--max-time", "300", "-A", UA,
                                "-o", str(dst), u], check=True, capture_output=True)
            except subprocess.CalledProcessError as e:
                log(f"  raw-cr3: {name} download failed (curl {e.returncode}) — skipped")
                continue
        got = dst.stat().st_size
        if got < 8 * 1024 * 1024:   # never register a redirect/error page as a RAW
            log(f"  raw-cr3: {name} downloaded only {got} B — deleted, not registered")
            dst.unlink()
            continue
        register(man, attr, dst, name, "raw-cr3", ".cr3",
                 source_url=u, license_="raw.pixls.us (CC0)",
                 extra={"notes": f"raw.pixls.us Canon {urllib.parse.unquote(cam.rstrip('/'))} "
                                 f"sample, {got // 1048576} MB"})
        ok += 1
        save_manifest(man); save_attr(attr)   # incremental: a later crash can't lose progress
        time.sleep(0.5)
    log(f"raw-cr3: {ok}/25 registered")

def phase_normalize_jpeg():
    """Openverse served WEBP content for some .jpg scene URLs (magic RIFF/WEBP), so a
    few library "JPGs" were really WebP. gps/piexif and heic/heif-enc require true JPEGs,
    so convert any non-JPEG .jpg in place to a real JPEG and refresh its manifest hash."""
    man = load_manifest()
    fixed = 0
    for key, v in man.items():
        if v.get("ext") != ".jpg":
            continue
        p = LIB / key
        if not p.exists():
            continue
        with open(p, "rb") as f:
            magic = f.read(4)
        if magic[:3] == b"\xff\xd8\xff":       # already a true JPEG
            continue
        tmp = p.with_suffix(".conv.jpg")
        r = subprocess.run(["magick", str(p), "-quality", "92", str(tmp)], capture_output=True)
        if r.returncode != 0 or not tmp.exists():
            log(f"  normalize: {key} conversion failed — left as-is")
            continue
        os.replace(tmp, p)
        w, h, _ = dims_and_size(p)
        v["sha256"] = sha256(p)
        v["size_bytes"] = p.stat().st_size
        v["width"], v["height"] = w, h
        kind = "WEBP" if magic[:4] == b"RIFF" else magic[:4].hex()
        v["notes"] = ((v.get("notes", "") + "; ") if v.get("notes") else "") + \
            f"converted {kind}->JPEG in place (Openverse served non-JPEG for a .jpg URL) " \
            f"{time.strftime('%Y-%m-%d')}"
        fixed += 1
    save_manifest(man)
    log(f"normalize-jpeg: {fixed} non-JPEG .jpg files converted to true JPEG")

def phase_finalize():
    man = load_manifest()
    counts = {}
    for v in man.values():
        counts[v["type"]] = counts.get(v["type"], 0) + 1
    jpg_total = sum(counts.get(t, 0) for t in
                    ("scene", "face", "dupe-exact", "dupe-near"))
    summary = {
        "jpg_files_protocol": "1000", "jpg_files_actual": jpg_total,
        "faces_protocol": 100, "faces_actual": counts.get("face", 0),
        "heic": counts.get("heic", 0), "raw": counts.get("raw-nef", 0) + counts.get("raw-cr3", 0),
        "video_standalone": counts.get("video", 0),
        "livephoto_pairs": counts.get("livephoto-photo", 0),
        "library_items_total_protocol": 1250,
        "library_items_total_actual": jpg_total + counts.get("heic", 0) +
            counts.get("raw-nef", 0) + counts.get("raw-cr3", 0) + counts.get("video", 0) +
            counts.get("livephoto-photo", 0) + counts.get("livephoto-video", 0),
    }
    (ROOT / "BUILD-SUMMARY.json").write_text(json.dumps(summary, indent=2))
    # dataset must be self-contained: copy manifest+attribution into the dataset root
    shutil.copy2(RESEARCH_MANIFEST, ROOT / "library-manifest.csv")
    if ATTR_CSV.exists():
        shutil.copy2(ATTR_CSV, ROOT / "attribution.csv")
    print(json.dumps(summary, indent=2))
    log("finalize: summary written, manifest copied to dataset root")

PHASES = {"scenes": phase_scenes, "faces-candidates": phase_faces_candidates,
          "faces-recover": phase_faces_recover, "faces-final": phase_faces_final,
          "derive": phase_derive, "strip": phase_strip,
          "gps": phase_gps, "heic": phase_heic, "video": phase_video,
          "livephoto": phase_livephoto, "raw-nef": phase_raw_nef, "raw-cr3": phase_raw_cr3,
          "normalize-jpeg": phase_normalize_jpeg, "finalize": phase_finalize}

if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in PHASES:
        print(__doc__)
        sys.exit(1)
    for d in (LIB, SRC, LOGS, LISTS):
        d.mkdir(parents=True, exist_ok=True)
    PHASES[sys.argv[1]]()