export const MAP_W = 1000;
export const MAP_H = 740;
export const MAP_PAD_PX = 28;

export function edgeKey(a, b) {
  return [a, b].sort().join('|');
}

export function wrapBuildingName(name) {
  const words = String(name).trim().split(/\s+/);
  if (words.length <= 1 || name.length <= 14) return [name];
  const mid = Math.ceil(words.length / 2);
  let bestIdx = mid;
  let bestDiff = Infinity;
  for (let i = 1; i < words.length; i++) {
    const l1 = words.slice(0, i).join(' ').length;
    const l2 = words.slice(i).join(' ').length;
    const diff = Math.abs(l1 - l2);
    if (diff < bestDiff) {
      bestDiff = diff;
      bestIdx = i;
    }
  }
  return [words.slice(0, bestIdx).join(' '), words.slice(bestIdx).join(' ')];
}

export function boxesOverlap(a, b, pad = 3) {
  return !(
    a.x2 + pad < b.x1 ||
    a.x1 - pad > b.x2 ||
    a.y2 + pad < b.y1 ||
    a.y1 - pad > b.y2
  );
}

export function ringsToSvgPath(rings, toSvg) {
  return rings
    .map((ring) => {
      if (!ring.length) return '';
      return (
        ring
          .map(([x_m, y_m], idx) => {
            const p = toSvg({ x_m, y_m });
            return `${idx === 0 ? 'M' : 'L'}${p.x.toFixed(1)},${p.y.toFixed(1)}`;
          })
          .join(' ') + ' Z'
      );
    })
    .join(' ');
}

export function createMapProjection(graph, { includeSurrounding = true } = {}) {
  if (!graph?.nodes?.length) return null;
  let minX = Infinity;
  let maxX = -Infinity;
  let minY = Infinity;
  let maxY = -Infinity;

  for (const n of graph.nodes) {
    if (n.x_m < minX) minX = n.x_m;
    if (n.x_m > maxX) maxX = n.x_m;
    if (n.y_m < minY) minY = n.y_m;
    if (n.y_m > maxY) maxY = n.y_m;
  }
  for (const b of graph.buildings || []) {
    for (const poly of b.polygons || []) {
      for (const ring of poly) {
        for (const [x_m, y_m] of ring) {
          if (x_m < minX) minX = x_m;
          if (x_m > maxX) maxX = x_m;
          if (y_m < minY) minY = y_m;
          if (y_m > maxY) maxY = y_m;
        }
      }
    }
  }
  if (includeSurrounding) {
    const cMinX = minX - 120;
    const cMaxX = maxX + 120;
    const cMinY = minY - 120;
    const cMaxY = maxY + 120;
    for (const b of graph.surrounding_buildings || []) {
      if (b.x_m < cMinX || b.x_m > cMaxX || b.y_m < cMinY || b.y_m > cMaxY) continue;
      for (const poly of b.polygons || []) {
        for (const ring of poly) {
          for (const [x_m, y_m] of ring) {
            if (x_m < minX) minX = x_m;
            if (x_m > maxX) maxX = x_m;
            if (y_m < minY) minY = y_m;
            if (y_m > maxY) maxY = y_m;
          }
        }
      }
    }
  }

  const spanX = Math.max(1, maxX - minX);
  const spanY = Math.max(1, maxY - minY);
  const scale = Math.min(
    (MAP_W - MAP_PAD_PX * 2) / spanX,
    (MAP_H - MAP_PAD_PX * 2) / spanY
  );
  const ox = (MAP_W - spanX * scale) / 2;
  const oy = (MAP_H - spanY * scale) / 2;

  return (pt) => ({
    x: ox + (pt.x_m - minX) * scale,
    y: MAP_H - (oy + (pt.y_m - minY) * scale),
  });
}

