import { useCallback, useEffect, useRef, useState } from 'react';
import { MAP_H, MAP_W } from './mapProjection.js';
import {
  MAX_ZOOM,
  MIN_ZOOM,
  ZOOM_STEP,
  clientPointToSvg,
  createDefaultViewport,
  getZoomLevel,
  isDragGesture,
  panViewport,
  zoomViewport,
} from './mapViewport.js';

export function useMapViewport(baseW = MAP_W, baseH = MAP_H) {
  const svgRef = useRef(null);
  const [svgEl, setSvgEl] = useState(null);
  const setSvgRef = useCallback((node) => {
    svgRef.current = node;
    setSvgEl(node);
  }, []);

  const [viewport, setViewport] = useState(() => createDefaultViewport(baseW, baseH));
  const viewportRef = useRef(viewport);
  viewportRef.current = viewport;

  const [isPanning, setIsPanning] = useState(false);
  const dragRef = useRef(null);
  const suppressClickRef = useRef(false);

  const zoomIn = useCallback(() => {
    setViewport((prev) => zoomViewport(prev, ZOOM_STEP, null, null, baseW, baseH));
  }, [baseW, baseH]);

  const zoomOut = useCallback(() => {
    setViewport((prev) => zoomViewport(prev, 1 / ZOOM_STEP, null, null, baseW, baseH));
  }, [baseW, baseH]);

  const resetView = useCallback(() => {
    setViewport(createDefaultViewport(baseW, baseH));
  }, [baseW, baseH]);

  useEffect(() => {
    if (!svgEl) return undefined;

    function handleWheel(e) {
      e.preventDefault();
      const rect = svgEl.getBoundingClientRect();
      const factor = e.deltaY < 0 ? ZOOM_STEP : 1 / ZOOM_STEP;
      setViewport((prev) => {
        const focus = clientPointToSvg(e.clientX, e.clientY, rect, prev);
        return zoomViewport(prev, factor, focus.x, focus.y, baseW, baseH);
      });
    }

    svgEl.addEventListener('wheel', handleWheel, { passive: false });
    return () => svgEl.removeEventListener('wheel', handleWheel);
  }, [svgEl, baseW, baseH]);

  const onPointerDown = useCallback((e) => {
    if (e.pointerType === 'mouse' && e.button !== 0) return;
    suppressClickRef.current = false;
    dragRef.current = {
      pointerId: e.pointerId,
      startX: e.clientX,
      startY: e.clientY,
      lastX: e.clientX,
      lastY: e.clientY,
      didDrag: false,
    };
  }, []);

  const onPointerMove = useCallback(
    (e) => {
      const drag = dragRef.current;
      if (!drag || drag.pointerId !== e.pointerId) return;
      const svg = svgRef.current;
      if (!svg) return;

      if (!drag.didDrag) {
        if (!isDragGesture(drag.startX, drag.startY, e.clientX, e.clientY)) return;
        drag.didDrag = true;
        setIsPanning(true);
        try {
          svg.setPointerCapture?.(e.pointerId);
        } catch {
          // Ignore synthetic pointer capture errors
        }
      }

      const rect = svg.getBoundingClientRect();
      if (rect.width <= 0 || rect.height <= 0) return;
      const dx = e.clientX - drag.lastX;
      const dy = e.clientY - drag.lastY;
      drag.lastX = e.clientX;
      drag.lastY = e.clientY;

      setViewport((prev) => {
        const deltaSvgX = -dx * (prev.w / rect.width);
        const deltaSvgY = -dy * (prev.h / rect.height);
        return panViewport(prev, deltaSvgX, deltaSvgY, baseW, baseH);
      });
    },
    [baseW, baseH]
  );

  const finishDrag = useCallback((e) => {
    const drag = dragRef.current;
    if (!drag || drag.pointerId !== e.pointerId) return;
    const svg = svgRef.current;
    if (drag.didDrag) {
      suppressClickRef.current = true;
      setTimeout(() => {
        suppressClickRef.current = false;
      }, 0);
    }
    try {
      if (svg?.hasPointerCapture?.(e.pointerId)) {
        svg.releasePointerCapture(e.pointerId);
      }
    } catch {
      // Ignore synthetic pointer release errors
    }
    dragRef.current = null;
    setIsPanning(false);
  }, []);

  const onClickCapture = useCallback((e) => {
    if (suppressClickRef.current) {
      suppressClickRef.current = false;
      e.stopPropagation();
      e.preventDefault();
    }
  }, []);

  const zoomLevel = getZoomLevel(viewport, baseW);

  return {
    svgRef,
    viewBox: `${viewport.x.toFixed(2)} ${viewport.y.toFixed(2)} ${viewport.w.toFixed(2)} ${viewport.h.toFixed(2)}`,
    viewport,
    zoomLevel,
    canZoomIn: zoomLevel < MAX_ZOOM - 0.001,
    canZoomOut: zoomLevel > MIN_ZOOM + 0.001,
    isPanning,
    zoomIn,
    zoomOut,
    resetView,
    svgProps: {
      ref: setSvgRef,
      onPointerDown,
      onPointerMove,
      onPointerUp: finishDrag,
      onPointerCancel: finishDrag,
      onClickCapture,
    },
  };
}
