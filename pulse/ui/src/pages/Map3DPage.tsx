import React, { useEffect, useMemo, useRef, useState } from 'react';
import * as maplibregl from 'maplibre-gl';
import 'maplibre-gl/dist/maplibre-gl.css';
// MapLibre 6 runs its tile processing in a separate worker file; tell it where the bundled copy is
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url';
import { RotateCcw, Rotate3d } from 'lucide-react';
import { getJSON } from '../api/LiveData';
import { uiCategory } from '../api/adapter';

/**
 * 3D density map. Incidents are binned into hexagons; each hexagon is raised into a column whose height and colour show how much
 * is happening there. It counts incidents, severity or reports from the data we collect; it is not measured traffic.
 */

maplibregl.setWorkerUrl(workerUrl);

interface Point {
  id: number;
  place: string;
  category: string;
  lat: number;
  lon: number;
  n_reports: number;
  severity: number;
  first_seen: string;
}

type Metric = 'heat' | 'count' | 'reports';

const METRICS: { id: Metric; label: string; note: string }[] = [
  { id: 'heat', label: 'Severity-weighted', note: 'Each incident counts by its severity (0 to 1), so one critical incident outweighs a minor one.' },
  { id: 'count', label: 'Incidents', note: 'Number of separate incidents in the area.' },
  { id: 'reports', label: 'Reports', note: 'Number of public reports and feed records behind those incidents.' },
];

const KINDS: { id: string; label: string }[] = [
  { id: 'ALL', label: 'All' },
  { id: 'Traffic Congestion', label: 'Traffic' },
  { id: 'Waterlogging & Drainage', label: 'Waterlogging' },
  { id: 'Potholes & Road Damage', label: 'Road damage' },
  { id: 'Road Closures & Diversions', label: 'Closures' },
  { id: 'Accidents & Hazards', label: 'Accidents' },
  { id: 'Public Transport Disruptions', label: 'Transport' },
];

const WINDOWS: { hours: number; label: string }[] = [
  { hours: 3, label: '3 h' },
  { hours: 24, label: '24 h' },
  { hours: 168, label: '7 days' },
  { hours: 720, label: '30 days' },
];

const SIZES: { m: number; label: string }[] = [
  { m: 500, label: 'Fine' },
  { m: 900, label: 'Medium' },
  { m: 1600, label: 'Coarse' },
];

const RAMP = ['#9CC9D9', '#F0C05A', '#E0703A', '#B3202A'];
const ORIGIN = { lat: 13.04, lon: 80.22 };
const M_PER_DEG_LAT = 110540;
const M_PER_DEG_LON = 111320 * Math.cos((ORIGIN.lat * Math.PI) / 180);

// ---------------------------------------------------------------- hexagon maths (pointy-top, axial coordinates)
const toXY = (lat: number, lon: number): [number, number] => [(lon - ORIGIN.lon) * M_PER_DEG_LON, (lat - ORIGIN.lat) * M_PER_DEG_LAT];
const toLonLat = (x: number, y: number): [number, number] => [ORIGIN.lon + x / M_PER_DEG_LON, ORIGIN.lat + y / M_PER_DEG_LAT];

function hexOf(x: number, y: number, s: number): [number, number] {
  const q = ((Math.sqrt(3) / 3) * x - y / 3) / s;
  const r = ((2 / 3) * y) / s;
  // cube rounding
  let rx = Math.round(q);
  let rz = Math.round(r);
  const ry = Math.round(-q - r);
  const dx = Math.abs(rx - q);
  const dy = Math.abs(ry - (-q - r));
  const dz = Math.abs(rz - r);
  if (dx > dy && dx > dz) rx = -ry - rz;
  else if (dy > dz) {
    /* ry would change; q and r are unaffected */
  } else rz = -rx - ry;
  return [rx, rz];
}

function hexPolygon(q: number, r: number, s: number): [number, number][] {
  const cx = s * Math.sqrt(3) * (q + r / 2);
  const cy = s * 1.5 * r;
  const ring: [number, number][] = [];
  for (let i = 0; i < 6; i++) {
    const a = (Math.PI / 180) * (60 * i - 30);
    ring.push(toLonLat(cx + s * Math.cos(a), cy + s * Math.sin(a)));
  }
  ring.push(ring[0]);
  return ring;
}

