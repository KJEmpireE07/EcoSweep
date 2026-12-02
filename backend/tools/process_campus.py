"""Create a first-pass KIET-only map by deriving a boundary from campus buildings.

This is an approximation for inspection, not a surveyed legal campus boundary.
It deliberately excludes the detached ITS Hospital polygon and a remote
unnamed building, then clips mapped paths to a buffered convex hull of the
remaining campus building footprints. Review the preview before navigation use.
"""
from __future__ import annotations
import json
from collections import Counter
from pathlib import Path
import matplotlib.pyplot as plt
from matplotlib.patches import Polygon as MplPolygon
from shapely.geometry import shape, mapping, Polygon, MultiPolygon, LineString, MultiLineString, GeometryCollection
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "backend" / "data" / "export.geojson"
OUT = ROOT / "backend" / "data" / "kiet_campus.geojson"
RESULTS = ROOT / "results"
PREVIEW = RESULTS / "kiet_campus_filtered_preview.png"
SUMMARY = RESULTS / "campus_processing_summary.json"

# Approximate 10–15 m margin around the hull in this latitude band.
BOUNDARY_BUFFER_DEGREES = 0.00012


def polygon_parts(geom):
    if geom.geom_type == "Polygon":
        return [geom]
    if geom.geom_type == "MultiPolygon":
        return list(geom.geoms)
    return []


def line_parts(geom):
    if geom.geom_type == "LineString":
        return [geom]
    if geom.geom_type == "MultiLineString":
        return list(geom.geoms)
    if geom.geom_type == "GeometryCollection":
        out = []
        for g in geom.geoms:
            out.extend(line_parts(g))
        return out
    return []


def main():
    data = json.loads(SOURCE.read_text(encoding="utf-8"))
    features = data.get("features", [])
    buildings = []
    path_features = []
    excluded_buildings = []

    for feature in features:
        geom_data = feature.get("geometry")
        if not geom_data:
            continue
        geom = shape(geom_data)
        props = feature.get("properties") or {}
        if props.get("building"):
            c = geom.centroid
            # The export includes a detached large polygon to the west (ITS
            # Hospital) and an isolated unnamed building north of the campus.
            if (c.x < 77.4960 and c.y < 28.7530) or c.y > 28.7550:
                excluded_buildings.append(props.get("name") or "unnamed building")
            else:
                buildings.append((feature, geom))
        elif props.get("highway") and geom.geom_type in {"LineString", "MultiLineString"}:
            path_features.append((feature, geom))

    if len(buildings) < 5:
        raise RuntimeError("Too few campus buildings found to derive a provisional boundary.")

    building_union = unary_union([g for _, g in buildings])
    boundary = building_union.convex_hull.buffer(BOUNDARY_BUFFER_DEGREES)

    kept = []
    clipped_paths = 0
    dropped_paths = 0
    for feature, geom in path_features:
        clipped = geom.intersection(boundary)
        parts = [p for p in line_parts(clipped) if p.length > 0.000015]
        if not parts:
            dropped_paths += 1
            continue
        if geom.length - sum(p.length for p in parts) > 0.00001:
            clipped_paths += 1
        for part in parts:
            f = {"type": "Feature", "properties": dict(feature.get("properties") or {}), "geometry": mapping(part)}
            kept.append(f)

    for feature, geom in buildings:
        # Keep the original complete building footprint when it intersects the boundary.
        if geom.intersects(boundary):
            kept.append(feature)

    output = {
        "type": "FeatureCollection",
        "name": "KIET campus filtered provisional map",
        "license": data.get("copyright", "© OpenStreetMap contributors"),
        "boundary_method": "Buffered convex hull of campus building footprints; provisional and requires human review",
        "features": kept,
    }
    OUT.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")

    RESULTS.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(12, 10))
    bx, by = boundary.exterior.xy
    ax.plot(bx, by, color="#D97706", linewidth=2, linestyle="--", label="Provisional campus boundary")
    for f in kept:
        geom = shape(f["geometry"])
        props = f.get("properties", {})
        if geom.geom_type in {"LineString", "MultiLineString"}:
            for line in line_parts(geom):
                x, y = line.xy
                ax.plot(x, y, color="#267A59", linewidth=1.5 if props.get("highway") == "footway" else 1.0, alpha=.9)
        else:
            for poly in polygon_parts(geom):
                x, y = poly.exterior.xy
                ax.fill(x, y, color="#D8DDE0", alpha=.65)
                ax.plot(x, y, color="#68737D", linewidth=.6)
                name = props.get("name")
                if name:
                    c = poly.representative_point()
                    ax.text(c.x, c.y, name, fontsize=6, ha="center", va="center")
    ax.set_title("EcoSweep — provisional KIET campus-only map\nGreen = clipped mapped paths | Grey = buildings | Dashed = approximate boundary")
    ax.set_xlabel("Longitude")
    ax.set_ylabel("Latitude")
    ax.set_aspect("equal", adjustable="datalim")
    ax.grid(alpha=.2)
    ax.legend(loc="best", fontsize=8)
    fig.tight_layout()
    fig.savefig(PREVIEW, dpi=180)
    plt.close(fig)

    counts = Counter((f.get("properties") or {}).get("highway", "building") for f in kept)
    summary = {
        "source_features": len(features),
        "campus_buildings_retained": len(buildings),
        "excluded_building_features": excluded_buildings,
        "source_path_features": len(path_features),
        "path_segments_after_clipping": sum(1 for f in kept if (f.get("properties") or {}).get("highway")),
        "path_features_clipped": clipped_paths,
        "path_features_removed": dropped_paths,
        "output_features": len(kept),
        "feature_counts": dict(counts),
        "boundary_bounds_lon_lat": list(boundary.bounds),
        "warning": "Provisional geometry derived from building-footprint convex hull. Visually verify boundary and paths before using for robot navigation. OSM data may omit paths.",
    }
    SUMMARY.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    print(f"\nSaved filtered GeoJSON: {OUT}")
    print(f"Saved preview: {PREVIEW}")
    print(f"Saved summary: {SUMMARY}")

if __name__ == "__main__":
    main()
