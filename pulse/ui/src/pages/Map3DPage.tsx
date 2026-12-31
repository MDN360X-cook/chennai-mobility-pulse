import React, { useEffect, useMemo, useRef, useState } from 'react';
import * as maplibregl from 'maplibre-gl';
import 'maplibre-gl/dist/maplibre-gl.css';
// MapLibre 6 runs its tile processing in a separate worker file; tell it where the bundled copy is
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url';
import { RotateCcw, Rotate3d, Play, Square } from 'lucide-react';
import { LiveTrafficLabel, useLiveTraffic } from '../api/LiveTraffic';
import { outside, useBoundary } from '../api/boundary';
import { getJSON } from '../api/LiveData';
import { useDay } from '../api/Day';
import { MapSwitch } from '../components/maps/MapSwitch';
import { HoverCard, useHoverCard } from '../components/maps/HoverCard';
import { mainOf, pairLabel, shortLabel, useCategories } from '../api/Categories';

/**
 * 3D density map. Incidents are binned into hexagons; each hexagon is raised into a column whose height and colour show how much
 * is happening there. It counts incidents, severity or reports from the data we collect; it is not measured traffic.
 */

maplibregl.setWorkerUrl(workerUrl);

interface Point {
  id: number;
  place: string;
  category: string;
  sub_category: string | null;
  lat: number;
  lon: number;
  n_reports: number;
  severity: number;
  first_seen: string;
  maps?: { url: string; label: string } | null;
}

type Metric = 'heat' | 'count' | 'reports';

const METRICS: { id: Metric; label: string; note: string }[] = [
  { id: 'heat', label: 'By severity', note: 'Each incident counts by its severity (0 to 1), so one critical incident outweighs a minor one.' },
  { id: 'count', label: 'By incidents', note: 'Number of separate incidents in the area.' },
  { id: 'reports', label: 'By reports', note: 'Number of public reports behind those incidents.' },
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

const RAMP_STOPS: [number, string][] = [[0, '#FFF4C2'], [0.2, '#FFD23F'], [0.45, '#FF9F1C'], [0.7, '#F2542D'], [0.9, '#B3201A'], [1, '#6B0F1A']];
const RAMP = RAMP_STOPS.map((x) => x[1]);
const COLOUR_EXPR = ['interpolate', ['linear'], ['get', 't'], ...RAMP_STOPS.flat()] as unknown as maplibregl.ExpressionSpecification;
const REDUCED_MOTION = typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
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

/** the same bands as pipeline.band() */
const bandOf = (s: number): [string, string] => (s >= 75 ? ['CRITICAL', '#D12B1F'] : s >= 55 ? ['HIGH', '#E0540F'] : s >= 30 ? ['MEDIUM', '#C77700'] : ['LOW', '#0F8F47']);

interface Cell {
  ids: number[];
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
      c = { ids: [], q, r, value: 0, n: 0, reports: 0, places: new Map(), cats: new Map(), center: toLonLat(size * Math.sqrt(3) * (q + r / 2), size * 1.5 * r) };
      cells.set(key, c);
    }
    c.n += 1;
    c.ids.push(p.id);
    c.reports += p.n_reports;
    c.value += metric === 'heat' ? (p.severity || 0) / 100 : metric === 'count' ? 1 : p.n_reports;
    c.places.set(p.place, (c.places.get(p.place) ?? 0) + 1);
    c.cats.set(p.sub_category ?? p.category, (c.cats.get(p.sub_category ?? p.category) ?? 0) + 1);
  }
  return [...cells.values()];
}

const top = (m: Map<string, number>, k = 3) => [...m.entries()].sort((a, b) => b[1] - a[1]).slice(0, k).map(([n]) => n);

interface Feat {
  key: string;
  t: number;
  target: number;            // the height this column is growing towards, in metres
  hot: boolean;              // one of the hottest areas: pulses and gets a ring and a ping
  phase: number;
  delay: number;             // staggered start so the columns rise outwards from the hottest area
  props: { value: number; n: number; reports: number; places: string; category: string };
  ring: [number, number][];
  center: [number, number];
}

