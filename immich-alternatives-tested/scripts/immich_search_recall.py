"""Immich smart search recall for the planted targets.

Usage: IMMICH_URL=http://localhost:2283 IMMICH_EMAIL=... IMMICH_PASSWORD=... \
       python3 immich_search_recall.py library-manifest.csv out.json

For each query it asks Immich for its first 100 results, then counts how many
are planted targets (ground truth from the manifest) at several list lengths:
10, 56 (the length of LibrePhotos' own list for "dog") and 100.
Ranking is Immich's own order; nothing is re-sorted.
"""
import csv, json, os, sys, urllib.request

URL = os.environ.get("IMMICH_URL", "http://localhost:2283")


def post(path, body, token=None):
    req = urllib.request.Request(
        URL + path, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json",
                 **({"Authorization": f"Bearer {token}"} if token else {})})
    return json.load(urllib.request.urlopen(req))


token = post("/api/auth/login", {"email": os.environ["IMMICH_EMAIL"],
                                 "password": os.environ["IMMICH_PASSWORD"]})["accessToken"]

truth = {k: set() for k in ["dog", "beach", "birthday", "einstein", "chaplin"]}
for r in csv.DictReader(open(sys.argv[1])):
    name = os.path.basename(r["filename"])
    for col in ("search_target", "face_subject"):
        if r[col].strip() in truth:
            truth[r[col].strip()].add(name)
truth["dog on the beach"] = truth["dog"] | truth["beach"]  # lenient proxy

out = []
for q in ["dog", "beach", "birthday", "dog on the beach", "einstein", "chaplin"]:
    items = post("/api/search/smart", {"query": q, "size": 100}, token)["assets"]["items"]
    names = [i["originalFileName"] for i in items]
    hits = [n in truth[q] for n in names]
    out.append({"query": q, "ground_truth": len(truth[q]), "returned": len(names),
                **{f"hits_in_first_{n}": sum(hits[:n]) for n in (10, 56, 100)},
                "ranked_hits": hits})
    print(q, out[-1]["ground_truth"], {k: v for k, v in out[-1].items() if k.startswith("hits")})
json.dump(out, open(sys.argv[2], "w"), indent=1)
