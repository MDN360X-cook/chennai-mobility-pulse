import React, { useEffect, useRef, useState } from 'react';
import L from 'leaflet';
import { Incident, Hotspot, IncidentCategory } from '../../types/mobility';
import { CHENNAI_GCC_BOUNDARY, CHENNAI_OUTSIDE_MASK_GEOJSON } from '../../data/chennaiBoundary';
import { ZoomIn, ZoomOut, RotateCcw, Layers, MapPin } from 'lucide-react';

interface ChennaiLeafletMapProps {
  incidents: Incident[];
  hotspots?: Hotspot[];
  selectedIncident: Incident | null;
  onSelectIncident: (incident: Incident) => void;
  activeLayers: {
    incidents: boolean;
    hotspots: boolean;
    trafficCongestion: boolean;
    roadClosures: boolean;
    waterlogging: boolean;
  };
  height?: string;
  className?: string;
}

const CATEGORY_COLORS: Record<IncidentCategory, string> = {
  'Traffic Congestion': '#21627F',
  'Waterlogging & Drainage': '#278B7A',
  'Potholes & Road Damage': '#D99535',
  'Road Closures & Diversions': '#64748B',
  'Accidents & Hazards': '#C94F52',
  'Public Transport Disruptions': '#059669',
};

const CATEGORY_ICONS: Record<IncidentCategory, string> = {
  'Traffic Congestion': '🚗',
  'Waterlogging & Drainage': '💧',
  'Potholes & Road Damage': '⚠️',
  'Road Closures & Diversions': '⛔',
  'Accidents & Hazards': '🚨',
  'Public Transport Disruptions': '🚌',
};