function toFeats(cells: Cell[], size: number, max: number, hotKeys: Set<string>, stagger: boolean): Feat[] {
  const hottest = cells.reduce((a, c) => (c.value > a.value ? c : a), cells[0]);
  const [hx, hy] = hottest ? toXY(hottest.center[1], hottest.center[0]) : [0, 0];
  return cells.map((c) => {
    const t = Math.min(1, c.value / Math.max(1e-9, max));
    const [x, y] = toXY(c.center[1], c.center[0]);
    return {
      key: `${c.q},${c.r}`,
      t,
      target: Math.max(60, t * size * 5.5),
      hot: hotKeys.has(`${c.q},${c.r}`),
      phase: (c.q * 7 + c.r * 13) % 6.28,
      delay: stagger ? Math.min(1100, (Math.hypot(x - hx, y - hy) / 25000) * 1100) : 0,
      props: { value: Math.round(c.value * 100) / 100, n: c.n, reports: c.reports, places: top(c.places).join(', '), category: pairLabel(top(c.cats, 1)[0]) },
      ring: hexPolygon(c.q, c.r, size * 0.96),        // a little smaller than the cell, so columns stay distinct
      center: c.center,
    };
  });
}

const asFeature = (f: Feat, h: number): GeoJSON.Feature<GeoJSON.Polygon> => ({
  type: 'Feature',
  properties: { key: f.key, t: f.t, h, ...f.props },
  geometry: { type: 'Polygon', coordinates: [f.ring] },
});

// light, plain basemap so the columns carry the colour; falls back to standard OpenStreetMap tiles if that style cannot load
const BASE_STYLE = 'https://tiles.openfreemap.org/styles/positron';
const OSM_STYLE: maplibregl.StyleSpecification = {
  version: 8,
  sources: { osm: { type: 'raster', tiles: ['https://tile.openstreetmap.org/{z}/{x}/{y}.png'], tileSize: 256, attribution: '© OpenStreetMap contributors' } },
  layers: [{ id: 'osm', type: 'raster', source: 'osm' }],
};

/** The city, and the whole metropolitan area the map opens on. */
const CITY = { center: [80.235, 13.04] as [number, number], zoom: 10.7, pitch: 58, bearing: -22 };
const HOME = { center: [79.98, 12.98] as [number, number], zoom: 8.9, pitch: 45, bearing: -12 };
const WIDE = { center: [79.98, 13.0] as [number, number], zoom: 8.2, pitch: 0, bearing: 0 };

