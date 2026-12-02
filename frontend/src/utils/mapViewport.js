import { MAP_H, MAP_W } from './mapProjection.js';

export const MIN_ZOOM = 1.0;
export const MAX_ZOOM = 5.0;
export const ZOOM_STEP = 1.25;
export const DRAG_THRESHOLD_PX = 5;

export function createDefaultViewport(baseW = MAP_W, baseH = MAP_H) {
  return { x: 0, y: 0, w: baseW, h: baseH };
}

export function getZoomLevel(vp, baseW = MAP_W) {
  if (!vp || !Number.isFinite(vp.w) || vp.w <= 0) return 1.0;
  return baseW / vp.w;
}

export function clampViewport(vp, baseW = MAP_W, baseH = MAP_H) {
  const minW = baseW / MAX_ZOOM;
  const maxW = baseW / MIN_ZOOM;
  const rawW = Number.isFinite(vp?.w) ? vp.w : baseW;
  const w = Math.min(maxW, Math.max(minW, rawW));
  const h = w * (baseH / baseW);

  const padX = (baseW - w) * 0.25;
  const padY = (baseH - h) * 0.25;
  const minX = -padX;
  const maxX = baseW - w + padX;
  const minY = -padY;
  const maxY = baseH - h + padY;

  const x = Math.min(maxX, Math.max(minX, Number.isFinite(vp?.x) ? vp.x : 0)) || 0;
  const y = Math.min(maxY, Math.max(minY, Number.isFinite(vp?.y) ? vp.y : 0)) || 0;

  return { x, y, w, h };
}

export function zoomViewport(
  vp,
  factor,
  focusX = null,
  focusY = null,
  baseW = MAP_W,
  baseH = MAP_H
) {
  const cur = clampViewport(vp || createDefaultViewport(baseW, baseH), baseW, baseH);
  const currentZoom = getZoomLevel(cur, baseW);
  const safeFactor = Number.isFinite(factor) && factor > 0 ? factor : 1;
  const nextZoom = Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, currentZoom * safeFactor));
  const nextW = baseW / nextZoom;
  const nextH = baseH / nextZoom;

  const fx = Number.isFinite(focusX) ? focusX : cur.x + cur.w / 2;
  const fy = Number.isFinite(focusY) ? focusY : cur.y + cur.h / 2;
  const rx = (fx - cur.x) / cur.w;
  const ry = (fy - cur.y) / cur.h;

  return clampViewport(
    {
      x: fx - rx * nextW,
      y: fy - ry * nextH,
      w: nextW,
      h: nextH,
    },
    baseW,
    baseH
  );
}

export function panViewport(vp, deltaSvgX, deltaSvgY, baseW = MAP_W, baseH = MAP_H) {
  const cur = clampViewport(vp || createDefaultViewport(baseW, baseH), baseW, baseH);
  return clampViewport(
    {
      ...cur,
      x: cur.x + (Number.isFinite(deltaSvgX) ? deltaSvgX : 0),
      y: cur.y + (Number.isFinite(deltaSvgY) ? deltaSvgY : 0),
    },
    baseW,
    baseH
  );
}

export function isDragGesture(startX, startY, endX, endY, threshold = DRAG_THRESHOLD_PX) {
  return Math.hypot(endX - startX, endY - startY) > threshold;
}

export function clientPointToSvg(clientX, clientY, rect, vp) {
  if (!rect || rect.width <= 0 || rect.height <= 0) {
    return { x: vp.x + vp.w / 2, y: vp.y + vp.h / 2 };
  }
  return {
    x: vp.x + ((clientX - rect.left) / rect.width) * vp.w,
    y: vp.y + ((clientY - rect.top) / rect.height) * vp.h,
  };
}
