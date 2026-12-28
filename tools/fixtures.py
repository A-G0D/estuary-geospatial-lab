"""Regenerate coastline display paths and synthetic example from pinned Natural Earth."""

import csv
import hashlib
import json
import math
import random
import sys
from pathlib import Path

import shapely as geo
from shapely.geometry import shape

source = Path(sys.argv[1]).read_bytes()
if (
    hashlib.sha256(source).hexdigest()
    != "e874b27a51d146452be360cafb3cc50c86001074a67d534113e6534682f9826b"
):
    raise ValueError("Expected Natural Earth v5.1.2 ne_50m_land.geojson")

land = [shape(f["geometry"]) for f in json.loads(source)["features"]]
paths = []
for feature in land:
    for polygon in geo.get_parts(feature.simplify(0.033)):
        if polygon.area > 0.001:
            paths.append(
                [
                    [[round(x, 4), round(y, 4)] for x, y in ring.coords]
                    for ring in geo.get_rings(polygon)
                ]
            )
Path("web/land.json").write_text(json.dumps(paths, separators=(",", ":")) + "\n")

random.seed(134)
sites = []
coast = geo.STRtree(land)
while len(sites) < 84:
    x, y = round(random.uniform(1.2, 15.6), 4), round(random.uniform(36.8, 43.2), 4)
    if x > 11.5 and y > 41.6 or x > 14.5 and y > 40.5:
        continue
    if len(coast.query(geo.Point(x, y).buffer(0.12), predicate="intersects")):
        continue
    if all(math.hypot(0.77 * (x - a), y - b) > 0.5 for a, b in sites):
        sites.append((x, y))

with open("examples/sea.csv", "w", newline="") as out:
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["lon", "lat", "date", "value"])
    for d in range(1, 15):
        for x, y in sites:
            v = (
                23.5
                - 0.74 * (y - 40)
                + 0.65 * math.sin(x * 0.66)
                + 0.07 * d
                + random.gauss(0, 0.40)
            )
            writer.writerow(
                [
                    x,
                    y,
                    f"2025-06-{d:02d}",
                    "" if random.random() < 0.08 else round(v, 2),
                ]
            )
features = []
for a, b, name in [
    (1, 5.6, "Balearic"),
    (5.6, 9.4, "Sardinian"),
    (9.4, 16, "Tyrrhenian"),
]:
    ring = [[a, 36.5], [b, 36.5], [b, 43.5], [a, 43.5], [a, 36.5]]
    features.append(
        {
            "type": "Feature",
            "properties": {"name": name},
            "geometry": {"type": "Polygon", "coordinates": [ring]},
        }
    )
Path("examples/sectors.geojson").write_text(
    json.dumps({"type": "FeatureCollection", "features": features}, indent=2) + "\n"
)