export const ChennaiLeafletMap: React.FC<ChennaiLeafletMapProps> = ({
  incidents,
  hotspots = [],
  selectedIncident,
  onSelectIncident,
  activeLayers,
  height = '100%',
  className = '',
}) => {
  const mapContainerRef = useRef<HTMLDivElement>(null);
  const mapInstanceRef = useRef<L.Map | null>(null);
  const markersLayerRef = useRef<L.LayerGroup | null>(null);
  const hotspotsLayerRef = useRef<L.LayerGroup | null>(null);
  const boundaryLayerRef = useRef<L.LayerGroup | null>(null);

  // Initialize Map
  useEffect(() => {
    if (!mapContainerRef.current) return;
    if (mapInstanceRef.current) return;

    try {
      // Centered on central Chennai
      const map = L.map(mapContainerRef.current, {
        center: [13.045, 80.235],
        zoom: 12,
        minZoom: 10,
        maxZoom: 18,
        zoomControl: false,
        attributionControl: true,
      });

      // Standard OpenStreetMap tiles (reliable, authentic Chennai cartography, zero watermark)
      const tileLayer = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
        maxZoom: 19,
        attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
      });
      tileLayer.addTo(map);

      // 1. Boundary & Inverted Mask Layer Group
      const boundaryLayer = L.layerGroup().addTo(map);

      // Mask outside Chennai: darkens everything outside Greater Chennai Corporation
      const maskGeoJSON = L.geoJSON(CHENNAI_OUTSIDE_MASK_GEOJSON, {
        style: {
          fillColor: '#183247',
          fillOpacity: 0.38,
          stroke: false,
        },
      });
      boundaryLayer.addLayer(maskGeoJSON);

      // Soft Glow outer perimeter line
      const outerGlow = L.polyline(CHENNAI_GCC_BOUNDARY, {
        color: '#278B7A',
        weight: 6,
        opacity: 0.3,
        lineCap: 'round',
        lineJoin: 'round',
      });
      boundaryLayer.addLayer(outerGlow);

      // Precise GCC Boundary line
      const boundaryLine = L.polyline(CHENNAI_GCC_BOUNDARY, {
        color: '#21627F',
        weight: 2.5,
        opacity: 0.95,
        dashArray: '5, 5',
        lineCap: 'round',
        lineJoin: 'round',
      });
      boundaryLayer.addLayer(boundaryLine);

      // 2. Hotspots & Incident Markers Layers
      const hotspotsLayer = L.layerGroup().addTo(map);
      const markersLayer = L.layerGroup().addTo(map);

      boundaryLayerRef.current = boundaryLayer;
      hotspotsLayerRef.current = hotspotsLayer;
      markersLayerRef.current = markersLayer;
      mapInstanceRef.current = map;
    } catch (err) {
      console.error('Error initializing Leaflet map:', err);
    }

    return () => {
      if (mapInstanceRef.current) {
        mapInstanceRef.current.remove();
        mapInstanceRef.current = null;
      }
    };
  }, []);

  // Update Markers & Hotspots
  useEffect(() => {
    const map = mapInstanceRef.current;
    const markersLayer = markersLayerRef.current;
    const hotspotsLayer = hotspotsLayerRef.current;

    if (!map || !markersLayer || !hotspotsLayer) return;

    markersLayer.clearLayers();
    hotspotsLayer.clearLayers();

    // 1. Hotspots
    if (activeLayers.hotspots && hotspots) {
      hotspots.forEach((spot) => {
        const radius = spot.riskLevel === 'CRITICAL' ? 1200 : spot.riskLevel === 'ELEVATED' ? 800 : 500;
        const color =
          spot.riskLevel === 'CRITICAL' ? '#C94F52' : spot.riskLevel === 'ELEVATED' ? '#D99535' : '#21627F';

        const circle = L.circle(spot.coordinates, {
          color: color,
          weight: 1.5,
          opacity: 0.7,
          fillColor: color,
          fillOpacity: 0.08,
          radius: radius,
        });

        circle.bindTooltip(
          `<div style="font-family: 'Inter', sans-serif; font-size: 12px; padding: 3px 6px;">
            <strong style="color: #183247;">${spot.name}</strong><br/>
            <span style="color: #61758A;">${spot.locality} · ${spot.trend}</span>
          </div>`,
          { sticky: true }
        );

        hotspotsLayer.addLayer(circle);
      });
    }

    // 2. Incident Markers
    if (activeLayers.incidents) {
      incidents.forEach((inc) => {
        if (inc.category === 'Traffic Congestion' && !activeLayers.trafficCongestion) return;
        if (inc.category === 'Road Closures & Diversions' && !activeLayers.roadClosures) return;
        if (inc.category === 'Waterlogging & Drainage' && !activeLayers.waterlogging) return;

        const isSelected = selectedIncident?.id === inc.id;
        const color = CATEGORY_COLORS[inc.category] || '#21627F';
        const glyph = CATEGORY_ICONS[inc.category] || '📍';
        const isCritical = inc.severity === 'CRITICAL';

        // Apple Maps & ArcGIS inspired crisp marker
        const pinHtml = `
          <div style="
            position: relative;
            display: flex;
            align-items: center;
            justify-content: center;
            width: ${isSelected ? '36px' : '28px'};
            height: ${isSelected ? '36px' : '28px'};
          ">
            <div style="
              width: 100%;
              height: 100%;
              background-color: ${isSelected ? '#183247' : '#FFFFFF'};
              border: 2px solid ${color};
              border-radius: 50%;
              box-shadow: 0 3px 8px rgba(24, 50, 71, 0.22);
              display: flex;
              align-items: center;
              justify-content: center;
              font-size: ${isSelected ? '14px' : '12px'};
              cursor: pointer;
              transition: all 0.15s ease;
            ">
              <span>${glyph}</span>
            </div>
            ${
              isCritical
                ? `<div style="
                    position: absolute;
                    inset: -4px;
                    border-radius: 50%;
                    border: 1.5px solid ${color};
                    opacity: 0.6;
                  "></div>`
                : ''
            }
          </div>
        `;

        const customIcon = L.divIcon({
          html: pinHtml,
          className: 'civic-marker-pin',
          iconSize: [isSelected ? 36 : 28, isSelected ? 36 : 28],
          iconAnchor: [isSelected ? 18 : 14, isSelected ? 18 : 14],
        });

        const marker = L.marker(inc.coordinates, { icon: customIcon });

        marker.on('click', () => {
          onSelectIncident(inc);
        });

        marker.bindTooltip(
          `<div style="font-family: 'Inter', sans-serif; font-size: 12px; padding: 4px; line-height: 1.35;">
            <div style="font-weight: 700; color: #183247;">${inc.title}</div>
            <div style="color: #61758A; font-size: 11px; margin-top: 2px;">
              ${inc.locality} · <span style="color: ${color}; font-weight: 600;">${inc.severity}</span>
            </div>
          </div>`,
          { offset: [0, -10] }
        );

        markersLayer.addLayer(marker);
      });
    }

    // Pan smoothly if selected incident changes
    if (selectedIncident) {
      map.panTo(selectedIncident.coordinates, { animate: true, duration: 0.5 });
    }
  }, [incidents, hotspots, selectedIncident, activeLayers, onSelectIncident]);

  const handleZoomIn = () => {
    if (mapInstanceRef.current) mapInstanceRef.current.zoomIn();
  };

  const handleZoomOut = () => {
    if (mapInstanceRef.current) mapInstanceRef.current.zoomOut();
  };

  const handleResetView = () => {
    if (mapInstanceRef.current) {
      mapInstanceRef.current.setView([13.045, 80.235], 12);
    }
  };

  return (
    <div
      className={`relative w-full overflow-hidden bg-[#E2E8F0] border border-[#DFE6EA] rounded-xl ${className}`}
      style={{ height }}
    >
      {/* Real Map Canvas */}
      <div ref={mapContainerRef} className="w-full h-full z-0" />

      {/* Floating Apple/ArcGIS Style Controls (Top Right) */}
      <div className="absolute top-4 right-4 z-[400] flex flex-col gap-1.5 shadow-sm">
        <button
          onClick={handleZoomIn}
          title="Zoom in"
          aria-label="Zoom in"
          className="p-2.5 rounded-lg bg-[#FFFFFF] border border-[#DFE6EA] text-[#183247] hover:bg-[#F5F7F8] transition-colors"
        >
          <ZoomIn className="w-4 h-4" />
        </button>
        <button
          onClick={handleZoomOut}
          title="Zoom out"
          aria-label="Zoom out"
          className="p-2.5 rounded-lg bg-[#FFFFFF] border border-[#DFE6EA] text-[#183247] hover:bg-[#F5F7F8] transition-colors"
        >
          <ZoomOut className="w-4 h-4" />
        </button>
        <button
          onClick={handleResetView}
          title="Reset to Central Chennai"
          aria-label="Reset view"
          className="p-2.5 rounded-lg bg-[#FFFFFF] border border-[#DFE6EA] text-[#61758A] hover:text-[#183247] hover:bg-[#F5F7F8] transition-colors"
        >
          <RotateCcw className="w-4 h-4" />
        </button>
      </div>

      {/* Legend & Mask Status Indicator (Bottom Left) */}
      <div className="absolute bottom-4 left-4 z-[400] px-4 py-2 bg-[#FFFFFF]/95 backdrop-blur-md border border-[#DFE6EA] rounded-lg text-xs select-none shadow-sm flex flex-wrap items-center gap-4 text-[#61758A]">
        <div className="flex items-center gap-1.5 text-[#183247] font-semibold">
          <span className="w-2.5 h-2.5 rounded-full bg-[#21627F] border border-[#278B7A]" />
          <span>GCC boundary (approximate)</span>
        </div>
        <div className="flex items-center gap-1.5">
          <span>🚗 Traffic</span>
        </div>
        <div className="flex items-center gap-1.5">
          <span>💧 Drainage</span>
        </div>
        <div className="flex items-center gap-1.5">
          <span>⚠️ Damage</span>
        </div>
        <div className="flex items-center gap-1.5">
          <span>🚨 Hazard</span>
        </div>
        <div className="flex items-center gap-1.5">
          <span>⛔ Closures</span>
        </div>
      </div>
    </div>
  );
};