export function placeBuildingLabels({
  graph,
  projection,
  bins = [],
  nodeMap,
  chargerNode = null,
  robotNode = null,
  robotSharesCharger = false,
  robotBoxHalfSize = 15,
}) {
  if (!graph?.buildings?.length || !projection || !nodeMap) return [];
  const occupied = [];

  for (const b of bins) {
    const n = nodeMap.get(b.node_id);
    if (!n) continue;
    const p = projection(n);
    occupied.push({ x1: p.x - 32, y1: p.y - 28, x2: p.x + 32, y2: p.y + 14 });
  }
  if (chargerNode) {
    const p = projection(chargerNode);
    occupied.push({ x1: p.x - 28, y1: p.y - 28, x2: p.x + 28, y2: p.y + 14 });
  }
  if (robotNode) {
    const p = projection(robotNode);
    const dx = robotSharesCharger ? 18 : 0;
    const dy = robotSharesCharger ? 14 : 0;
    occupied.push({
      x1: p.x + dx - robotBoxHalfSize,
      y1: p.y + dy - robotBoxHalfSize,
      x2: p.x + dx + robotBoxHalfSize,
      y2: p.y + dy + robotBoxHalfSize,
    });
  }

  const named = graph.buildings
    .filter((b) => Boolean(b.name))
    .slice()
    .sort((a, b) => (b.area_m2 || 0) - (a.area_m2 || 0));

  const placed = [];
  const offsets = [
    [0, 0],
    [0, -11],
    [0, 11],
    [-14, 0],
    [14, 0],
    [0, -21],
    [0, 21],
  ];

  for (const b of named) {
    const p = projection({ x_m: b.x_m, y_m: b.y_m });
    const lines = wrapBuildingName(b.name);
    const maxChars = Math.max(...lines.map((l) => l.length));
    const w = maxChars * 5.2 + 6;
    const h = lines.length * 10 + 3;

    let chosen = null;
    for (const [ox, oy] of offsets) {
      const cx = p.x + ox;
      const cy = p.y + oy;
      const box = {
        x1: cx - w / 2,
        y1: cy - h / 2,
        x2: cx + w / 2,
        y2: cy + h / 2,
      };
      if (!occupied.some((occ) => boxesOverlap(box, occ))) {
        chosen = { x: cx, y: cy, lines, box };
        break;
      }
    }

    if (chosen) {
      occupied.push(chosen.box);
      placed.push({ name: b.name, x: chosen.x, y: chosen.y, lines: chosen.lines });
    }
  }
  return placed;
}

export function placeMarkerLabels({
  bins = [],
  nodeMap,
  projection,
  chargerNode = null,
  robotNode = null,
  robotSharesCharger = false,
  robotBoxHalfSize = 15,
}) {
  const result = {
    bins: {},
    charger: { dx: 0, dy: -17, anchor: 'middle' },
  };
  if (!projection || !nodeMap) return result;

  const iconBoxes = [];
  for (const b of bins) {
    const n = nodeMap.get(b.node_id);
    if (!n) continue;
    const p = projection(n);
    iconBoxes.push({ x1: p.x - 12, y1: p.y - 12, x2: p.x + 12, y2: p.y + 12 });
  }
  if (chargerNode) {
    const p = projection(chargerNode);
    iconBoxes.push({ x1: p.x - 12, y1: p.y - 12, x2: p.x + 12, y2: p.y + 12 });
  }
  if (robotNode) {
    const p = projection(robotNode);
    const rx = p.x + (robotSharesCharger ? 18 : 0);
    const ry = p.y + (robotSharesCharger ? 14 : 0);
    iconBoxes.push({
      x1: rx - robotBoxHalfSize,
      y1: ry - robotBoxHalfSize,
      x2: rx + robotBoxHalfSize,
      y2: ry + robotBoxHalfSize,
    });
  }

  const placedLabelBoxes = [];
  if (chargerNode) {
    const p = projection(chargerNode);
    const w = 'CHARGER'.length * 6.2 + 6;
    placedLabelBoxes.push({
      x1: p.x - w / 2,
      y1: p.y - 22,
      x2: p.x + w / 2,
      y2: p.y - 11,
    });
  }

  const candidates = [
    { dx: 0, dy: -16, anchor: 'middle' },
    { dx: 16, dy: 4, anchor: 'start' },
    { dx: 0, dy: 23, anchor: 'middle' },
    { dx: -16, dy: 4, anchor: 'end' },
    { dx: 12, dy: -16, anchor: 'start' },
    { dx: 12, dy: 22, anchor: 'start' },
  ];

  function boxForLabel(p, text, cand) {
    const w = Math.max(24, String(text).length * 6.0 + 6);
    const h = 12;
    const cy = p.y + cand.dy;
    const x1 =
      cand.anchor === 'start'
        ? p.x + cand.dx
        : cand.anchor === 'end'
        ? p.x + cand.dx - w
        : p.x + cand.dx - w / 2;
    return { x1, y1: cy - h + 2, x2: x1 + w, y2: cy + 2 };
  }

  for (const b of bins) {
    const n = nodeMap.get(b.node_id);
    if (!n) continue;
    const p = projection(n);
    const text = b.label || b.id;
    let chosen = candidates[0];
    let chosenBox = boxForLabel(p, text, chosen);

    for (const cand of candidates) {
      const box = boxForLabel(p, text, cand);
      const inBounds =
        box.x1 >= 6 && box.x2 <= MAP_W - 6 && box.y1 >= 6 && box.y2 <= MAP_H - 6;
      const collidesIcon = iconBoxes.some((ib) => boxesOverlap(box, ib, 1));
      const collidesLabel = placedLabelBoxes.some((lb) => boxesOverlap(box, lb, 1));
      if (inBounds && !collidesIcon && !collidesLabel) {
        chosen = cand;
        chosenBox = box;
        break;
      }
    }

    placedLabelBoxes.push(chosenBox);
    result.bins[b.id] = chosen;
  }

  return result;
}
