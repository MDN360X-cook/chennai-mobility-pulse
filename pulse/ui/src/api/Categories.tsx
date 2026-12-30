/**
 * The main categories (Road, Bus, Metro, Suburban train; Uncategorised last) and their subcategories, read once from GET /api/taxonomy, and the filter every page shares.
 * The choice lives in the address (#/incidents?cat=general,waterlogging), so it survives a refresh and can be shared.
 */
import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';

import { useDay } from './Day';

export interface SubCategory {
  id: string;
  main: string;
  label: string;
  label_ta: string;
  severity: number;
  authority: string;
  group: string;
  icon: string;
  old: string;
  hidden?: boolean;
}
export interface MainCategory {
  id: string;
  label: string;
  label_ta: string;
  icon: string;
  hidden?: boolean;
  subs: SubCategory[];
}
interface Taxonomy {
  mains: MainCategory[];
  icons: Record<string, { label: string; svg: string }>;
  from_old: Record<string, string>;
}
/** anything that can be filtered: an incident, or a point on the 3D map */
export interface Categorised {
  main?: string | null;
  sub?: string | null;
  kind?: string;
}

export const NOWHERE = 'uncategorised';
/** bus, metro and train problems sit on a line or route; all others at a place */
export const isTransit = (main?: string | null) => main === 'mtc_bus' || main === 'metro' || main === 'suburban';

/** One fixed colour for each main category, on the tabs, the pins, the table and the charts. None of them is a severity colour (green, amber, orange, red) */
const COLOURS: Record<string, string> = { general: '#3D4A5C', mtc_bus: '#0B7285', metro: '#1D6FE0', suburban: '#7B3FB3', [NOWHERE]: '#7A8594' };
const SPARE = ['#A3326E', '#6B5B1E', '#2B5D8A'];          // categories that staff added, in their order
export const mainColour = (main?: string | null) => COLOURS[main ?? ''] ?? SPARE[Math.max(0, TAX.mains.filter((m) => !COLOURS[m.id]).findIndex((m) => m.id === main)) % SPARE.length];
/** the new category bar is shown only with look=new in the address, until it is approved */
export const newLook = () => new URLSearchParams(window.location.hash.split('?')[1] ?? '').get('look') === 'new';

let TAX: Taxonomy = { mains: [], icons: {}, from_old: {} };
let SUBS: Record<string, SubCategory> = {};
let MAINS: Record<string, MainCategory> = {};

/** a subcategory by its ID, or by an old category name */
const find = (id?: string | null): SubCategory | undefined => (id ? SUBS[id] ?? SUBS[TAX.from_old[id]] : undefined);
const plain = (id?: string | null) => (id ?? '').replace(/_/g, ' ').replace(/^./, (c) => c.toUpperCase());

export const mainOf = (id?: string | null): string | null => find(id)?.main ?? null;
/** "Road › Waterlogging" */
export const pairLabel = (id?: string | null) => {
  const s = find(id);
  return s ? (s.main === NOWHERE ? s.label : `${MAINS[s.main].label} › ${s.label}`) : plain(id);
};
/** "Waterlogging", or "Bus: Breakdown": road problems need no prefix */
export const shortLabel = (id?: string | null) => {
  const s = find(id);
  return s ? (s.main === 'general' || s.main === NOWHERE ? s.label : `${MAINS[s.main].label}: ${s.label}`) : plain(id);
};
export const iconOf = (id?: string | null) => {
  const key = find(id)?.icon ?? 'accident';
  return { key, label: TAX.icons[key]?.label ?? '', svg: TAX.icons[key]?.svg ?? '' };
};

const params = () => new URLSearchParams(window.location.hash.split('?')[1] ?? '');
const readPicked = () => params().get('cat')?.split(',').filter(Boolean) ?? [];
/** what the address keeps when moving to another page: the filter and the switches */
export const filterQuery = () => {
  const p = params().toString().replace(/%2C/g, ',');
  return p ? `?${p}` : '';
};
/** change one setting in the address and leave the others alone; '' removes it */
export const setParam = (key: string, value: string) => {
  const p = params();
  if (value) p.set(key, value);
  else p.delete(key);
  const q = p.toString().replace(/%2C/g, ',');
  window.location.hash = (window.location.hash.split('?')[0] || '#/overview') + (q ? `?${q}` : '');
};

