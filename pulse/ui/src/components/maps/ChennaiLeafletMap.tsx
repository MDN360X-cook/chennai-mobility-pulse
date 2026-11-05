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
  /** small maps start with the legend collapsed */
  compactLegend?: boolean;
}

const CATEGORY_COLORS: Record<IncidentCategory, string> = {
  'Traffic Congestion': '#1C1F24',
  'Waterlogging & Drainage': '#2E7D4F',
  'Potholes & Road Damage': '#BF7A0A',
  'Road Closures & Diversions': '#5F5B52',
  'Accidents & Hazards': '#B3261E',
  'Public Transport Disruptions': '#2E7D4F',
};

const SEVERITY_COLORS: Record<string, string> = {
  LOW: '#2E7D4F',
  MEDIUM: '#BF7A0A',
  HIGH: '#CC5A1B',
  CRITICAL: '#B3261E',
};

// One icon per kind of problem (Lucide icon shapes). Colour shows severity; the icon shows what the problem is.
const CATEGORY_SVG: Record<IncidentCategory, string> = {
  'Traffic Congestion':
    '<path d="M19 17h2c.6 0 1-.4 1-1v-3c0-.9-.7-1.7-1.5-1.9C18.7 10.6 16 10 16 10s-1.3-1.4-2.2-2.3c-.5-.4-1.1-.7-1.8-.7H5c-.6 0-1.1.4-1.4.9l-1.4 2.9A3.7 3.7 0 0 0 2 12v4c0 .6.4 1 1 1h2"/><circle cx="7" cy="17" r="2"/><path d="M9 17h6"/><circle cx="17" cy="17" r="2"/>',
  'Waterlogging & Drainage':
    '<path d="M12 22a7 7 0 0 0 7-7c0-2-1-3.9-3-5.5s-3.5-4-4-6.5c-.5 2.5-2 4.9-4 6.5C6 11.1 5 13 5 15a7 7 0 0 0 7 7z"/>',
  'Potholes & Road Damage':
    '<path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3"/><path d="M12 9v4"/><path d="M12 17h.01"/>',
  'Road Closures & Diversions':
    '<circle cx="12" cy="12" r="10"/><path d="m4.9 4.9 14.2 14.2"/>',
  'Accidents & Hazards':
    '<path d="M7.86 2h8.28L22 7.86v8.28L16.14 22H7.86L2 16.14V7.86z"/><path d="M12 8v4"/><path d="M12 16h.01"/>',
  'Public Transport Disruptions':
    '<path d="M8 6v6"/><path d="M15 6v6"/><path d="M2 12h19.6"/><path d="M18 18h3s.5-1.7.8-2.8c.1-.4.2-.8.2-1.2 0-.4-.1-.8-.2-1.2l-1.4-5C20.1 6.8 19.1 6 18 6H4a2 2 0 0 0-2 2v10h3"/><circle cx="7" cy="18" r="2"/><path d="M9 18h5"/><circle cx="16" cy="18" r="2"/>',
};

const svgIcon = (cat: IncidentCategory, color: string, size: number) =>
  `<svg xmlns="http://www.w3.org/2000/svg" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="${color}" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">${CATEGORY_SVG[cat] ?? ''}</svg>`;

const LEGEND_TYPES: [IncidentCategory, string][] = [
  ['Traffic Congestion', 'Traffic'],
  ['Waterlogging & Drainage', 'Waterlogging'],
  ['Potholes & Road Damage', 'Road damage'],
  ['Road Closures & Diversions', 'Closure'],
  ['Accidents & Hazards', 'Accident / hazard'],
  ['Public Transport Disruptions', 'Public transport'],
];

