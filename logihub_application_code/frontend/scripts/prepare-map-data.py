"""Bundle a simplified Natural Earth 5.1.2 basemap; no runtime tile requests."""
import json
import csv
import math
import urllib.request
from pathlib import Path

SOURCE = "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/v5.1.2/geojson/ne_50m_admin_0_countries.geojson"


def simplify(points, tolerance=0.012):
    if len(points) <= 2:
        return points
    a, b = points[0], points[-1]
    dx, dy = b[0] - a[0], b[1] - a[1]
    denominator = dx * dx + dy * dy
    distances = []
    for x, y in points[1:-1]:
        t = max(0, min(1, ((x-a[0])*dx + (y-a[1])*dy) / denominator)) if denominator else 0
        distances.append(math.hypot(x - a[0] - t*dx, y - a[1] - t*dy))
    distance = max(distances, default=0)
    if distance <= tolerance:
        return [a, b]
    split = distances.index(distance) + 1
    return simplify(points[:split+1], tolerance)[:-1] + simplify(points[split:], tolerance)


def main():
    with urllib.request.urlopen(SOURCE, timeout=30) as response:
        source = json.load(response)
    countries = []
    for feature in source["features"]:
        name = feature["properties"]["ADMIN"]
        if name not in {"South Korea", "North Korea", "Japan", "China"}:
            continue
        geometry = feature["geometry"]
        polygons = geometry["coordinates"] if geometry["type"] == "MultiPolygon" else [geometry["coordinates"]]
        rings = []
        for polygon in polygons:
            ring = polygon[0]
            if max(p[0] for p in ring) < 122 or min(p[0] for p in ring) > 134:
                continue
            if max(p[1] for p in ring) < 30 or min(p[1] for p in ring) > 42:
                continue
            points = [[round(x, 4), round(y, 4)] for x, y in simplify(ring)]
            if len(points) >= 4:
                rings.append(points)
        countries.append({"name": name, "polygons": rings})
    target = Path(__file__).resolve().parents[1] / "src" / "data" / "korea-map.json"
    master = Path(__file__).resolve().parents[2] / "backend" / "mocks" / "group_A_data" / "region_master.csv"
    with master.open(encoding="utf-8-sig", newline="") as stream:
        regions = [{"id": row["region_id"], "lat": float(row["lat"]), "lon": float(row["lon"])}
                   for row in csv.DictReader(stream)]
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps({"source": SOURCE, "attribution": "Natural Earth (public domain)",
                                  "countries": countries, "regions": regions}, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"Bundled {len(countries)} countries: {target.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