interface Filter {
  ready: boolean;
  mains: MainCategory[];
  /** read the list again after staff changed it */
  reload: () => void;
  picked: string[];
  toggle: (id: string) => void;
  /** one main category, or one of its kinds, and nothing else */
  choose: (main: string, sub?: string) => void;
  setLong: (on: boolean) => void;
  icons: Taxonomy['icons'];
  /** a page whose counts differ from the list's brings its own items for the category bar */
  barItems: Categorised[] | null;
  setBarItems: (items: Categorised[] | null) => void;
  clear: () => void;
  /** railway records of long-distance trains are shown too */
  long: boolean;
  match: (x: Categorised) => boolean;
  /** "&subs=a,b" for the API, or '' when everything is shown */
  query: string;
}
const Ctx = createContext<Filter | null>(null);
export const useCategories = () => {
  const v = useContext(Ctx);
  if (!v) throw new Error('useCategories must be used inside <CategoryProvider>');
  return v;
};

export const CategoryProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [ready, setReady] = useState(false);
  const [loaded, setLoaded] = useState(0);
  const [version, setVersion] = useState(0);
  const reload = useCallback(() => setVersion((v) => v + 1), []);
  const [raw, setRaw] = useState<string>(() => readPicked().join(','));
  const [long, setLong] = useState(() => params().get('long') === '1');

  useEffect(() => {
    let timer = 0;
    let off = false;
    const load = () =>
      fetch('/api/taxonomy')
        .then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))))
        .then((t: Taxonomy) => {
          if (off) return;
          TAX = t;
          MAINS = Object.fromEntries(t.mains.map((m) => [m.id, m]));
          SUBS = Object.fromEntries(t.mains.flatMap((m) => m.subs).map((s) => [s.id, s]));
          setReady(true);
          setLoaded((n) => n + 1);
        })
        .catch(() => {
          if (!off) timer = window.setTimeout(load, 5000);
        });
    load();
    const on = () => {
      setRaw(readPicked().join(','));
      setLong(params().get('long') === '1');
    };
    window.addEventListener('hashchange', on);
    return () => {
      off = true;
      clearTimeout(timer);
      window.removeEventListener('hashchange', on);
    };
  }, [version]);

  // IDs that are not on the list (a mistyped address) are ignored
  const picked = useMemo(() => raw.split(',').filter((id) => MAINS[id] || SUBS[id]), [raw, loaded]);
  const write = useCallback((ids: string[]) => setParam('cat', ids.join(',')), []);
  const clear = useCallback(() => write([]), [write]);
  const choose = useCallback((main: string, sub?: string) => write(sub ? [main, sub] : [main]), [write]);
  const [barItems, setBarItems] = useState<Categorised[] | null>(null);
  const toggle = useCallback(
    (id: string) => {
      const on = picked.includes(id);
      if (MAINS[id]) write(on ? picked.filter((p) => p !== id && SUBS[p]?.main !== id) : [...picked, id]);
      else if (on) write(picked.filter((p) => p !== id));
      else write([...new Set([...picked, SUBS[id].main, id])]);
    },
    [picked, write],
  );

  // a main category with no subcategory chosen means all of it
  const subs = useMemo(() => {
    if (!picked.length) return null;
    const mains = new Set(picked.map((p) => (MAINS[p] ? p : SUBS[p].main)));
    return new Set([...mains].flatMap((m) => {
      const chosen = MAINS[m].subs.filter((s) => picked.includes(s.id));
      return (chosen.length ? chosen : MAINS[m].subs).map((s) => s.id);
    }));
  }, [picked]);
  const match = useCallback((x: Categorised) => !subs || (!!x.sub && subs.has(x.sub)), [subs]);

  const value = useMemo<Filter>(
    () => ({ ready, mains: TAX.mains, reload, picked, toggle, choose, clear, long, setLong: (on) => setParam('long', on ? '1' : ''), icons: TAX.icons, barItems, setBarItems, match, query: subs ? `&subs=${[...subs].join(',')}` : '' }),
    [ready, loaded, reload, choose, barItems, picked, toggle, clear, long, match, subs],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
};

