#!/usr/bin/env python3
"""Bring a downloaded Qwen4 GGUF up to the current Hub version when only its MTP layer
(the blk.40.* tensors) changed, by downloading just that byte range.

It writes only when the local header equals the Hub file's header (same tensor layout),
and afterwards checks the whole file's sha256 against the Hub's LFS hash. If that check
fails the file must be downloaded again in full.

usage: update_mtp.py REPO PATH_IN_REPO LOCAL_FILE
"""
import hashlib, os, struct, sys, urllib.request, json

REPO, RP, F = sys.argv[1:4]
URL = f"https://huggingface.co/{REPO}/resolve/main/{RP}"
FIX = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 7: 1, 10: 8, 11: 8, 12: 8}


def get(a, b):
    req = urllib.request.Request(URL, headers={"Range": f"bytes={a}-{b - 1}", "User-Agent": "gguf-mtp-update"})
    with urllib.request.urlopen(req) as r:
        return r.read()


def parse(b):
    def skip(p, t):
        if t in FIX: return p + FIX[t]
        if t == 8: return p + 8 + struct.unpack_from("<Q", b, p)[0]
        et, n = struct.unpack_from("<IQ", b, p); p += 12
        if et in FIX: return p + n * FIX[et]
        for _ in range(n): p = skip(p, et)
        return p
    _, nt, nkv = struct.unpack_from("<IQQ", b, 4)
    p, align, offs = 24, 32, []
    for _ in range(nkv):
        kl = struct.unpack_from("<Q", b, p)[0]; key = b[p + 8:p + 8 + kl]
        t = struct.unpack_from("<I", b, p + 8 + kl)[0]; p += 12 + kl
        if key == b"general.alignment": align = struct.unpack_from("<I", b, p)[0]
        p = skip(p, t)
    for _ in range(nt):
        nl = struct.unpack_from("<Q", b, p)[0]; name = b[p + 8:p + 8 + nl]; p += 8 + nl
        nd = struct.unpack_from("<I", b, p)[0]; p += 8 + 8 * nd
        offs.append((struct.unpack_from("<Q", b, p)[0], name.startswith(b"blk.40.")))
        p += 8
    offs.sort()
    data = p + (-p) % align
    idx = [i for i, (_, m) in enumerate(offs) if m]
    lo = data + offs[idx[0]][0]
    hi = data + offs[idx[-1] + 1][0] if idx[-1] + 1 < len(offs) else None
    # the blk.40 tensors must be one contiguous run, or a single range would be wrong
    assert idx == list(range(idx[0], idx[-1] + 1)), "MTP tensors are not contiguous"
    return p, lo, hi


d = os.path.dirname(RP)
tree = json.load(urllib.request.urlopen(f"https://huggingface.co/api/models/{REPO}/tree/main" + (f"/{d}" if d else "")))
entry = next(e for e in tree if e["path"] == RP)
want = entry["lfs"]["oid"]
size = os.path.getsize(F)
assert size == entry["size"], "size differs from the Hub file: download it again"
head = open(F, "rb").read(64 << 20)
hend, lo, hi = parse(head)
hi = hi or size
remote_head = get(0, hend)
if remote_head != head[:hend]:
    sys.exit("header differs from the Hub file: download it again")
print(f"MTP range {lo}..{hi} ({(hi - lo) / 1e9:.2f} GB)")
new = get(lo, hi)
assert len(new) == hi - lo
with open(F, "r+b") as fh:
    fh.seek(lo); fh.write(new); fh.flush(); os.fsync(fh.fileno())
h = hashlib.sha256()
with open(F, "rb") as fh:
    while c := fh.read(64 << 20):
        h.update(c)
print("sha256", h.hexdigest(), "hub", want, "MATCH" if h.hexdigest() == want else "MISMATCH: download again")
