"""Build source and active metre-based EcoSweep campus navigation graphs.

- Source graph (`backend/data/navigation_graph_source.json`): retains all
  OSM-derived walkable pathways and all connected components as reference.
- Active simulation graph (`backend/data/navigation_graph.json`): filtered to
  the largest connected component (1 component, 0 isolated nodes) for robot
  navigation and the Environment Studio map.
"""
from __future__ import annotations
import json
import math
import statistics
from collections import Counter
from pathlib import Path

import matplotlib.pyplot as plt
import networkx as nx
from pyproj import Transformer
from shapely.geometry import shape, LineString, Point
from shapely.ops import unary_union, snap, transform, linemerge

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / 'backend/data/kiet_campus.geojson'
RAW_EXPORT = ROOT / 'backend/data/export.geojson'
OUT_SOURCE = ROOT / 'backend/data/navigation_graph_source.json'
OUT_ACTIVE = ROOT / 'backend/data/navigation_graph.json'
PREVIEW = ROOT / 'results/navigation_graph_preview.png'
SUMMARY = ROOT / 'results/navigation_graph_summary.json'

STRAIGHT_SPACING_M = 20.0
CURVE_SPACING_M = 8.0
CURVE_ANGLE_THRESHOLD_DEG = 12.0
STRAIGHT_MIN_SEG_M = 16.0
MIN_RUN_MERGE_M = 5.0
SNAP_TOLERANCE_M = 1.0
MIN_EDGE_M = 0.25

# KIET is near 77.5E, 28.75N: UTM zone 44N is suitable for metre distances.
TO_METERS = Transformer.from_crs('EPSG:4326', 'EPSG:32644', always_xy=True).transform
TO_WGS84 = Transformer.from_crs('EPSG:32644', 'EPSG:4326', always_xy=True).transform


def parts(g):
    if g.is_empty:
        return []
    if g.geom_type == 'LineString':
        return [g]
    if hasattr(g, 'geoms'):
        out = []
        for x in g.geoms:
            out.extend(parts(x))
        return out
    return []


def node_id(x: float, y: float) -> str:
    return f'n_{x:.2f}_{y:.2f}'


