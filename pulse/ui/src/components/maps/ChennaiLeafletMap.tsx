import React, { useEffect, useRef, useState } from 'react';
import { lineShape, useTransit } from '../../api/transit';
import L from 'leaflet';
import { Incident, Hotspot } from '../../types/mobility';
import { AREA, CITY, outside, useBoundary } from '../../api/boundary';
import { iconOf } from '../../api/Categories';
import { LiveTrafficLabel, useLiveTraffic } from '../../api/LiveTraffic';
import { ZoomIn, ZoomOut, RotateCcw, Layers, MapPin } from 'lucide-react';

interface ChennaiLeafletMapProps {
  incidents: Incident[];
  hotspots?: Hotspot[];
  selectedIncident: Incident | null;
  onSelectIncident: (incident: Incident) => void;
  activeLayers: {
    incidents: boolean;
    hotspots: boolean;
  };
  /** pinned incidents: a numbered badge on the map that stays, matched to the label cards */
  pins?: { n: number; id: number; lat: number; lon: number; band: string }[];
  height?: string;
  className?: string;
  /** small maps start with the legend collapsed */
  compactLegend?: boolean;
}

const SEVERITY_COLORS: Record<string, string> = {
  LOW: '#0F8F47',
  MEDIUM: '#C77700',
  HIGH: '#E0540F',
  CRITICAL: '#D12B1F',
};

// One icon per kind of problem (from the category list). Colour shows severity; the icon shows what the problem is.
const svgIcon = (svg: string, color: string, size: number) =>
  `<svg xmlns="http://www.w3.org/2000/svg" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="${color}" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">${svg}</svg>`;

