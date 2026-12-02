"""Inspect the raw KIET GeoJSON and create a basic geometry preview.

This is a diagnostic step only. It does not yet infer walkability or
connectivity; those require validation before the graph is built.
"""
from __future__ import annotations
import json
from collections import Counter
from pathlib import Path
import matplotlib.pyplot as plt
from matplotlib.patches import Polygon as MplPolygon

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "backend" / "data" / "export.geojson"
RESULTS = ROOT / "results"


def iter_coords(coords):
    if isinstance(coords, (list, tuple)) and len(coords) >= 2 and all(isinstance(v, (int, float)) for v in coords[:2]):
        yield float(coords[0]), float(coords[1])
    elif isinstance(coords, (list, tuple)):
        for item in coords:
            yield from iter_coords(item)


def main():
    if not DATA.exists():
        raise FileNotFoundError(f"GeoJSON not found: {DATA}")
    data = json.loads(DATA.read_text(encoding="utf-8"))
    features = data.get("features", [])
    geom_counts = Counter()
    highway_counts = Counter()
    building_names = []
    all_xy = []
    for feature in features:
        props = feature.get("properties") or {}
        geom = feature.get("geometry") or {}
        geom_type = geom.get("type", "Unknown")
        geom_counts[geom_type] += 1
        if props.get("highway"):
            highway_counts[str(props["highway"])] += 1
        if props.get("building") and props.get("name"):
            building_names.append(str(props["name"]))
        all_xy.extend(iter_coords(geom.get("coordinates", [])))

    RESULTS.mkdir(parents=True, exist_ok=True)
    summary = {
        "feature_count": len(features),
        "geometry_types": dict(geom_counts),
        "highway_types": dict(highway_counts),
        "named_buildings": sorted(set(building_names)),
        "bbox_lon_lat": [
            min(x for x, _ in all_xy), min(y for _, y in all_xy),
            max(x for x, _ in all_xy), max(y for _, y in all_xy),
        ] if all_xy else None,
        "note": "Raw feature counts only; path connectivity and campus boundary still need validation."
    }
    (RESULTS / "map_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    fig, ax = plt.subplots(figsize=(12, 10))
    for feature in features:
        props = feature.get("properties") or {}
        geom = feature.get("geometry") or {}
        typ = geom.get("type")
        coords = geom.get("coordinates")
        if not coords:
            continue
        if typ == "LineString":
            pts = list(iter_coords(coords))
            if len(pts) >= 2:
                xs, ys = zip(*pts)
                # Distinguish footways from other mapped roads.
                width = 1.6 if props.get("highway") == "footway" else 0.8
                ax.plot(xs, ys, linewidth=width, alpha=0.85)
        elif typ == "Polygon":
            # GeoJSON polygon coordinates: list of rings; use outer ring.
            ring = coords[0] if coords else []
            pts = list(iter_coords(ring))
            if len(pts) >= 3:
                ax.add_patch(MplPolygon(pts, closed=True, fill=True, alpha=0.22, linewidth=0.7))
                if props.get("name"):
                    cx = sum(x for x, _ in pts[:-1] or pts) / max(1, len(pts[:-1] or pts))
                    cy = sum(y for _, y in pts[:-1] or pts) / max(1, len(pts[:-1] or pts))
                    ax.text(cx, cy, str(props["name"]), fontsize=6, ha="center", va="center")
    ax.set_title("KIET campus — raw OpenStreetMap GeoJSON preview\nDiagnostic view; not yet a validated robot navigation map")
    ax.set_xlabel("Longitude")
    ax.set_ylabel("Latitude")
    ax.set_aspect("equal", adjustable="datalim")
    ax.grid(True, alpha=0.2)
    fig.tight_layout()
    fig.savefig(RESULTS / "campus_map_preview.png", dpi=180)
    print(json.dumps(summary, indent=2))
    print(f"\nSaved preview: {RESULTS / 'campus_map_preview.png'}")
    print(f"Saved summary: {RESULTS / 'map_summary.json'}")

if __name__ == "__main__":
    main()
