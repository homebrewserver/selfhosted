#!/usr/bin/env python3
"""Runs INSIDE the librephotos backend container. Face clustering vs ground truth.
Identity parsed from photo path: faces/<identity>_NN.jpg (matches manifest face_subject)."""
import django, os, json, re, sys
from collections import defaultdict, Counter
os.environ['DJANGO_SETTINGS_MODULE'] = 'librephotos.settings.production'
sys.path.insert(0, '/code')
django.setup()
from api.models import Face, Cluster

def photo_relpath(photo):
    if photo is None: return None
    f = photo.files.first()
    if f is None or not f.path: return None
    return f.path.lstrip('/').removeprefix('data/')

GT_RE = re.compile(r'^faces/([a-z]+)_\d+\.(jpg|jpeg|png)$')
gt_faces = defaultdict(list)
gt_face_count = 0
total = 0
for face in Face.objects.select_related('photo').iterator():
    total += 1
    rel = photo_relpath(face.photo)
    if not rel: continue
    m = GT_RE.match(rel)
    if m:
        gt_face_count += 1
        gt_faces[m.group(1)].append(face.cluster_id)

print('total Face rows:', total, '| Cluster rows:', Cluster.objects.count())
print('GT face photos with a detected face:', gt_face_count, '/ 39')
print()
purity = {}
print('=== per-identity clustering ===')
for ident in ['chaplin', 'einstein', 'curie', 'earhart']:
    cids = gt_faces.get(ident, [])
    cnt = Counter(c for c in cids if c is not None)
    distinct = len(cnt)
    largest = cnt.most_common(1)[0][1] if cnt else 0
    p = round(largest / len(cids), 2) if cids else 0
    purity[ident] = p
    print(f'  {ident:9} faces={len(cids):2}  distinct_clusters={distinct:2}  dominant_holds={largest}/{len(cids)}  purity={p}  clusters={cnt.most_common(3)}')

print()
print('purity:', purity)
json.dump({'total_faces': total, 'clusters': Cluster.objects.count(),
           'gt_faces_detected': gt_face_count, 'purity': purity,
           'per_identity': {k: {'faces': len(v), 'distinct_clusters': len(set(c for c in v if c is not None))} for k, v in gt_faces.items()}},
          open('/tmp/lp-faces-analysis.json', 'w'), indent=1)
print('SAVED /tmp/lp-faces-analysis.json')