def optimal_segment_count(length: float, target: float) -> int:
    """Choose segment count minimizing |length / count - target|."""
    if length <= target:
        return 1
    c_floor = max(1, int(length // target))
    c_ceil = c_floor + 1
    return min((c_floor, c_ceil), key=lambda c: abs(length / c - target))


def sample_chain_adaptive(line: LineString) -> list[tuple[str, list[Point]]]:
    """Partition a continuous chain between junctions into straight/curved runs and sample evenly."""
    coords = []
    for c in line.coords:
        if not coords or math.hypot(c[0] - coords[-1][0], c[1] - coords[-1][1]) > 1e-6:
            coords.append((c[0], c[1]))
    if len(coords) < 2:
        return []

    bearings = [
        math.atan2(y2 - y1, x2 - x1)
        for (x1, y1), (x2, y2) in zip(coords, coords[1:])
    ]
    is_bend = [False] * len(coords)
    for i in range(1, len(coords) - 1):
        delta_deg = math.degrees(
            abs((bearings[i] - bearings[i - 1] + math.pi) % (2 * math.pi) - math.pi)
        )
        if delta_deg >= CURVE_ANGLE_THRESHOLD_DEG:
            is_bend[i] = True

    seg_types = []
    for i in range(len(coords) - 1):
        seglen = math.hypot(coords[i + 1][0] - coords[i][0], coords[i + 1][1] - coords[i][1])
        if seglen < STRAIGHT_MIN_SEG_M and (is_bend[i] or is_bend[i + 1]):
            seg_types.append('curve')
        else:
            seg_types.append('straight')

    raw_runs: list[tuple[str, list[tuple[float, float]]]] = []
    cur_type = seg_types[0]
    cur_pts = [coords[0], coords[1]]
    for i in range(1, len(seg_types)):
        if seg_types[i] == cur_type:
            cur_pts.append(coords[i + 1])
        else:
            raw_runs.append((cur_type, cur_pts))
            cur_type = seg_types[i]
            cur_pts = [coords[i], coords[i + 1]]
    raw_runs.append((cur_type, cur_pts))

    # Merge tiny (< 5 m) runs into an adjacent run to avoid micro-edge artefacts.
    merged_runs: list[tuple[str, list[tuple[float, float]]]] = []
    for rtype, rpts in raw_runs:
        rlen = LineString(rpts).length
        if merged_runs and rlen < MIN_RUN_MERGE_M:
            prev_type, prev_pts = merged_runs[-1]
            merged_runs[-1] = (prev_type, prev_pts + rpts[1:])
        else:
            merged_runs.append((rtype, rpts))
    if len(merged_runs) > 1 and LineString(merged_runs[0][1]).length < MIN_RUN_MERGE_M:
        first_type, first_pts = merged_runs.pop(0)
        second_type, second_pts = merged_runs[0]
        merged_runs[0] = (second_type, first_pts + second_pts[1:])

    sampled_runs: list[tuple[str, list[Point]]] = []
    for rtype, rpts in merged_runs:
        rline = LineString(rpts)
        length = rline.length
        if length < MIN_EDGE_M:
            continue
        target = CURVE_SPACING_M if rtype == 'curve' else STRAIGHT_SPACING_M
        count = optimal_segment_count(length, target)
        pts = [Point(rline.coords[0])]
        for k in range(1, count):
            pts.append(rline.interpolate(length * k / count))
        pts.append(Point(rline.coords[-1]))
        sampled_runs.append((rtype, pts))
    return sampled_runs


def serialize_graph(
    g: nx.Graph,
    buildings: list[dict],
    surrounding_buildings: list[dict],
    landmarks: list[dict],
    graph_role: str,
    source_meta: dict | None = None,
) -> dict:
    components = sorted(nx.connected_components(g), key=len, reverse=True)
    comp_id = {n: i for i, c in enumerate(components) for n in c}
    nodes = [
        {'id': n, **attrs, 'degree': int(g.degree(n)), 'component': comp_id[n]}
        for n, attrs in g.nodes(data=True)
    ]
    edges = [{'from': u, 'to': v, **attrs} for u, v, attrs in g.edges(data=True)]
    payload = {
        'type': 'EcoSweepNavigationGraph',
        'graph_role': graph_role,
        'source': 'backend/data/kiet_campus.geojson',
        'crs_metric': 'EPSG:32644',
        'coordinate_order': 'longitude,latitude',
        'waypoint_spacing_m': {
            'straight_m': STRAIGHT_SPACING_M,
            'curves_m': CURVE_SPACING_M,
            'curve_angle_threshold_deg': CURVE_ANGLE_THRESHOLD_DEG,
        },
        'snap_tolerance_m': SNAP_TOLERANCE_M,
        'node_legend': {'waypoint': 'blue', 'collection': 'orange', 'charging': 'green'},
        'edge_legend': {
            'normal': 'grey/green',
            'blocked': 'red pathway segment',
            'slippery': 'yellow pathway segment',
        },
        'obstacle_policy': (
            'Buildings/restricted polygons are non-traversable. Temporary blocked edges and '
            'slippery conditions are simulation properties; none are inferred as real obstacles '
            'from this OSM export.'
        ),
        'warning': (
            'Provisional geometry-derived graph. Building entrances, path accessibility and '
            'component connectivity require manual/on-campus validation.'
        ),
        'nodes': nodes,
        'edges': edges,
        'landmarks': landmarks,
        'buildings': buildings,
        'surrounding_buildings': surrounding_buildings,
        'components': [[n for n in c] for c in components],
    }
    if source_meta is not None:
        payload['source_graph_meta'] = source_meta
    return payload


def spacing_stats(lengths: list[float]) -> dict | None:
    if not lengths:
        return None
    s = sorted(lengths)
    buckets = Counter()
    for val in s:
        if val < 5:
            buckets['<5m'] += 1
        elif val < 12:
            buckets['5-12m'] += 1
        elif val <= 23:
            buckets['12-23m'] += 1
        else:
            buckets['>23m'] += 1
    return {
        'count': len(s),
        'min': round(s[0], 2),
        'median': round(statistics.median(s), 2),
        'mean': round(statistics.mean(s), 2),
        'max': round(s[-1], 2),
        'distribution': dict(buckets),
    }


def main():
    if not SOURCE.exists():
        raise FileNotFoundError(f'Missing source GeoJSON: {SOURCE}')
    data = json.loads(SOURCE.read_text(encoding='utf-8'))
    paths = []
    buildings = []
    for f in data.get('features', []):
        if not f.get('geometry'):
            continue
        props = f.get('properties') or {}
        geom = shape(f['geometry'])
        metric = transform(TO_METERS, geom)
        if props.get('highway') and metric.geom_type in ('LineString', 'MultiLineString'):
            paths.extend(parts(metric))
        elif props.get('building') or props.get('building:part'):
            raw_name = props.get('name') or props.get('ref') or None
            buildings.append((metric, str(raw_name) if raw_name else None))
    if not paths:
        raise RuntimeError('No highway LineString geometries found.')

    # 1. Node intersections first, then merge degree-2 chains between genuine junctions.
    reference = unary_union(paths)
    snapped = [snap(line, reference, SNAP_TOLERANCE_M) for line in paths]
    noded = unary_union(snapped)
    merged = linemerge(noded)

    # 2. Sample continuous chains evenly (~20 m straight, ~8 m curved).
    source_graph = nx.Graph()
    spacing_counts = Counter()
    for chain in parts(merged):
        if chain.length < MIN_EDGE_M:
            continue
        for rtype, pts in sample_chain_adaptive(chain):
            target = CURVE_SPACING_M if rtype == 'curve' else STRAIGHT_SPACING_M
            spacing_counts[str(int(target))] += 1
            for a, b in zip(pts, pts[1:]):
                d = a.distance(b)
                if d < MIN_EDGE_M:
                    continue
                aid = node_id(a.x, a.y)
                bid = node_id(b.x, b.y)
                if aid == bid:
                    continue
                for nid, p in ((aid, a), (bid, b)):
                    lon, lat = TO_WGS84(p.x, p.y)
                    source_graph.add_node(
                        nid,
                        x_m=round(p.x, 3),
                        y_m=round(p.y, 3),
                        lon=round(lon, 7),
                        lat=round(lat, 7),
                        kind='waypoint',
                    )
                source_graph.add_edge(
                    aid,
                    bid,
                    length_m=round(d, 3),
                    cost=round(d, 3),
                    surface='normal',
                    blocked=False,
                    obstacle_type=None,
                    segment_type=rtype,
                )

    # 3. Building footprints (non-traversable) with interior representative points & areas.
    def to_building_record(geom, raw_name: str | None) -> dict | None:
        polys = (
            [geom]
            if geom.geom_type == 'Polygon'
            else list(geom.geoms)
            if geom.geom_type == 'MultiPolygon'
            else []
        )
        poly_coords = []
        for poly in polys:
            rings = [[[round(x, 2), round(y, 2)] for x, y in poly.exterior.coords]]
            for interior in poly.interiors:
                rings.append([[round(x, 2), round(y, 2)] for x, y in interior.coords])
            poly_coords.append(rings)
        if not poly_coords:
            return None
        p = geom.representative_point()
        return {
            'name': raw_name,
            'label': raw_name or 'Building',
            'x_m': round(p.x, 2),
            'y_m': round(p.y, 2),
            'area_m2': round(geom.area, 1),
            'polygons': poly_coords,
        }

    landmarks = []
    building_footprints = []
    for geom, raw_name in buildings:
        p = geom.representative_point()
        lon, lat = TO_WGS84(p.x, p.y)
        display_name = raw_name or 'Building'
        landmarks.append({
            'name': display_name,
            'lon': round(lon, 7),
            'lat': round(lat, 7),
            'x_m': round(p.x, 2),
            'y_m': round(p.y, 2),
        })
        rec = to_building_record(geom, raw_name)
        if rec:
            building_footprints.append(rec)

    # Visual-only surrounding buildings from raw OSM export (never added to navigation graph).
    surrounding_buildings = []
    if RAW_EXPORT.exists():
        raw_data = json.loads(RAW_EXPORT.read_text(encoding='utf-8'))
        campus_keys = {
            f.get('id') or (f.get('properties') or {}).get('@id') or json.dumps(f.get('geometry'))
            for f in data.get('features', [])
            if (f.get('properties') or {}).get('building') or (f.get('properties') or {}).get('building:part')
        }
        for f in raw_data.get('features', []):
            if not f.get('geometry'):
                continue
            props = f.get('properties') or {}
            if not (props.get('building') or props.get('building:part')):
                continue
            fkey = f.get('id') or props.get('@id') or json.dumps(f.get('geometry'))
            if fkey in campus_keys:
                continue
            metric_geom = transform(TO_METERS, shape(f['geometry']))
            raw_name = props.get('name') or props.get('ref') or None
            rec = to_building_record(metric_geom, str(raw_name) if raw_name else None)
            if rec:
                surrounding_buildings.append(rec)

    # 4. Save source graph (all components) and active graph (largest component only).
    source_comps = sorted(nx.connected_components(source_graph), key=len, reverse=True)
    source_meta = {
        'source_file': 'backend/data/navigation_graph_source.json',
        'nodes': source_graph.number_of_nodes(),
        'edges': source_graph.number_of_edges(),
        'connected_components': len(source_comps),
        'component_sizes_nodes': [len(c) for c in source_comps],
        'total_edge_length_m': round(
            sum(d['length_m'] for _, _, d in source_graph.edges(data=True)), 2
        ),
    }

    active_graph = source_graph.subgraph(source_comps[0]).copy()

    OUT_SOURCE.parent.mkdir(parents=True, exist_ok=True)
    OUT_SOURCE.write_text(
        json.dumps(
            serialize_graph(source_graph, building_footprints, surrounding_buildings, landmarks, 'source'),
            indent=2,
        ),
        encoding='utf-8',
    )

    OUT_ACTIVE.parent.mkdir(parents=True, exist_ok=True)
    OUT_ACTIVE.write_text(
        json.dumps(
            serialize_graph(
                active_graph,
                building_footprints,
                surrounding_buildings,
                landmarks,
                'active',
                source_meta=source_meta,
            ),
            indent=2,
        ),
        encoding='utf-8',
    )

    # 5. Preview image of active graph + buildings
    fig, ax = plt.subplots(figsize=(15, 12))
    for geom, raw_name in buildings:
        polys = (
            [geom]
            if geom.geom_type == 'Polygon'
            else list(geom.geoms)
            if geom.geom_type == 'MultiPolygon'
            else []
        )
        for poly in polys:
            x, y = poly.exterior.xy
            ax.fill(x, y, facecolor='#E5E7E5', edgecolor='#78827C', linewidth=0.65, zorder=1)
        if raw_name:
            p = geom.representative_point()
            ax.annotate(
                raw_name,
                (p.x, p.y),
                xytext=(3, 3),
                textcoords='offset points',
                fontsize=6.5,
                color='#29352F',
                ha='center',
                va='bottom',
                zorder=5,
                bbox=dict(boxstyle='round,pad=0.15', fc='white', ec='none', alpha=0.72),
            )
    for u, v, _ in active_graph.edges(data=True):
        a = active_graph.nodes[u]
        b = active_graph.nodes[v]
        ax.plot([a['x_m'], b['x_m']], [a['y_m'], b['y_m']], color='#7C9AA5', linewidth=1.15, zorder=2)
    if active_graph.number_of_nodes():
        ax.scatter(
            [d['x_m'] for _, d in active_graph.nodes(data=True)],
            [d['y_m'] for _, d in active_graph.nodes(data=True)],
            s=7,
            c='#2878C8',
            zorder=3,
            label='Active navigation node',
        )
    ax.set_title('EcoSweep — Active KIET pedestrian navigation graph (largest component)')
    ax.set_xlabel('Easting (m)')
    ax.set_ylabel('Northing (m)')
    ax.set_aspect('equal', adjustable='datalim')
    ax.grid(alpha=0.15)
    ax.legend(loc='best', fontsize=8)
    fig.tight_layout()
    PREVIEW.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(PREVIEW, dpi=200)
    plt.close(fig)

    # 6. Detailed spacing & topology summary
    active_degrees = Counter(dict(active_graph.degree()).values())
    all_lens = [d['length_m'] for _, _, d in active_graph.edges(data=True)]
    straight_lens = [
        d['length_m'] for _, _, d in active_graph.edges(data=True) if d.get('segment_type') == 'straight'
    ]
    curve_lens = [
        d['length_m'] for _, _, d in active_graph.edges(data=True) if d.get('segment_type') == 'curve'
    ]
    preserved_junctions = sum(1 for _, deg in active_graph.degree() if deg >= 3)
    preserved_endpoints = sum(1 for _, deg in active_graph.degree() if deg == 1)

    summary = {
        'source_path_geometries': len(paths),
        'buildings_count': len(building_footprints),
        'surrounding_buildings_count': len(surrounding_buildings),
        'source_graph': source_meta,
        'active_graph': {
            'graph_nodes': active_graph.number_of_nodes(),
            'graph_edges': active_graph.number_of_edges(),
            'connected_components': 1,
            'isolated_nodes': sum(1 for _, d in active_graph.degree() if d == 0),
            'preserved_junctions': preserved_junctions,
            'preserved_endpoints': preserved_endpoints,
            'degree_distribution': dict(sorted(active_degrees.items())),
            'total_edge_length_m': round(sum(all_lens), 2),
        },
        'target_spacing_m': {'straight_m': STRAIGHT_SPACING_M, 'curves_m': CURVE_SPACING_M},
        'source_runs_by_spacing': dict(spacing_counts),
        'edge_length_stats_m': {
            'overall': spacing_stats(all_lens),
            'straight': spacing_stats(straight_lens),
            'curve': spacing_stats(curve_lens),
        },
        'note': (
            'Active graph contains only the largest connected component (1 component, 0 isolated nodes). '
            'Continuous chains between junctions are sampled evenly (~20 m straight, ~8 m curved).'
        ),
    }
    SUMMARY.parent.mkdir(parents=True, exist_ok=True)
    SUMMARY.write_text(json.dumps(summary, indent=2), encoding='utf-8')
    print(json.dumps(summary, indent=2))
    print(f'\nSaved source: {OUT_SOURCE}\nSaved active: {OUT_ACTIVE}\nPreview: {PREVIEW}\nSummary: {SUMMARY}')


if __name__ == '__main__':
    main()