interface Cell {
  q: number;
  r: number;
  value: number;
  n: number;
  reports: number;
  places: Map<string, number>;
  cats: Map<string, number>;
  center: [number, number];
}

function bin(points: Point[], size: number, metric: Metric): Cell[] {
  const cells = new Map<string, Cell>();
  for (const p of points) {
    const [x, y] = toXY(p.lat, p.lon);
    const [q, r] = hexOf(x, y, size);
    const key = `${q},${r}`;
    let c = cells.get(key);
    if (!c) {
      c = { q, r, value: 0, n: 0, reports: 0, places: new Map(), cats: new Map(), center: toLonLat(size * Math.sqrt(3) * (q + r / 2), size * 1.5 * r) };
      cells.set(key, c);
    }
    c.n += 1;
    c.reports += p.n_reports;
    c.value += metric === 'heat' ? (p.severity || 0) / 100 : metric === 'count' ? 1 : p.n_reports;
    c.places.set(p.place, (c.places.get(p.place) ?? 0) + 1);
    c.cats.set(p.category, (c.cats.get(p.category) ?? 0) + 1);
  }
  return [...cells.values()];
}

const top = (m: Map<string, number>, k = 3) => [...m.entries()].sort((a, b) => b[1] - a[1]).slice(0, k).map(([n]) => n);

function toGeoJSON(cells: Cell[], size: number): GeoJSON.FeatureCollection<GeoJSON.Polygon> {
  const max = Math.max(1e-9, ...cells.map((c) => c.value));
  return {
    type: 'FeatureCollection',
    features: cells.map((c) => {
      const t = c.value / max;
      return {
        type: 'Feature',
        properties: {
          t,
          h: Math.max(60, t * size * 5.5),
          value: Math.round(c.value * 100) / 100,
          n: c.n,
          reports: c.reports,
          places: top(c.places).join(', '),
          category: uiCategory(top(c.cats, 1)[0] ?? 'congestion'),
        },
        geometry: { type: 'Polygon', coordinates: [hexPolygon(c.q, c.r, size * 0.96)] },   // a little smaller than the cell, so columns stay distinct
      };
    }),
  };
}

// light, plain basemap so the columns carry the colour; falls back to standard OpenStreetMap tiles if that style cannot load
const BASE_STYLE = 'https://tiles.openfreemap.org/styles/positron';
const OSM_STYLE: maplibregl.StyleSpecification = {
  version: 8,
  sources: { osm: { type: 'raster', tiles: ['https://tile.openstreetmap.org/{z}/{x}/{y}.png'], tileSize: 256, attribution: '© OpenStreetMap contributors' } },
  layers: [{ id: 'osm', type: 'raster', source: 'osm' }],
};

const HOME = { center: [80.235, 13.04] as [number, number], zoom: 10.7, pitch: 58, bearing: -22 };

