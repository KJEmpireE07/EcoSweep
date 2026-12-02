import test from 'node:test';
import assert from 'node:assert/strict';

import {
  MAX_ZOOM,
  MIN_ZOOM,
  clampViewport,
  clientPointToSvg,
  createDefaultViewport,
  getZoomLevel,
  isDragGesture,
  panViewport,
  zoomViewport,
} from '../src/utils/mapViewport.js';

test('createDefaultViewport and getZoomLevel return exact 100% viewBox', () => {
  const vp = createDefaultViewport();
  assert.deepEqual(vp, { x: 0, y: 0, w: 1000, h: 740 });
  assert.equal(getZoomLevel(vp), 1);
});

test('zoomViewport enforces MIN_ZOOM and MAX_ZOOM and preserves cursor focus point', () => {
  const vp = createDefaultViewport();
  const focusX = 300;
  const focusY = 200;
  const zoomed = zoomViewport(vp, 2, focusX, focusY);
  assert.equal(getZoomLevel(zoomed), 2);
  assert.equal(zoomed.w, 500);
  assert.equal(zoomed.h, 370);
  // Cursor focus relative position (300/1000 = 0.3, 200/740) stays fixed at focusX, focusY
  assert.ok(Math.abs(zoomed.x + 0.3 * zoomed.w - focusX) < 1e-6);
  assert.ok(Math.abs(zoomed.y + (200 / 740) * zoomed.h - focusY) < 1e-6);

  const clampedMax = zoomViewport(vp, 20);
  assert.equal(getZoomLevel(clampedMax), MAX_ZOOM);

  const clampedMin = zoomViewport(zoomed, 0.05);
  assert.equal(getZoomLevel(clampedMin), MIN_ZOOM);
  assert.deepEqual(clampedMin, vp);
});

test('panViewport clamps to bounds and locks 1x zoom at origin', () => {
  const vp1x = createDefaultViewport();
  assert.deepEqual(panViewport(vp1x, 200, -150), vp1x);

  const vp2x = zoomViewport(vp1x, 2, 500, 370);
  const pannedFarLeft = panViewport(vp2x, -5000, -5000);
  assert.equal(pannedFarLeft.x, -125);
  assert.equal(pannedFarLeft.y, -92.5);

  const pannedFarRight = panViewport(vp2x, 5000, 5000);
  assert.equal(pannedFarRight.x, 625);
  assert.equal(pannedFarRight.y, 462.5);
});

test('isDragGesture disambiguates click vs drag threshold', () => {
  assert.equal(isDragGesture(100, 100, 103, 104), false); // hypot = 5 -> click
  assert.equal(isDragGesture(100, 100, 104, 104), true); // hypot ~ 5.66 -> drag
});

test('clientPointToSvg maps client coordinates through rect and viewBox', () => {
  const vp = clampViewport({ x: 250, y: 185, w: 500, h: 370 });
  const rect = { left: 100, top: 50, width: 500, height: 370 };
  const pt = clientPointToSvg(350, 235, rect, vp);
  assert.deepEqual(pt, { x: 500, y: 370 });
});
