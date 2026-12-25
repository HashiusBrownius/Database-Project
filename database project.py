import json
import random
from pathlib import Path

# === CONFIG ===
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
OUT_DIR = BASE_DIR / "prepared_data"
POI_FILE = DATA_DIR / "points_of_interest.geojson"
BOUNDARY_FILE = DATA_DIR / "mys_admin2.geojson"

TIERS = [100, 1000, 10000, 100000]
RANDOM_SEED = 42
TEXT_FIELDS = ["name", "amenity", "shop", "tourism"]

def is_valid_point(feature):
    geom = feature.get("geometry")
    if not geom or geom.get("type") != "Point":
        return False
    coords = geom.get("coordinates")
    if not isinstance(coords, list) or len(coords) < 2:
        return False
    lon, lat = coords[0], coords[1]
    return (
        isinstance(lon, (int, float))
        and isinstance(lat, (int, float))
        and -180.0 <= lon <= 180.0
        and -90.0 <= lat <= 90.0
    )

def clean_poi(feature, idx):
    props = feature.get("properties") or {}
    lon, lat = feature["geometry"]["coordinates"][:2]
    cleaned = {
        "id": idx,
        "location": {"type": "Point", "coordinates": [float(lon), float(lat)]},
    }
    for field in TEXT_FIELDS:
        val = props.get(field)
        cleaned[field] = str(val).strip() if val not in (None, "") else "unknown"
    return cleaned

def main():
    OUT_DIR.mkdir(exist_ok=True)

    print("Loading POI GeoJSON...")
    with open(POI_FILE, "r", encoding="utf-8") as f:
        poi_data = json.load(f)

    valid_pois = [
        clean_poi(feat, i)
        for i, feat in enumerate(poi_data["features"])
        if is_valid_point(feat)
    ]
    print(f"Total valid Point features: {len(valid_pois)}")

    # Nested sampling with fixed seed 42
    rng = random.Random(RANDOM_SEED)
    max_tier = max(TIERS)
    if len(valid_pois) < max_tier:
        raise ValueError(f"Only {len(valid_pois)} valid points found; need {max_tier}.")

    shuffled = rng.sample(valid_pois, max_tier)
    for tier in TIERS:
        subset = shuffled[:tier]
        out_path = OUT_DIR / f"pois_{tier}.json"
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(subset, f)
        print(f"Saved {out_path} ({len(subset)} records)")

    print("Loading Admin 2 Boundaries GeoJSON...")
    with open(BOUNDARY_FILE, "r", encoding="utf-8") as f:
        boundary_data = json.load(f)

    boundaries = []
    for i, feat in enumerate(boundary_data["features"]):
        geom = feat.get("geometry")
        if geom and geom.get("type") in ("Polygon", "MultiPolygon"):
            props = feat.get("properties") or {}
            name = (
                props.get("ADM2_EN")
                or props.get("adm2_name")
                or props.get("name")
                or f"district_{i}"
            )
            boundaries.append({
                "id": i,
                "district_name": str(name),
                "geometry": geom,
            })

    out_b = OUT_DIR / "admin_boundaries.json"
    with open(out_b, "w", encoding="utf-8") as f:
        json.dump(boundaries, f)
    print(f"Saved {out_b} ({len(boundaries)} polygons)")

if __name__ == "__main__":
    main()