export const Map3DPage: React.FC = () => {
  const box = useRef<HTMLDivElement>(null);
  const map = useRef<maplibregl.Map | null>(null);
  const ready = useRef(false);
  const geo = useRef<GeoJSON.FeatureCollection>({ type: 'FeatureCollection', features: [] });
  const [points, setPoints] = useState<Point[]>([]);
  const [hours, setHours] = useState(168);
  const [feed, setFeed] = useState(true);
  const [metric, setMetric] = useState<Metric>('heat');
  const [size, setSize] = useState(900);
  const [kind, setKind] = useState('ALL');
  const [spin, setSpin] = useState(false);
  const [error, setError] = useState('');

  const shown = useMemo(() => (kind === 'ALL' ? points : points.filter((p) => uiCategory(p.category) === kind)), [points, kind]);
  const cells = useMemo(() => bin(shown, size, metric), [shown, size, metric]);
  const geojson = useMemo(() => toGeoJSON(cells, size), [cells, size]);
  const ranked = useMemo(() => [...cells].sort((a, b) => b.value - a.value).slice(0, 6), [cells]);
  geo.current = geojson;

  // data
  useEffect(() => {
    let off = false;
    setError('');
    getJSON<{ points: Point[] }>(`/api/map/points?hours=${hours}&feed=${feed ? 1 : 0}`)
      .then((j) => !off && setPoints(j.points))
      .catch((e) => !off && setError(String(e)));
    return () => {
      off = true;
    };
  }, [hours, feed]);

  // map, created once
  useEffect(() => {
    if (!box.current) return;
    const m = new maplibregl.Map({ container: box.current, style: BASE_STYLE, ...HOME, maxPitch: 75, attributionControl: { compact: true } });
    map.current = m;
    m.addControl(new maplibregl.NavigationControl({ visualizePitch: true }), 'top-right');

    const addLayers = () => {
      if (m.getSource('cells')) return;
      m.addSource('cells', { type: 'geojson', data: geo.current });
      m.addLayer({
        id: 'cells-3d',
        type: 'fill-extrusion',
        source: 'cells',
        paint: {
          'fill-extrusion-color': ['interpolate', ['linear'], ['get', 't'], 0, RAMP[0], 0.35, RAMP[1], 0.7, RAMP[2], 1, RAMP[3]],
          'fill-extrusion-height': ['get', 'h'],
          'fill-extrusion-base': 0,
          'fill-extrusion-opacity': 0.9,
          'fill-extrusion-vertical-gradient': true,
        },
      });
      ready.current = true;
    };
    let fellBack = false;
    m.on('style.load', addLayers);
    m.on('error', (e) => {
      // the vector style could not be loaded (offline, or the host is down): switch once to plain OSM tiles
      if (!fellBack && !m.isStyleLoaded() && String(e.error?.message ?? '').match(/style|fetch|Failed|Network/i)) {
        fellBack = true;
        ready.current = false;
        m.setStyle(OSM_STYLE);
      }
    });

    const popup = new maplibregl.Popup({ closeButton: false, closeOnClick: false, offset: 14 });
    m.on('mousemove', 'cells-3d', (e) => {
      const f = e.features?.[0];
      if (!f) return;
      m.getCanvas().style.cursor = 'pointer';
      const p = f.properties as Record<string, string | number>;
      popup
        .setLngLat(e.lngLat)
        .setHTML(
          `<div style="font:12px/1.4 Inter,system-ui,sans-serif;color:#183247">
             <strong>${p.places || 'Area'}</strong><br/>
             <span style="color:#61758A">${p.n} incident${Number(p.n) === 1 ? '' : 's'} · ${p.reports} report${Number(p.reports) === 1 ? '' : 's'}</span><br/>
             <span style="color:#61758A">Mostly ${p.category}</span>
           </div>`,
        )
        .addTo(m);
    });
    m.on('mouseleave', 'cells-3d', () => {
      m.getCanvas().style.cursor = '';
      popup.remove();
    });
    return () => {
      ready.current = false;
      m.remove();
      map.current = null;
    };
  }, []);

  // push new data into the map whenever it changes
  useEffect(() => {
    const m = map.current;
    if (!m) return;
    const push = () => (m.getSource('cells') as maplibregl.GeoJSONSource | undefined)?.setData(geojson);
    if (ready.current) push();
    else m.once('idle', push);
  }, [geojson]);

  // slow auto-rotation
  useEffect(() => {
    if (!spin) return;
    const t = setInterval(() => map.current?.setBearing((map.current.getBearing() + 0.25) % 360), 40);
    return () => clearInterval(t);
  }, [spin]);

  const fly = (c: Cell) => map.current?.flyTo({ center: c.center, zoom: 12.6, pitch: 62, duration: 1400 });
  const reset = () => map.current?.flyTo({ ...HOME, duration: 1200 });
  const max = Math.max(0, ...cells.map((c) => c.value));
  const btn = (on: boolean) =>
    `px-2.5 py-1 rounded-md text-xs font-medium transition-colors ${on ? 'bg-[#21627F] text-white' : 'bg-[#EDF2F5] text-[#61758A] hover:text-[#183247]'}`;

  return (
    <div className="relative w-full h-[calc(100vh-4rem)] overflow-hidden bg-[#E9EEF1]">
      <div ref={box} style={{ position: 'absolute', inset: 0 }} />

      <div className="absolute top-4 left-4 w-72 z-10 p-3.5 bg-[#FFFFFF]/95 backdrop-blur border border-[#DFE6EA] rounded-xl shadow-sm space-y-3 text-xs select-none">
        <div>
          <h2 className="text-sm font-bold text-[#183247]">3D density map</h2>
          <p className="text-[#61758A] leading-snug">Taller, darker columns mean more happening in that area.</p>
        </div>

        <div>
          <span className="font-semibold text-[#61758A] block mb-1">Time window</span>
          <div className="flex gap-1">
            {WINDOWS.map((w) => (
              <button key={w.hours} onClick={() => setHours(w.hours)} className={btn(hours === w.hours)}>
                {w.label}
              </button>
            ))}
          </div>
        </div>

        <div>
          <span className="font-semibold text-[#61758A] block mb-1">Kind of problem</span>
          <div className="flex flex-wrap gap-1">
            {KINDS.map((k) => (
              <button key={k.id} onClick={() => setKind(k.id)} className={btn(kind === k.id)}>
                {k.label}
              </button>
            ))}
          </div>
        </div>

        <div>
          <span className="font-semibold text-[#61758A] block mb-1">Height shows</span>
          <div className="flex flex-wrap gap-1">
            {METRICS.map((mt) => (
              <button key={mt.id} onClick={() => setMetric(mt.id)} className={btn(metric === mt.id)} title={mt.note}>
                {mt.label}
              </button>
            ))}
          </div>
          <p className="text-[11px] text-[#61758A] mt-1 leading-snug">{METRICS.find((x) => x.id === metric)?.note}</p>
        </div>

        <div>
          <span className="font-semibold text-[#61758A] block mb-1">Cell size</span>
          <div className="flex gap-1">
            {SIZES.map((s) => (
              <button key={s.m} onClick={() => setSize(s.m)} className={btn(size === s.m)}>
                {s.label}
              </button>
            ))}
          </div>
        </div>

        <label className="flex items-start gap-2 text-[#183247] cursor-pointer">
          <input type="checkbox" checked={feed} onChange={(e) => setFeed(e.target.checked)} className="mt-0.5" />
          <span>
            Include TomTom traffic-feed incidents
            <span className="block text-[11px] text-[#61758A]">Off shows only incidents that people reported.</span>
          </span>
        </label>

        <div className="flex items-center gap-2 pt-1 border-t border-[#DFE6EA]">
          <button onClick={() => setSpin((v) => !v)} className={`flex items-center gap-1.5 ${btn(spin)}`}>
            <Rotate3d className="w-3.5 h-3.5" />
            Rotate
          </button>
          <button onClick={reset} className={`flex items-center gap-1.5 ${btn(false)}`}>
            <RotateCcw className="w-3.5 h-3.5" />
            Reset view
          </button>
        </div>
        <p className="text-[11px] text-[#8497A8]">Drag to pan, right-drag or Ctrl-drag to tilt and rotate, scroll to zoom.</p>
      </div>

      <div className="absolute top-4 right-16 w-64 z-10 p-3.5 bg-[#FFFFFF]/95 backdrop-blur border border-[#DFE6EA] rounded-xl shadow-sm text-xs">
        <h3 className="text-sm font-bold text-[#183247] mb-0.5">Hottest areas</h3>
        <p className="text-[11px] text-[#61758A] mb-2">
          {shown.length} incident{shown.length === 1 ? '' : 's'} in {cells.length} area{cells.length === 1 ? '' : 's'}. Ranked by the measure you
          chose; the number shown is incidents.
        </p>
        {ranked.length === 0 && !error && <p className="text-[#61758A]">Nothing in this window. Try a longer one.</p>}
        {error && <p className="text-[#C94F52]">Could not load: {error}</p>}
        <div className="space-y-1">
          {ranked.map((c, i) => (
            <button key={`${c.q},${c.r}`} onClick={() => fly(c)} className="w-full text-left px-2 py-1.5 rounded-md hover:bg-[#F5F7F8] flex items-center justify-between gap-2">
              <span className="truncate text-[#183247]">
                <span className="text-[#8497A8] mr-1.5">{i + 1}</span>
                {top(c.places, 2).join(', ')}
              </span>
              <span className="shrink-0 font-semibold text-[#183247]">{c.n}</span>
            </button>
          ))}
        </div>
      </div>

      <div className="absolute bottom-6 left-4 z-10 px-3.5 py-2.5 bg-[#FFFFFF]/95 backdrop-blur border border-[#DFE6EA] rounded-lg shadow-sm text-[11px] text-[#61758A]">
        <div className="h-2 w-48 rounded-full" style={{ background: `linear-gradient(90deg, ${RAMP.join(',')})` }} />
        <div className="flex justify-between mt-1 w-48">
          <span>Low</span>
          <span>{max > 0 ? `High (${Math.round(max * 10) / 10})` : 'High'}</span>
        </div>
      </div>
    </div>
  );
};

export default Map3DPage;
