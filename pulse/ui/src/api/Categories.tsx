/**
 * The four main categories and their subcategories, read once from GET /api/taxonomy, and the filter every page shares.
 * The choice lives in the address (#/incidents?cat=general,waterlogging), so it survives a refresh and can be shared.
 */
import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';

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
}
export interface MainCategory {
  id: string;
  label: string;
  label_ta: string;
  icon: string;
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
}

let TAX: Taxonomy = { mains: [], icons: {}, from_old: {} };
let SUBS: Record<string, SubCategory> = {};
let MAINS: Record<string, MainCategory> = {};

/** a subcategory by its ID, or by an old category name */
const find = (id?: string | null): SubCategory | undefined => (id ? SUBS[id] ?? SUBS[TAX.from_old[id]] : undefined);
const plain = (id?: string | null) => (id ?? '').replace(/_/g, ' ').replace(/^./, (c) => c.toUpperCase());

export const mainOf = (id?: string | null): string | null => find(id)?.main ?? null;
/** "General Issues › Waterlogging" */
export const pairLabel = (id?: string | null) => {
  const s = find(id);
  return s ? `${MAINS[s.main].label} › ${s.label}` : plain(id);
};
/** "Waterlogging", or "MTC Bus: Breakdown": general problems need no prefix */
export const shortLabel = (id?: string | null) => {
  const s = find(id);
  return s ? (s.main === 'general' ? s.label : `${MAINS[s.main].label}: ${s.label}`) : plain(id);
};
export const iconOf = (id?: string | null) => {
  const key = find(id)?.icon ?? 'accident';
  return { key, label: TAX.icons[key]?.label ?? '', svg: TAX.icons[key]?.svg ?? '' };
};

const readPicked = () => new URLSearchParams(window.location.hash.split('?')[1] ?? '').get('cat')?.split(',').filter(Boolean) ?? [];
/** the filter part of the address, to be kept when moving to another page */
export const filterQuery = () => {
  const p = readPicked();
  return p.length ? `?cat=${p.join(',')}` : '';
};

interface Filter {
  ready: boolean;
  mains: MainCategory[];
  picked: string[];
  toggle: (id: string) => void;
  clear: () => void;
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
  const [raw, setRaw] = useState<string>(() => readPicked().join(','));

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
        })
        .catch(() => {
          if (!off) timer = window.setTimeout(load, 5000);
        });
    load();
    const on = () => setRaw(readPicked().join(','));
    window.addEventListener('hashchange', on);
    return () => {
      off = true;
      clearTimeout(timer);
      window.removeEventListener('hashchange', on);
    };
  }, []);

  // IDs that are not on the list (a mistyped address) are ignored
  const picked = useMemo(() => raw.split(',').filter((id) => MAINS[id] || SUBS[id]), [raw, ready]);
  const write = useCallback((ids: string[]) => {
    const path = window.location.hash.split('?')[0] || '#/overview';
    window.location.hash = ids.length ? `${path}?cat=${ids.join(',')}` : path;
  }, []);
  const clear = useCallback(() => write([]), [write]);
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
    () => ({ ready, mains: TAX.mains, picked, toggle, clear, match, query: subs ? `&subs=${[...subs].join(',')}` : '' }),
    [ready, picked, toggle, clear, match, subs],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
};

/** All and the four main categories with counts; the subcategories of each chosen one below. `items` is the unfiltered list.
    `compact` (over a map): each row of subcategories is one line that scrolls sideways, so it does not cover the map. */
export const CategoryFilter: React.FC<{ items: Categorised[]; className?: string; compact?: boolean }> = ({ items, className = '', compact = false }) => {
  const { mains, picked, toggle, clear } = useCategories();
  const pill = (on: boolean) =>
    `px-2 py-0.5 text-xs rounded-sm font-medium transition-colors ${on ? 'bg-[#FFC20E] text-[#14181F]' : 'bg-[#E8ECF1] text-[#5A6472] hover:text-[#14181F]'}`;
  const open = mains.filter((m) => picked.includes(m.id) || m.subs.some((s) => picked.includes(s.id)));
  return (
    <div className={`space-y-1.5 ${className}`} role="group" aria-label="Filter by category">
      <div className="flex flex-wrap items-center gap-1">
        <button onClick={clear} aria-pressed={!picked.length} className={pill(!picked.length)}>
          All {items.length}
        </button>
        {mains.map((m) => (
          <button key={m.id} onClick={() => toggle(m.id)} aria-pressed={open.includes(m)} className={pill(open.includes(m))}>
            {m.label} {items.filter((x) => x.main === m.id).length}
          </button>
        ))}
      </div>
      {open.map((m) => (
        <div key={m.id} className={`flex items-center gap-1 ${compact ? 'overflow-x-auto whitespace-nowrap pb-1' : 'flex-wrap'}`} role="group" aria-label={m.label}>
          <span className="text-[11px] text-[#5A6472] mr-0.5 shrink-0">{m.label} ›</span>
          {m.subs.map((s) => (
            <button key={s.id} onClick={() => toggle(s.id)} aria-pressed={picked.includes(s.id)} className={`${pill(picked.includes(s.id))} shrink-0`}>
              {s.label} {items.filter((x) => x.sub === s.id).length}
            </button>
          ))}
        </div>
      ))}
    </div>
  );
};