/** All and the four main categories with counts; the subcategories of each chosen one below. `items` is the unfiltered list.
    `compact` (over a map): each row of subcategories is one line that scrolls sideways, so it does not cover the map. */
export const CategoryFilter: React.FC<{ items: Categorised[]; className?: string; compact?: boolean }> = ({ items, className = '', compact = false }) => {
  const { mains, picked, toggle, clear, long } = useCategories();
  const { unknown } = useDay();
  // a count of nothing is only written as 0 when the sources behind it were read
  const count = (n: number, main?: string, short = false) => (n || !unknown(main) ? n : short ? '–' : `· ${unknown(main)}`);
  // both kinds count in the totals; this says how many of each
  const split = (list: Categorised[]) => {
    const n = list.filter((x) => x.kind === 'service_issue').length;
    return `${list.length - n} incident${list.length - n === 1 ? '' : 's'}, ${n} service complaint${n === 1 ? '' : 's'}`;
  };
  const pill = (on: boolean) =>
    `px-2 py-0.5 text-xs rounded-sm font-medium transition-colors ${on ? 'bg-[#FFC20E] text-[#14181F]' : 'bg-[#E8ECF1] text-[#5A6472] hover:text-[#14181F]'}`;
  if (newLook()) return null;                                // the bar above the page takes its place
  const open = mains.filter((m) => picked.includes(m.id) || m.subs.some((s) => picked.includes(s.id)));
  // Uncategorised and hidden categories take room only when something is in them
  const shown = mains.filter((m) => (m.id !== NOWHERE && !m.hidden) || open.includes(m) || items.some((x) => x.main === m.id));
  return (
    <div className={`space-y-1.5 ${className}`} role="group" aria-label="Filter by category">
      <div className="flex flex-wrap items-center gap-1">
        <button onClick={clear} aria-pressed={!picked.length} title={split(items)} className={pill(!picked.length)}>
          All {count(items.length)}
        </button>
        {shown.map((m) => (
          <button key={m.id} onClick={() => toggle(m.id)} aria-pressed={open.includes(m)} title={split(items.filter((x) => x.main === m.id))} className={pill(open.includes(m))}>
            {m.label} {count(items.filter((x) => x.main === m.id).length, m.id)}
          </button>
        ))}
        <label className="flex items-center gap-1 text-xs text-[#5A6472] ml-1" title="Railway records of long-distance trains, via RailRadar. They are not part of the counts.">
          <input type="checkbox" checked={long} onChange={(e) => setParam('long', e.target.checked ? '1' : '')} />
          Long-distance trains
        </label>
      </div>
      {open.filter((m) => m.id !== NOWHERE).map((m) => (
        <div key={m.id} className={`flex items-center gap-1 ${compact ? 'overflow-x-auto whitespace-nowrap pb-1' : 'flex-wrap'}`} role="group" aria-label={m.label}>
          <span className="text-[11px] text-[#5A6472] mr-0.5 shrink-0">{m.label} ›</span>
          {m.subs.filter((s) => !s.hidden || items.some((x) => x.sub === s.id)).map((s) => (
            <button key={s.id} onClick={() => toggle(s.id)} aria-pressed={picked.includes(s.id)} className={`${pill(picked.includes(s.id))} shrink-0`}>
              {s.label} {count(items.filter((x) => x.sub === s.id).length, m.id, true)}
            </button>
          ))}
          <span className="text-[11px] text-[#5A6472] ml-1 shrink-0">{split(items.filter((x) => x.main === m.id))}</span>
        </div>
      ))}
    </div>
  );
};
