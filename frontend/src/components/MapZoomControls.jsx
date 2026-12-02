import React from 'react';
import { Maximize2, Minus, Plus } from 'lucide-react';

export default function MapZoomControls({
  zoomLevel,
  canZoomIn,
  canZoomOut,
  onZoomIn,
  onZoomOut,
  onReset,
}) {
  const pct = Math.round((zoomLevel || 1) * 100);
  const isDefault = pct === 100 && !canZoomOut;

  return (
    <div className="map-zoom-controls" role="group" aria-label="Map zoom and pan controls">
      <button
        type="button"
        className="zoom-btn"
        onClick={onZoomOut}
        disabled={!canZoomOut}
        aria-label="Zoom out"
        title="Zoom out"
      >
        <Minus size={13} />
      </button>
      <span className="zoom-readout" aria-live="polite">
        {pct}%
      </span>
      <button
        type="button"
        className="zoom-btn"
        onClick={onZoomIn}
        disabled={!canZoomIn}
        aria-label="Zoom in"
        title="Zoom in"
      >
        <Plus size={13} />
      </button>
      <button
        type="button"
        className="zoom-btn zoom-reset"
        onClick={onReset}
        disabled={isDefault}
        aria-label="Reset map view"
        title="Reset map view"
      >
        <Maximize2 size={12} />
        <span>Reset</span>
      </button>
    </div>
  );
}
