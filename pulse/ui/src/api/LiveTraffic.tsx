import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';

/** One TomTom record, held in this page only while it is on screen. It is never sent anywhere, counted or exported. */
export interface TrafficItem {
  line: [number, number][];          // [lat, lon]
  colour: string;
  text: string;
}

interface LiveTraffic {
  on: boolean;
  toggle: () => void;
  items: TrafficItem[];
  caption: string;
  error: string;
  updated: Date | null;
}

const EVERY = 15 * 60_000;
// magnitudeOfDelay: 1 minor, 2 moderate, 3 major, 4 closed or without an end
const COLOUR: Record<number, string> = { 1: '#C77700', 2: '#E0540F', 3: '#D12B1F', 4: '#566070' };

const Ctx = createContext<LiveTraffic>({ on: false, toggle: () => {}, items: [], caption: '', error: '', updated: null });
export const useLiveTraffic = () => useContext(Ctx);

interface Raw {
  incidents?: {
    geometry: { type: string; coordinates: [number, number] | [number, number][] };
    properties: { id?: string; magnitudeOfDelay?: number; events?: { description: string }[]; from?: string; to?: string; delay?: number | null };
  }[];
}

const parse = (j: Raw): TrafficItem[] =>
  (j.incidents ?? []).map(({ geometry: g, properties: p }) => {
    const pts = (g.type === 'LineString' ? g.coordinates : [g.coordinates]) as [number, number][];
    const what = (p.events ?? []).map((e) => e.description).join('; ') || 'Traffic incident';
    const where = [p.from, p.to].filter(Boolean).join(' to ');
    return {
      line: pts.map(([lon, lat]) => [lat, lon]),
      colour: COLOUR[p.magnitudeOfDelay ?? 0] ?? '#C77700',
      text: [what, where, p.delay ? `about ${Math.max(1, Math.round(p.delay / 60))} min delay` : ''].filter(Boolean).join(' · '),
    };
  });

/** Live traffic is off until someone turns it on, and is read only while a map for today is really being looked at. */
export const LiveTrafficProvider: React.FC<{ mapShown: boolean; isToday: boolean; children: React.ReactNode }> = ({ mapShown, isToday, children }) => {
  const [on, setOn] = useState(false);
  const [items, setItems] = useState<TrafficItem[]>([]);
  const [caption, setCaption] = useState('');
  const [error, setError] = useState('');
  const [updated, setUpdated] = useState<Date | null>(null);
  const last = useRef(0);
  const hasCaption = useRef(false);
  const active = on && isToday;

  const load = useCallback(async () => {
    last.current = Date.now();
    try {
      // the area is larger than one request may cover: read every part, and keep a jam that lies on the seam once
      const read = async (part: number) => {
        const r = await fetch(`/api/live/traffic?part=${part}`);
        const j = await r.json();
        if (!r.ok) throw new Error(j.detail);
        return { j: j as Raw, parts: Number(r.headers.get('X-Parts')) || 1 };
      };
      const first = await read(0);
      const rest = await Promise.all(Array.from({ length: first.parts - 1 }, (_, i) => read(i + 1)));
      if (!hasCaption.current) {
        const c = await fetch('/api/live/attribution');
        if (c.ok) {
          setCaption((await c.json()).copyrightsCaption ?? '');
          hasCaption.current = true;
        }
      }
      const seen = new Set<string>();
      const all = [first, ...rest].flatMap((x) => x.j.incidents ?? []).filter(({ properties: p, geometry: g }) => {
        const key = p.id ?? JSON.stringify(g.coordinates);
        return !seen.has(key) && !!seen.add(key);
      });
      setItems(parse({ incidents: all }));
      setUpdated(new Date());
      setError('');
    } catch (e) {
      setItems([]);
      setError((e as Error).message || 'Live traffic is not available.');
    }
  }, []);

  useEffect(() => {
    if (!active) {
      setItems([]);
      setUpdated(null);
      setError('');
      last.current = 0;
      return;
    }
    if (!mapShown) return;
    const check = () => {
      if (document.visibilityState === 'visible' && Date.now() - last.current >= EVERY) load();
    };
    check();
    const t = setInterval(check, 30_000);
    document.addEventListener('visibilitychange', check);
    return () => {
      clearInterval(t);
      document.removeEventListener('visibilitychange', check);
    };
  }, [active, mapShown, load]);

  const toggle = useCallback(() => setOn((v) => !v), []);
  const value = useMemo(() => ({ on: active, toggle, items, caption, error, updated }), [active, toggle, items, caption, error, updated]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
};

/** The label that must be on screen whenever the live layer is. */
export const LiveTrafficLabel: React.FC<{ className?: string }> = ({ className = '' }) => {
  const t = useLiveTraffic();
  if (!t.on) return null;
  return (
    <div role="status" className={`px-2.5 py-1.5 bg-[#FFFFFF] border border-[#DDE2E8] text-[11px] text-[#14181F] leading-snug ${className}`}>
      <span className="font-semibold">Live traffic from TomTom, not recorded</span>
      <span className="block text-[#5A6472]">
        {t.error || (t.updated ? `${t.items.length} on the map, read at ${t.updated.toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit', hour12: true, timeZone: 'Asia/Kolkata' })}` : 'Loading…')}
        {t.caption && ` · ${t.caption}`}
      </span>
    </div>
  );
};