export const ChennaiLeafletMap: React.FC<ChennaiLeafletMapProps> = ({
  incidents,
  hotspots = [],
  selectedIncident,
  onSelectIncident,
  activeLayers,
  pins = [],
  height = '100%',
  className = '',
  compactLegend = false,
}) => {
  // the legend explains only the icons that are on the map
  const legendTypes = [...new Map(incidents.map((i) => iconOf(i.sub ?? i.categoryRaw)).map((x) => [x.key, x])).values()];
  const [legendOpen, setLegendOpen] = useState(!compactLegend);
  const mapContainerRef = useRef<HTMLDivElement>(null);
  const mapInstanceRef = useRef<L.Map | null>(null);
  const markersLayerRef = useRef<L.LayerGroup | null>(null);
  const hotspotsLayerRef = useRef<L.LayerGroup | null>(null);
  const boundaryLayerRef = useRef<L.LayerGroup | null>(null);
  const pinsLayerRef = useRef<L.LayerGroup | null>(null);

  // Initialize Map
  useEffect(() => {
    if (!mapContainerRef.current) return;
    if (mapInstanceRef.current) return;

    try {
      // opens on the whole metropolitan area
      const map = L.map(mapContainerRef.current, {
        minZoom: 7,
        maxZoom: 18,
        zoomSnap: 0.25,
        zoomControl: false,
        attributionControl: true,
      }).fitBounds(AREA);

      // Standard OpenStreetMap tiles (reliable, authentic Chennai cartography, zero watermark)
      const tileLayer = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
        maxZoom: 19,
        attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
      });
      tileLayer.addTo(map);

      // 1. Boundary layer group, filled when the boundary arrives
      const boundaryLayer = L.layerGroup().addTo(map);

      // 2. Hotspots & Incident Markers Layers
      const hotspotsLayer = L.layerGroup().addTo(map);
      const markersLayer = L.layerGroup().addTo(map);
      pinsLayerRef.current = L.layerGroup().addTo(map);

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

  // the metropolitan area: everything outside it is dimmed
  const boundary = useBoundary();
  useEffect(() => {
    const layer = boundaryLayerRef.current;
    if (!layer || !boundary) return;
    layer.clearLayers();
    layer.addLayer(L.geoJSON(outside(boundary), { interactive: false, style: { fillColor: '#14181F', fillOpacity: 0.38, stroke: false } }));
    boundary.polygons.forEach((rings) => {
      const line = rings[0].map(([lon, lat]) => [lat, lon] as [number, number]);
      layer.addLayer(L.polyline(line, { color: '#0F8F47', weight: 6, opacity: 0.3, lineCap: 'round', lineJoin: 'round', interactive: false }));
      layer.addLayer(L.polyline(line, { color: '#14181F', weight: 2.5, opacity: 0.95, dashArray: '5, 5', lineCap: 'round', lineJoin: 'round', interactive: false }));
    });
  }, [boundary]);

  // live traffic: drawn under the markers, removed the moment the layer is switched off
  const traffic = useLiveTraffic();
  useEffect(() => {
    const map = mapInstanceRef.current;
    if (!map || !traffic.on || !traffic.items.length) return;
    const layer = L.layerGroup();
    traffic.items.forEach((t) => {
      const tip = document.createElement('span');
      tip.textContent = t.text;                            // text only: it comes from outside
      const shape = t.line.length > 1 ? L.polyline(t.line, { color: t.colour, weight: 5, opacity: 0.8 }) : L.circleMarker(t.line[0], { radius: 6, color: t.colour, fillOpacity: 0.8 });
      layer.addLayer(shape.bindTooltip(tip, { sticky: true }));
    });
    layer.addTo(map);
    return () => {
      layer.remove();
    };
  }, [traffic.on, traffic.items]);

  // Leaflet does not notice when its box changes size (sidebar folding, columns stacking): tell it, or part of the map stays grey
  useEffect(() => {
    const box = mapContainerRef.current;
    if (!box) return;
    const ro = new ResizeObserver(() => mapInstanceRef.current?.invalidateSize());
    ro.observe(box);
    return () => ro.disconnect();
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
          spot.riskLevel === 'CRITICAL' ? '#D12B1F' : spot.riskLevel === 'ELEVATED' ? '#C77700' : '#14181F';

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
            <strong style="color: #14181F;">${spot.name}</strong><br/>
            <span style="color: #5A6472;">${spot.locality} · ${spot.trend}</span>
          </div>`,
          { sticky: true }
        );

        hotspotsLayer.addLayer(circle);
      });
    }

    // 2. Incident Markers
    if (activeLayers.incidents) {
      incidents.forEach((inc) => {
        const isSelected = selectedIncident?.id === inc.id;
        const isCritical = inc.severity === 'CRITICAL';

        // A plain dot coloured by severity (green, amber, orange, red). The category is in the tooltip and the side panel.
        const sev = SEVERITY_COLORS[inc.severity] ?? '#14181F';
        const size = isSelected ? 40 : 32;
        const pinHtml = `
          <div style="position: relative; width: ${size}px; height: ${size}px;">
            ${isCritical ? `<div class="critical-pulse" style="position:absolute; inset:-8px; border-radius:50%; background:${sev}; opacity:.25;"></div>` : ''}
            <div style="
              position: relative; width: 100%; height: 100%; border-radius: 50%;
              background: ${sev};
              border: ${isSelected ? '3px solid #14181F' : '2px solid #FFFFFF'};
              box-shadow: 0 1px 6px rgba(24, 50, 71, .5);
              display: flex; align-items: center; justify-content: center;
              cursor: pointer;
            ">${svgIcon(iconOf(inc.sub ?? inc.categoryRaw).svg, '#FFFFFF', isSelected ? 22 : 18)}</div>
          </div>
        `;

        const customIcon = L.divIcon({
          html: pinHtml,
          className: 'civic-marker-pin',
          iconSize: [size, size],
          iconAnchor: [size / 2, size / 2],
        });

        // two incidents in one area share a spot: the more severe one goes on top
        const zIndexOffset = isSelected ? 500 : { CRITICAL: 300, HIGH: 200, MEDIUM: 100 }[inc.severity as string] ?? 0;
        if (!inc.coordinates) return;                       // on a line, a route or the whole network: never a made-up pin
        const marker = L.marker(inc.coordinates, { icon: customIcon, zIndexOffset });

        marker.on('click', () => {
          onSelectIncident(inc);
        });

        marker.bindTooltip(
          `<div style="font-family: 'Inter', sans-serif; font-size: 12px; padding: 4px; line-height: 1.35;">
            <div style="font-weight: 700; color: #14181F;">${inc.title}</div>
            <div style="color: #5A6472; font-size: 11px; margin-top: 2px;">
              ${inc.category} · ${inc.locality} · <span style="color: ${sev}; font-weight: 600;">${inc.severity}</span>
            </div>
          </div>`,
          { offset: [0, -10] }
        );

        markersLayer.addLayer(marker);
      });
    }

    // Pan smoothly if selected incident changes
    if (selectedIncident?.coordinates) {
      map.panTo(selectedIncident.coordinates, { animate: true, duration: 0.5 });
    }
  }, [incidents, hotspots, selectedIncident, activeLayers, onSelectIncident]);

  // Problems on a train or metro line: the line itself, or the part between two stations, is highlighted
  const transit = useTransit();
  useEffect(() => {
    const map = mapInstanceRef.current;
    if (!map || !transit || !activeLayers.incidents) return;
    const layer = L.layerGroup();
    incidents
      .filter((i) => i.scope === 'line' && i.lineId)
      .forEach((inc) => {
        const line = transit.lines.find((l) => l.id === inc.lineId);
        if (!line) return;
        const on = selectedIncident?.id === inc.id;
        const tip = document.createElement('span');
        tip.textContent = `${inc.title} · ${inc.severity}`;
        lineShape(line, inc.fromStop, inc.toStop).forEach((part) =>
          layer.addLayer(
            L.polyline(part, { color: SEVERITY_COLORS[inc.severity] ?? '#14181F', weight: on ? 8 : 6, opacity: on ? 0.95 : 0.75 })
              .bindTooltip(tip, { sticky: true })
              .on('click', () => onSelectIncident(inc)),
          ),
        );
      });
    layer.addTo(map);
    return () => {
      layer.remove();
    };
  }, [transit, incidents, selectedIncident, activeLayers, onSelectIncident]);
  const offMap = incidents.filter((i) => !i.coordinates && !(i.scope === 'line' && i.lineId)).length;

  const fittedRef = useRef(false);

  // Pinned incidents: a numbered badge beside the marker. Drawn on its own layer so filters and layer toggles never hide it.
  useEffect(() => {
    const layer = pinsLayerRef.current;
    if (!layer) return;
    layer.clearLayers();
    pins.forEach((p) => {
      const col = SEVERITY_COLORS[p.band.toUpperCase()] ?? '#14181F';
      const html = `<div style="width:22px;height:22px;border-radius:50%;background:#FFFFFF;border:3px solid ${col};color:#14181F;font:700 12px/16px Inter,sans-serif;text-align:center;box-shadow:0 1px 4px rgba(0,0,0,.4)">${p.n}</div>`;
      layer.addLayer(L.marker([p.lat, p.lon], {
        icon: L.divIcon({ html, className: 'civic-marker-pin', iconSize: [22, 22], iconAnchor: [-6, 34] }),
        interactive: false, keyboard: false, zIndexOffset: 1000,
      }));
    });
    // the first time pins arrive, frame them, leaving room for the label panel on the left
    const map = mapInstanceRef.current;
    if (map && pins.length && !fittedRef.current) {
      fittedRef.current = true;
      map.fitBounds(L.latLngBounds(pins.map((p) => [p.lat, p.lon] as [number, number])), { paddingTopLeft: [380, 90], paddingBottomRight: [40, 120], maxZoom: 13 });
    }
  }, [pins]);

  const handleZoomIn = () => {
    if (mapInstanceRef.current) mapInstanceRef.current.zoomIn();
  };

  const handleZoomOut = () => {
    if (mapInstanceRef.current) mapInstanceRef.current.zoomOut();
  };

  const handleResetView = () => {
    mapInstanceRef.current?.fitBounds(AREA);
  };

  const handleCity = () => {
    mapInstanceRef.current?.setView(CITY.center, CITY.zoom);
  };

  return (
    <div
      className={`relative w-full overflow-hidden bg-[#E3E8EE] border border-[#DDE2E8] rounded-sm ${className}`}
      style={{ height }}
    >
      {/* Real Map Canvas */}
      <div ref={mapContainerRef} className="w-full h-full z-0" />

      {offMap > 0 && (
        <p className="absolute bottom-6 right-2 z-[399] max-w-[200px] px-2 py-1 bg-[#FFFFFF]/95 border border-[#DDE2E8] rounded-sm text-[11px] text-[#5A6472]">
          {offMap} more {offMap === 1 ? 'problem has' : 'problems have'} no single place: see the Incidents list
        </p>
      )}

      <LiveTrafficLabel className="absolute top-[200px] right-4 z-[400] max-w-[220px]" />

      {/* Floating Apple/ArcGIS Style Controls (Top Right) */}
      <div className="absolute top-4 right-4 z-[400] flex flex-col gap-1.5">
        <button
          onClick={handleZoomIn}
          title="Zoom in"
          aria-label="Zoom in"
          className="p-2.5 rounded-sm bg-[#FFFFFF] border border-[#DDE2E8] text-[#14181F] hover:bg-[#F3F5F8] transition-colors"
        >
          <ZoomIn className="w-4 h-4" />
        </button>
        <button
          onClick={handleZoomOut}
          title="Zoom out"
          aria-label="Zoom out"
          className="p-2.5 rounded-sm bg-[#FFFFFF] border border-[#DDE2E8] text-[#14181F] hover:bg-[#F3F5F8] transition-colors"
        >
          <ZoomOut className="w-4 h-4" />
        </button>
        <button
          onClick={handleResetView}
          title="Show the whole metropolitan area"
          aria-label="Reset view"
          className="p-2.5 rounded-sm bg-[#FFFFFF] border border-[#DDE2E8] text-[#5A6472] hover:text-[#14181F] hover:bg-[#F3F5F8] transition-colors"
        >
          <RotateCcw className="w-4 h-4" />
        </button>
        <button
          onClick={handleCity}
          title="Zoom to the city"
          className="px-1 py-2 rounded-sm bg-[#FFFFFF] border border-[#DDE2E8] text-xs font-semibold text-[#14181F] hover:bg-[#F3F5F8] transition-colors"
        >
          City
        </button>
      </div>

      {/* Legend (bottom left): what the icons and colours mean */}
      <div className="absolute bottom-4 left-4 max-w-[calc(100%-2rem)] z-[400] select-none">
        {!legendOpen ? (
          <button
            onClick={() => setLegendOpen(true)}
            className="px-3 py-1.5 bg-[#FFFFFF] border border-[#DDE2E8] rounded-sm text-xs font-semibold text-[#14181F] hover:bg-[#F3F5F8]"
          >
            Legend
          </button>
        ) : (
          <div className="relative px-4 py-2.5 bg-[#FFFFFF]/95 border border-[#DDE2E8] rounded-sm text-xs flex flex-col gap-2 text-[#5A6472]">
            <button
              onClick={() => setLegendOpen(false)}
              aria-label="Hide legend"
              className="absolute top-1 right-2 text-[#5A6472] hover:text-[#14181F] text-base leading-none"
            >
              ×
            </button>
        <div className="flex flex-wrap items-center gap-x-1.5 pr-4 text-[#14181F] font-semibold">
          <span className="w-2.5 h-2.5 rounded-full bg-[#14181F] border border-[#0F8F47]" />
          <span>Chennai Metropolitan Area</span>
          {boundary?.label && <span className="font-normal text-[#5A6472]">{boundary.label}</span>}
        </div>
        <div className="flex flex-wrap items-center gap-x-3.5 gap-y-1.5">
          <span className="font-semibold text-[#14181F]">Problem</span>
          {legendTypes.map(({ key, label, svg }) => (
            <div key={key} className="flex items-center gap-1.5">
              <span
                className="w-5 h-5 rounded-full bg-[#5A6472] flex items-center justify-center"
                dangerouslySetInnerHTML={{ __html: svgIcon(svg, '#FFFFFF', 12) }}
              />
              <span>{label}</span>
            </div>
          ))}
        </div>
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
          <span className="font-semibold text-[#14181F]">Severity</span>
          {[['Low', '#0F8F47'], ['Medium', '#C77700'], ['High', '#E0540F'], ['Critical', '#D12B1F']].map(([name, col]) => (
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
