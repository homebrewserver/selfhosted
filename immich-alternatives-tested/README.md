# Immich alternatives tested

Scripts and raw results for the article
[Immich alternatives tested on one 1,144-photo library](https://homebrewserver.club/immich-alternatives-tested.html)
(Immich v3.4.2, PhotoPrism 261029, LibrePhotos 1.8.0, Lychee v7.13.1, Ente quickstart server).
Everything ran on one machine (Ryzen 9 5900X, 62 GiB RAM, NVMe, CPU only) on 12 to 13 December 2026.

The scripts are exactly as they were run, except that personal paths were replaced with
relative ones and credentials were removed. Fill in your own paths and the passwords the
compose files read from the environment.

## The library

`results/library-manifest.csv` lists every file with its SHA-256, size, licence and what it
is for (`search_target`, `face_subject`, duplicates, GPS, HEIC, RAW). `results/library-attribution.csv`
has the source and licence of each photo. `scripts/build_library.py` rebuilds the library
from the Openverse API (CC0 or public domain), so a rebuild may not return the same photos;
the manifest is the record of what was tested.

## Search results

| File | What it holds |
|---|---|
| `scripts/immich_search_recall.py` | Asks Immich for its first 100 results per query and counts planted targets in the first 10, 56 and 100 |
| `results/immich-search-recall.json` | Its output, including the ranked hit/miss list for every query |
| `results/librephotos-search-results.json` | LibrePhotos' results for the same six queries; it returned 56 for "dog" and 18 for "beach" |
| `results/photoprism-search-results.json` | PhotoPrism's results |
| `results/immich-search-hitrate.csv`, `results/immich-search-latency.csv` | Top-10 hit rate and response times for Immich |

"Dog" has 70 planted targets. Planted targets found:

| | First 10 | First 56 | First 100 | All returned |
|---|---|---|---|---|
| Immich | 10 | 42 | 60 | not measured beyond 100 |
| LibrePhotos | 10 | 47 | n/a | 47 of its 56 results (it returns no more) |

The 56 cut-off is the length of LibrePhotos' own list. It is a choice made for the article,
and it puts Immich at a disadvantage, because Immich keeps returning results past 56.
Read the "first 100" column for Immich's recall. We did not find out why LibrePhotos stops at 56.

## Other results

`results/*-sampler.log`, `*-ram.log` and `*-metrics.txt` are the memory and time samples
for each app's first import. The scripts that produced them are in `scripts/`:
the compose file for each app, the Immich upload and job samplers, the LibrePhotos scan
and face scripts, and the PhotoPrism index script.

Not included: the library itself (3.7 GB), model caches, databases and screenshots.