export const Map3DPage: React.FC<{ onOpenIncident: (id: string, firstSeen: string) => void; onBack: () => void }> = ({ onOpenIncident, onBack }) => {
  const box = useRef<HTMLDivElement>(null);
  const map = useRef<maplibregl.Map | null>(null);
  const ready = useRef(false);
  const feats = useRef<Feat[]>([]);                       // what the columns are growing towards
  const grown = useRef(new Map<string, { h: number; born: number }>());   // how tall each column is right now
  const dirty = useRef(true);
  const spinRef = useRef(false);
  const touched = useRef(false);
  const introDone = useRef(false);
  const markers = useRef<maplibregl.Marker[]>([]);
  const [points, setPoints] = useState<Point[]>([]);
  const [hours, setHours] = useState(168);
  const [options, setOptions] = useState(false);            // phone: the panel is folded, or it would cover the map
  const { query: dayQuery } = useDay();
  const traffic = useLiveTraffic();
  const [metric, setMetric] = useState<Metric>('heat');
  const [size, setSize] = useState(900);
  const { match } = useCategories();
  const [spin, setSpin] = useState(false);
  const [error, setError] = useState('');
  const boundary = useBoundary();
  const [replay, setReplay] = useState<{ from: number; to: number } | null>(null);
  const [cut, setCut] = useState(0);

  // the card over a column. While it is open the map stops turning, or the column would move away from the mouse
  const { card, show, keep, leave, close } = useHoverCard<{ key: string; at: maplibregl.LngLatLike }>();
  const cardOpen = useRef(false);
  cardOpen.current = !!card;
  const [, moved] = useState(0);

  const typed = useMemo(() => points.map((p) => ({ ...p, sub: p.sub_category, main: mainOf(p.sub_category) })), [points]);
  const { setBarItems } = useCategories();
  useEffect(() => {
    setBarItems(typed);
    return () => setBarItems(null);
  }, [typed, setBarItems]);
  const ofKind = useMemo(() => typed.filter(match), [typed, match]);
  const full = useMemo(() => bin(ofKind, size, metric), [ofKind, size, metric]);
  const fullMax = useMemo(() => Math.max(1e-9, ...full.map((c) => c.value)), [full]);
  // while replaying, only incidents first seen up to the playhead are counted, but heights stay scaled to the final picture
  const shown = useMemo(() => (replay ? ofKind.filter((p) => Date.parse(p.first_seen) <= cut) : ofKind), [ofKind, replay, cut]);
  const cells = useMemo(() => (replay ? bin(shown, size, metric) : full), [replay, shown, size, metric, full]);
  const ranked = useMemo(() => [...cells].sort((a, b) => b.value - a.value).slice(0, 6), [cells]);
  const hotKeys = useMemo(() => new Set(ranked.filter((c) => c.value > 0).map((c) => `${c.q},${c.r}`)), [ranked]);
  const target = useMemo(() => toFeats(cells, size, fullMax, hotKeys, !replay), [cells, size, fullMax, hotKeys, replay]);

  // data
  useEffect(() => {
    let off = false;
    setError('');
    getJSON<{ points: Point[] }>(`/api/map/points?hours=${hours}${dayQuery}`)
      .then((j) => !off && setPoints(j.points))
      .catch((e) => !off && setError(String(e)));
    return () => {
      off = true;
    };
  }, [hours, dayQuery]);

  // new targets: columns that are new start at zero (staggered outwards from the hottest area) and grow; others ease to their new height
  useEffect(() => {
    feats.current = target;
    const now = performance.now();
    const keep = new Set(target.map((f) => f.key));
    for (const k of [...grown.current.keys()]) if (!keep.has(k)) grown.current.delete(k);
    for (const f of target) {
      if (!grown.current.has(f.key)) grown.current.set(f.key, { h: REDUCED_MOTION ? f.target : 0, born: now + (REDUCED_MOTION ? 0 : f.delay) });
    }
    dirty.current = true;
  }, [target]);

  useEffect(() => {
    spinRef.current = spin;                                  // a click on Rotate always works; only the automatic start respects reduced motion
  }, [spin]);

  // map, created once
  useEffect(() => {
    if (!box.current) return;
    const m = new maplibregl.Map({ container: box.current, style: BASE_STYLE, ...WIDE, maxPitch: 78, attributionControl: { compact: true } });
    map.current = m;
    m.addControl(new maplibregl.NavigationControl({ visualizePitch: true }), 'top-right');

    const addLayers = () => {
      if (m.getSource('cells')) return;
      const empty: GeoJSON.FeatureCollection = { type: 'FeatureCollection', features: [] };
      m.addSource('cells', { type: 'geojson', data: empty });
      m.addSource('hot', { type: 'geojson', data: empty });
      m.addLayer({ id: 'cells-line', type: 'line', source: 'cells', paint: { 'line-color': '#FFFFFF', 'line-opacity': 0.55, 'line-width': 0.8 } });
      m.addLayer({
        id: 'cells-3d',
        type: 'fill-extrusion',
        source: 'cells',
        paint: { 'fill-extrusion-color': COLOUR_EXPR, 'fill-extrusion-height': ['get', 'h'], 'fill-extrusion-base': 0, 'fill-extrusion-opacity': 0.92, 'fill-extrusion-vertical-gradient': true },
      });
      m.addLayer({ id: 'hot-ring', type: 'line', source: 'hot', paint: { 'line-color': '#FF3B30', 'line-width': 3, 'line-blur': 2, 'line-opacity': 0.9 } });
      m.addLayer({
        id: 'hot-3d',
        type: 'fill-extrusion',
        source: 'hot',
        paint: { 'fill-extrusion-color': COLOUR_EXPR, 'fill-extrusion-height': ['get', 'h'], 'fill-extrusion-base': 0, 'fill-extrusion-opacity': 0.97, 'fill-extrusion-vertical-gradient': true },
      });
      try {
        m.setLight({ anchor: 'viewport', color: '#FFFFFF', intensity: 0.5, position: [1.4, 210, 45] });
        m.setSky({ 'sky-color': '#BCD8F2', 'horizon-color': '#FFF1D0', 'fog-color': '#EEF4FA', 'sky-horizon-blend': 0.6, 'horizon-fog-blend': 0.5, 'fog-ground-blend': 0.7 });
      } catch {
        /* an older style or renderer without sky or light: the map still works */
      }
      ready.current = true;
      dirty.current = true;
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
    // touching the map hands control back to the user: the slow rotation stops
    const stop = () => {
      touched.current = true;
      setSpin(false);
    };
    m.on('mousedown', stop);
    m.on('touchstart', stop);
    m.on('wheel', stop);

    let over = '';
    for (const layer of ['cells-3d', 'hot-3d']) {
      m.on('mousemove', layer, (e) => {
        const key = e.features?.[0]?.properties?.key as string | undefined;
        if (!key) return;
        m.getCanvas().style.cursor = 'pointer';
        if (key !== over) show({ key, at: e.lngLat });     // it stays where it opened: a card that follows the mouse cannot be clicked
        else keep();
        over = key;
      });
      m.on('mouseleave', layer, () => {
        m.getCanvas().style.cursor = '';
        over = '';
        leave();
      });
    }
    m.on('click', (e) => {
      const layers = ['hot-3d', 'cells-3d'].filter((l) => m.getLayer(l));
      const key = m.queryRenderedFeatures(e.point, { layers })[0]?.properties?.key as string | undefined;
      if (key) show({ key, at: e.lngLat }, true);
      else close();
    });
    m.on('move', () => cardOpen.current && moved((n) => n + 1));

    // one animation loop: columns growing, the hottest ones breathing, the camera turning
    let raf = 0;
    let last = performance.now();
    let lastHot = 0;
    const loop = (now: number) => {
      raf = requestAnimationFrame(loop);
      const dt = Math.min(64, now - last);
      last = now;
      if (!ready.current) return;
      if (spinRef.current && !cardOpen.current) m.setBearing(m.getBearing() + dt * 0.006);          // 6 degrees a second

      const k = REDUCED_MOTION ? 1 : 1 - Math.exp(-dt / 230);
      let moving = false;
      const flat: GeoJSON.Feature<GeoJSON.Polygon>[] = [];
      const hot: GeoJSON.Feature<GeoJSON.Polygon>[] = [];
      for (const f of feats.current) {
        const g = grown.current.get(f.key);
        if (!g) continue;
        if (now >= g.born) g.h += (f.target - g.h) * k;
        if (Math.abs(f.target - g.h) > 1) moving = true;
        if (f.hot) hot.push(asFeature(f, g.h * (REDUCED_MOTION ? 1 : 1 + 0.07 * Math.sin(now / 380 + f.phase))));
        else flat.push(asFeature(f, g.h));
      }
      if (moving || dirty.current) {
        (m.getSource('cells') as maplibregl.GeoJSONSource | undefined)?.setData({ type: 'FeatureCollection', features: flat });
        dirty.current = false;
      }
      if (hot.length && now - lastHot > 33) {                                     // the few hot columns breathe about 30 times a second
        lastHot = now;
        (m.getSource('hot') as maplibregl.GeoJSONSource | undefined)?.setData({ type: 'FeatureCollection', features: hot });
        if (!REDUCED_MOTION && m.getLayer('hot-ring')) m.setPaintProperty('hot-ring', 'line-width', 2.5 + 2 * Math.sin(now / 420));
      } else if (!hot.length && lastHot) {
        lastHot = 0;
        (m.getSource('hot') as maplibregl.GeoJSONSource | undefined)?.setData({ type: 'FeatureCollection', features: [] });
      }
    };
    raf = requestAnimationFrame(loop);

    return () => {
      cancelAnimationFrame(raf);
      markers.current.forEach((x) => x.remove());
      markers.current = [];
      ready.current = false;
      m.remove();
      map.current = null;
    };
  }, []);

  // the outline of the metropolitan area, and a veil over everything outside it
  useEffect(() => {
    const m = map.current;
    if (!m || !boundary) return;
    const draw = () => {
      if (m.getSource('area') || !m.getLayer('cells-line')) return;
      m.addSource('area', { type: 'geojson', data: outside(boundary) });
      m.addLayer({ id: 'area-veil', type: 'fill', source: 'area', paint: { 'fill-color': '#14181F', 'fill-opacity': 0.16 } }, 'cells-line');
      m.addLayer({ id: 'area-line', type: 'line', source: 'area', paint: { 'line-color': '#14181F', 'line-width': 2, 'line-dasharray': [2, 2] } }, 'cells-line');
    };
    draw();
    m.on('style.load', draw);
    return () => {
      m.off('style.load', draw);
    };
  }, [boundary]);

  // live traffic lines, on the ground under the columns
  useEffect(() => {
    const m = map.current;
    if (!m) return;
    const data: GeoJSON.FeatureCollection = {
      type: 'FeatureCollection',
      features: traffic.items.filter((t) => t.line.length > 1).map((t) => ({
        type: 'Feature', properties: { c: t.colour }, geometry: { type: 'LineString', coordinates: t.line.map(([lat, lon]) => [lon, lat]) },
      })),
    };
    const draw = () => {
      const src = m.getSource('live-traffic') as maplibregl.GeoJSONSource | undefined;
      if (src) src.setData(data);
      else if (ready.current && traffic.on) {
        m.addSource('live-traffic', { type: 'geojson', data });
        m.addLayer({ id: 'live-traffic', type: 'line', source: 'live-traffic', paint: { 'line-color': ['get', 'c'], 'line-width': 4, 'line-opacity': 0.85 } }, 'cells-line');
      }
    };
    draw();
    m.on('style.load', draw);
    return () => {
      m.off('style.load', draw);
    };
  }, [traffic.on, traffic.items]);

  // a pinging badge on each of the hottest areas
  useEffect(() => {
    const m = map.current;
    if (!m) return;
    markers.current.forEach((x) => x.remove());
    markers.current = ranked
      .filter((c) => c.value > 0)
      .map((c, i) => {
        const el = document.createElement('div');
        el.className = 'hot-ping';
        el.innerHTML = `<span></span><b>${i + 1}</b>`;
        return new maplibregl.Marker({ element: el }).setLngLat(c.center).addTo(m);
      });
  }, [ranked]);

  // opening shot: fly in from the wide view once the first data arrives, then turn slowly until the user touches the map
  useEffect(() => {
    const m = map.current;
    if (!m || introDone.current || points.length === 0) return;
    introDone.current = true;
    const go = () => {
      if (REDUCED_MOTION) {
        m.jumpTo(HOME);
        return;
      }
      m.flyTo({ ...HOME, duration: 3600, essential: true });
      m.once('moveend', () => !touched.current && setSpin(true));
    };
    go();                                                    // not waiting for 'idle': it never fires while the columns keep moving
  }, [points]);

  // replay: the playhead moves from the oldest incident to now over nine seconds
  useEffect(() => {
    if (!replay) return;
    const t0 = performance.now();
    const id = setInterval(() => {
      const p = Math.min(1, (performance.now() - t0) / 9000);
      setCut(replay.from + (replay.to - replay.from) * p);
      if (p >= 1) {
        clearInterval(id);
        setReplay(null);
      }
    }, 140);
    return () => clearInterval(id);
  }, [replay]);

  const startReplay = () => {
    const times = ofKind.map((p) => Date.parse(p.first_seen)).filter((x) => !Number.isNaN(x));
    if (times.length < 2) return;
    const from = Math.min(...times);
    setCut(from);
    setReplay({ from, to: Math.max(...times) });
  };

  const cardCell = card && cells.find((c) => `${c.q},${c.r}` === card.key);
  const cardPoints = cardCell ? typed.filter((p) => cardCell.ids.includes(p.id)).sort((a, b) => b.severity - a.severity) : [];
  const cardAt = card && map.current ? map.current.project(card.at) : null;

  const fly = (c: Cell) => map.current?.flyTo({ center: c.center, zoom: 12.6, pitch: 62, duration: 1400 });
  const reset = () => map.current?.flyTo({ ...HOME, duration: 1200 });
  const max = Math.max(0, ...cells.map((c) => c.value));
  const btn = (on: boolean) =>
    `px-2.5 py-1 rounded-sm text-xs font-medium transition-colors ${on ? 'bg-[#14181F] text-white' : 'bg-[#EFEFF3] text-[#5A6472] hover:text-[#14181F]'}`;
  const progress = replay ? Math.round(((cut - replay.from) / Math.max(1, replay.to - replay.from)) * 100) : 0;

  return (
    <div className="relative w-full h-full min-h-[480px] overflow-hidden bg-[#E6EBF1]">
      <div ref={box} style={{ position: 'absolute', inset: 0 }} />
      {cardCell && cardAt && cardPoints.length > 0 && (
        <HoverCard
          at={cardAt}
          box={{ w: box.current?.clientWidth ?? 0, h: box.current?.clientHeight ?? 0 }}
          heading={`${top(cardCell.places).join(', ')} · ${cardCell.n} incident${cardCell.n === 1 ? '' : 's'}, ${cardCell.reports} report${cardCell.reports === 1 ? '' : 's'}`}
          items={cardPoints.map((p) => ({
            id: String(p.id),
            title: `${shortLabel(p.sub_category ?? p.category)} at ${p.place}`,
            detail: `First reported ${new Date(p.first_seen).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', timeZone: 'Asia/Kolkata' })} · ${p.n_reports} report${p.n_reports === 1 ? '' : 's'}`,
            severity: bandOf(p.severity)[0],
            colour: bandOf(p.severity)[1],
            maps: p.maps,
          }))}
          onOpen={(id) => {
            const p = cardPoints.find((x) => String(x.id) === id);
            close();
            if (p) onOpenIncident(id, p.first_seen);
          }}
          onEnter={keep}
          onLeave={leave}
          onClose={close}
        />
      )}
      <LiveTrafficLabel className="absolute bottom-8 right-4 z-10 max-w-[260px]" />

      <div className="absolute top-3.5 left-3.5 z-10 flex gap-2">
        <MapSwitch view="heat" onPins={onBack} />
        <button onClick={() => setOptions((v) => !v)} aria-expanded={options} className={`md:hidden px-2.5 rounded-sm border border-[#EBEBF0] text-xs font-semibold text-[#14181F] ${options ? 'bg-[#14181F] !text-white' : 'bg-[#FFFFFF]'}`}>Options</button>
      </div>
      <div className={`${options ? '' : 'hidden'} md:block absolute top-14 left-3.5 w-72 z-20 max-h-[calc(100%-4.25rem)] overflow-y-auto p-3.5 bg-[#FFFFFF]/95 backdrop-blur border border-[#EBEBF0] rounded-sm space-y-3 text-xs select-none`}>
        <div>
          <p className="text-[#14181F] leading-snug">Taller, darker columns mean more is happening in that area. The pulsing red ones are the hottest.</p>
        </div>

        <div>
          <span className="font-semibold text-[#5A6472] block mb-1">Time window</span>
          <div className="flex gap-1">
            {WINDOWS.map((w) => (
              <button key={w.hours} onClick={() => setHours(w.hours)} className={btn(hours === w.hours)}>
                {w.label}
              </button>
            ))}
          </div>
        </div>

        <details>
          <summary className="font-semibold text-[#5A6472] cursor-pointer">Advanced</summary>
          <div className="mt-2 space-y-3">
        <div>
          <span className="font-semibold text-[#5A6472] block mb-1">Height shows</span>
          <div className="flex flex-wrap gap-1">
            {METRICS.map((mt) => (
              <button key={mt.id} onClick={() => setMetric(mt.id)} className={btn(metric === mt.id)} title={mt.note}>
                {mt.label}
              </button>
            ))}
          </div>
          <p className="text-xs text-[#5A6472] mt-1 leading-snug">{METRICS.find((x) => x.id === metric)?.note}</p>
        </div>

        <div>
          <span className="font-semibold text-[#5A6472] block mb-1">Cell size</span>
          <div className="flex gap-1">
            {SIZES.map((s) => (
              <button key={s.m} onClick={() => setSize(s.m)} className={btn(size === s.m)}>
                {s.label}
              </button>
            ))}
          </div>
        </div>
          </div>
        </details>

        <label className="flex items-start gap-2 text-[#14181F] cursor-pointer">
          <input type="checkbox" checked={traffic.on} onChange={traffic.toggle} className="mt-0.5" />
          <span>
            Live traffic
            <span className="block text-xs text-[#5A6472]">From TomTom, not recorded. Drawn as lines, never part of the columns.</span>
          </span>
        </label>

        <div className="flex flex-wrap items-center gap-2 pt-1 border-t border-[#EBEBF0]">
          <button onClick={replay ? () => setReplay(null) : startReplay} className={`flex items-center gap-1.5 ${btn(!!replay)}`}>
            {replay ? <Square className="w-3.5 h-3.5" /> : <Play className="w-3.5 h-3.5" />}
            {replay ? 'Stop' : 'Replay'}
          </button>
          <button onClick={() => { touched.current = true; setSpin((v) => !v); }} className={`flex items-center gap-1.5 ${btn(spin)}`}>
            <Rotate3d className="w-3.5 h-3.5" />
            {spin ? 'Stop rotating' : 'Rotate'}
          </button>
          <button onClick={reset} className={`flex items-center gap-1.5 ${btn(false)}`}>
            <RotateCcw className="w-3.5 h-3.5" />
            Reset view
          </button>
          <button onClick={() => map.current?.flyTo({ ...CITY, duration: 1200 })} className={btn(false)}>
            City
          </button>
        </div>
        <p className="text-xs text-[#8693A3]">Replay shows incidents building up over the chosen time window. Drag to pan, right-drag or Ctrl-drag to tilt and rotate, scroll to zoom.{boundary?.label ? ` Boundary: ${boundary.label}.` : ''}</p>
      </div>

      <div className="hidden md:block absolute top-4 right-16 w-64 z-10 p-3.5 bg-[#FFFFFF]/95 backdrop-blur border border-[#EBEBF0] rounded-sm text-xs">
        <h3 className="text-sm font-bold text-[#14181F] mb-0.5">Hottest areas</h3>
        <p className="text-xs text-[#5A6472] mb-2">
          {shown.length} incident{shown.length === 1 ? '' : 's'} in {cells.length} area{cells.length === 1 ? '' : 's'}. Ranked by the measure you
          chose; the number shown is incidents.
        </p>
        {ranked.length === 0 && !error && <p className="text-[#5A6472]">Nothing in this window. Try a longer one.</p>}
        {error && <p className="text-[#D12B1F]">Could not load: {error}</p>}
        <div className="space-y-1">
          {ranked.map((c, i) => (
            <button key={`${c.q},${c.r}`} onClick={() => fly(c)} className="w-full text-left px-2 py-1.5 rounded-sm hover:bg-[#F5F5F7] flex items-center justify-between gap-2">
              <span className="truncate text-[#14181F]">
                <span className="inline-flex w-4 h-4 mr-1.5 rounded-full bg-[#D12B1F] text-white text-[11px] font-bold items-center justify-center">{i + 1}</span>
                {top(c.places, 2).join(', ')}
              </span>
              <span className="shrink-0 font-semibold text-[#14181F]">{c.n}</span>
            </button>
          ))}
        </div>
      </div>

      {replay && (
        <div className="absolute bottom-6 left-1/2 -translate-x-1/2 z-10 w-[min(520px,70vw)] px-4 py-3 bg-[#14181F]/92 text-white rounded-sm text-xs">
          <div className="flex items-baseline justify-between mb-1.5">
            <span className="font-semibold">Replaying the last {WINDOWS.find((w) => w.hours === hours)?.label ?? ''}</span>
            <span className="tabular-nums">{new Date(cut).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })}</span>
          </div>
          <div className="h-1.5 rounded-full bg-white/20 overflow-hidden">
            <div className="h-full bg-[#14181F] !text-white" style={{ width: `${progress}%` }} />
          </div>
          <div className="mt-1.5 text-white/70">{shown.length} of {ofKind.length} incidents so far</div>
        </div>
      )}

      <div className="absolute bottom-6 left-4 md:left-[19.5rem] z-10 px-3.5 py-2.5 bg-[#FFFFFF]/95 backdrop-blur border border-[#EBEBF0] rounded-sm text-xs text-[#5A6472]">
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