export const ChennaiLeafletMap: React.FC<ChennaiLeafletMapProps> = ({
  incidents,
  hotspots = [],
  selectedIncident,
  onSelectIncident,
  activeLayers,
  height = '100%',
  className = '',
  compactLegend = false,
}) => {
  const [legendOpen, setLegendOpen] = useState(!compactLegend);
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
          fillColor: '#1C1F24',
          fillOpacity: 0.38,
          stroke: false,
        },
      });
      boundaryLayer.addLayer(maskGeoJSON);

      // Soft Glow outer perimeter line
      const outerGlow = L.polyline(CHENNAI_GCC_BOUNDARY, {
        color: '#2E7D4F',
        weight: 6,
        opacity: 0.3,
        lineCap: 'round',
        lineJoin: 'round',
      });
      boundaryLayer.addLayer(outerGlow);

      // Precise GCC Boundary line
      const boundaryLine = L.polyline(CHENNAI_GCC_BOUNDARY, {
        color: '#1C1F24',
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
          spot.riskLevel === 'CRITICAL' ? '#B3261E' : spot.riskLevel === 'ELEVATED' ? '#BF7A0A' : '#1C1F24';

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
            <strong style="color: #1C1F24;">${spot.name}</strong><br/>
            <span style="color: #666257;">${spot.locality} · ${spot.trend}</span>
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
        const color = CATEGORY_COLORS[inc.category] || '#1C1F24';
        const isCritical = inc.severity === 'CRITICAL';

        // A plain dot coloured by severity (green, amber, orange, red). The category is in the tooltip and the side panel.
        const sev = SEVERITY_COLORS[inc.severity] ?? '#1C1F24';
        const size = isSelected ? 40 : 32;
        const pinHtml = `
          <div style="position: relative; width: ${size}px; height: ${size}px;">
            ${isCritical ? `<div class="critical-pulse" style="position:absolute; inset:-8px; border-radius:50%; background:${sev}; opacity:.25;"></div>` : ''}
            <div style="
              position: relative; width: 100%; height: 100%; border-radius: 50%;
              background: ${sev};
              border: ${isSelected ? '3px solid #1C1F24' : '2px solid #FFFFFF'};
              box-shadow: 0 1px 6px rgba(24, 50, 71, .5);
              display: flex; align-items: center; justify-content: center;
              cursor: pointer;
            ">${svgIcon(inc.category, '#FFFFFF', isSelected ? 22 : 18)}</div>
          </div>
        `;

        const customIcon = L.divIcon({
          html: pinHtml,
          className: 'civic-marker-pin',
          iconSize: [size, size],
          iconAnchor: [size / 2, size / 2],
        });

        const marker = L.marker(inc.coordinates, { icon: customIcon });

        marker.on('click', () => {
          onSelectIncident(inc);
        });

        marker.bindTooltip(
          `<div style="font-family: 'Inter', sans-serif; font-size: 12px; padding: 4px; line-height: 1.35;">
            <div style="font-weight: 700; color: #1C1F24;">${inc.title}</div>
            <div style="color: #666257; font-size: 11px; margin-top: 2px;">
              ${inc.category} · ${inc.locality} · <span style="color: ${sev}; font-weight: 600;">${inc.severity}</span>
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
      className={`relative w-full overflow-hidden bg-[#E3DED2] border border-[#D8D3C7] rounded-sm ${className}`}
      style={{ height }}
    >
      {/* Real Map Canvas */}
      <div ref={mapContainerRef} className="w-full h-full z-0" />

      {/* Floating Apple/ArcGIS Style Controls (Top Right) */}
      <div className="absolute top-4 right-4 z-[400] flex flex-col gap-1.5">
        <button
          onClick={handleZoomIn}
          title="Zoom in"
          aria-label="Zoom in"
          className="p-2.5 rounded-sm bg-[#FFFFFF] border border-[#D8D3C7] text-[#1C1F24] hover:bg-[#F6F3EC] transition-colors"
        >
          <ZoomIn className="w-4 h-4" />
        </button>
        <button
          onClick={handleZoomOut}
          title="Zoom out"
          aria-label="Zoom out"
          className="p-2.5 rounded-sm bg-[#FFFFFF] border border-[#D8D3C7] text-[#1C1F24] hover:bg-[#F6F3EC] transition-colors"
        >
          <ZoomOut className="w-4 h-4" />
        </button>
        <button
          onClick={handleResetView}
          title="Reset to Central Chennai"
          aria-label="Reset view"
          className="p-2.5 rounded-sm bg-[#FFFFFF] border border-[#D8D3C7] text-[#666257] hover:text-[#1C1F24] hover:bg-[#F6F3EC] transition-colors"
        >
          <RotateCcw className="w-4 h-4" />
        </button>
      </div>

      {/* Legend (bottom left): what the icons and colours mean */}
      <div className="absolute bottom-4 left-4 z-[400] select-none">
        {!legendOpen ? (
          <button
            onClick={() => setLegendOpen(true)}
            className="px-3 py-1.5 bg-[#FFFFFF] border border-[#D8D3C7] rounded-sm text-xs font-semibold text-[#1C1F24] hover:bg-[#F6F3EC]"
          >
            Legend
          </button>
        ) : (
          <div className="relative px-4 py-2.5 bg-[#FFFFFF]/95 border border-[#D8D3C7] rounded-sm text-xs flex flex-col gap-2 text-[#666257]">
            <button
              onClick={() => setLegendOpen(false)}
              aria-label="Hide legend"
              className="absolute top-1 right-2 text-[#666257] hover:text-[#1C1F24] text-base leading-none"
            >
              ×
            </button>
        <div className="flex items-center gap-1.5 text-[#1C1F24] font-semibold">
          <span className="w-2.5 h-2.5 rounded-full bg-[#1C1F24] border border-[#2E7D4F]" />
          <span>GCC boundary (approximate)</span>
        </div>
        <div className="flex flex-wrap items-center gap-x-3.5 gap-y-1.5">
          <span className="font-semibold text-[#1C1F24]">Problem</span>
          {LEGEND_TYPES.map(([cat, label]) => (
            <div key={cat} className="flex items-center gap-1.5">
              <span
                className="w-5 h-5 rounded-full bg-[#666257] flex items-center justify-center"
                dangerouslySetInnerHTML={{ __html: svgIcon(cat, '#FFFFFF', 12) }}
              />
              <span>{label}</span>
            </div>
          ))}
        </div>
        <div className="flex items-center gap-3">
          <span className="font-semibold text-[#1C1F24]">Severity</span>
          {[['Low', '#2E7D4F'], ['Medium', '#BF7A0A'], ['High', '#CC5A1B'], ['Critical', '#B3261E']].map(([name, col]) => (
            <div key={name} className="flex items-center gap-1.5">
              <span className="w-2.5 h-2.5 rounded-full border border-white" style={{ background: col, boxShadow: '0 0 0 1px rgba(24,50,71,.25)' }} />
              <span>{name}</span>
            </div>
          ))}
        </div>
          </div>
        )}
      </div>
    </div>
  );
};
