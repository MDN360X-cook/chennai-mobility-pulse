import React, { useEffect, useState } from 'react';
import { X } from 'lucide-react';
import { Categorised, MainCategory, NOWHERE, iconOf, mainColour, useCategories } from '../../api/Categories';
import { useDay } from '../../api/Day';

const TOP = 6;
const Icon: React.FC<{ svg: string; size: number }> = ({ svg, size }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" dangerouslySetInnerHTML={{ __html: svg }} />
);

/** Which problems the page shows: one row of large tabs, the same on every page that lists problems. The kinds of a category appear only after it is
    chosen, as smaller plain chips. The choice is in the address, so it stays when the page or the date changes. */
export const CategoryBar: React.FC<{ items: Categorised[] }> = ({ items: ofPage }) => {
  const { mains, icons, picked, choose, clear, long, setLong, barItems } = useCategories();
  const { unknown } = useDay();
  const items = barItems ?? ofPage;                          // the 3D map covers more days than the list, so it brings its own
  const main: MainCategory | undefined = mains.find((m) => picked.includes(m.id) || m.subs.some((s) => picked.includes(s.id)));
  const sub = main?.subs.find((s) => picked.includes(s.id));
  const [more, setMore] = useState(false);
  const [empty, setEmpty] = useState(false);
  const [find, setFind] = useState('');
  useEffect(() => { setMore(false); setEmpty(false); setFind(''); }, [main?.id]);

  const of = (id: string) => items.filter((x) => x.main === id).length;
  // a zero is written only when the sources behind it were read
  const count = (n: number, id?: string) => (n || !unknown(id) ? String(n) : '–');
  const shown = mains.filter((m) => (m.id !== NOWHERE && !m.hidden) || m === main || of(m.id) > 0);
  const subs = (main?.subs ?? []).map((s) => ({ ...s, n: items.filter((x) => x.sub === s.id).length }));
  const used = subs.filter((s) => s.n > 0 || s === sub || s.id === sub?.id).sort((a, b) => b.n - a.n);
  const open = more || empty;
  const listed = (empty ? [...used, ...subs.filter((s) => !s.n && s.id !== sub?.id && !s.hidden)] : used).filter((s) => !find || `${s.label} ${s.label_ta}`.toLowerCase().includes(find.toLowerCase()));
  const chips = open ? listed : listed.filter((s, i) => i < TOP || s.id === sub?.id);

  const tab = 'flex items-center gap-1.5 sm:gap-2 px-2 sm:px-3 py-2 text-[13px] sm:text-sm font-semibold border rounded-sm transition-colors min-w-0';
  return (
    <div role="group" aria-label="Filter by category" className="no-print shrink-0 px-4 lg:px-5 py-2 bg-[#FFFFFF] border-b border-[#DDE2E8] space-y-2">
      <div className="grid grid-cols-2 sm:flex sm:flex-wrap items-stretch gap-1.5">
        <button onClick={clear} aria-pressed={!main} className={`${tab} col-span-2 justify-center sm:justify-start ${!main ? 'bg-[#FFF6D1] border-[#FFC20E] text-[#14181F]' : 'bg-[#FFFFFF] border-[#DDE2E8] text-[#5A6472] hover:bg-[#F3F5F8]'}`}>
          All <span className="font-bold">{count(items.length)}</span>
        </button>
        {shown.map((m) => {
          const on = m === main;
          const c = mainColour(m.id);
          return (
            <button key={m.id} onClick={() => (on ? clear() : choose(m.id))} aria-pressed={on} style={on ? { background: c, borderColor: c } : { borderColor: '#DDE2E8', boxShadow: `inset 0 -3px 0 ${c}` }}
              className={`${tab} ${on ? 'text-white' : 'bg-[#FFFFFF] text-[#14181F] hover:bg-[#F3F5F8]'}`}>
              <span style={on ? undefined : { color: c }} className="shrink-0"><Icon svg={icons[m.icon]?.svg ?? ''} size={18} /></span>
              <span className="text-left leading-tight">{m.label}</span>
              <span className="font-bold ml-auto sm:ml-0">{count(of(m.id), m.id)}</span>
            </button>
          );
        })}
        <label className="col-span-2 flex items-center gap-1.5 text-xs text-[#5A6472] sm:ml-auto" title="Railway records of long-distance trains, via RailRadar. They are not part of the counts.">
          <input type="checkbox" checked={long} onChange={(e) => setLong(e.target.checked)} /> Long-distance trains
        </label>
      </div>
      {main && (
        <div className="flex flex-wrap items-center gap-1.5 text-xs">
          <span className="flex items-center gap-1 font-semibold text-[#14181F] mr-1.5">
            {main.label}{sub && sub.id !== NOWHERE ? ` › ${sub.label}` : ''}
            <button onClick={() => (sub ? choose(main.id) : clear())} aria-label={sub ? `Clear ${sub.label}` : `Clear ${main.label}`} title="Clear" className="p-0.5 rounded-sm text-[#5A6472] hover:text-[#14181F] hover:bg-[#E8ECF1]"><X className="w-3.5 h-3.5" /></button>
          </span>
          {main.id !== NOWHERE && (
            <>
              {chips.map((s) => (
                <button key={s.id} onClick={() => choose(main.id, s.id === sub?.id ? undefined : s.id)} aria-pressed={s.id === sub?.id}
                  className={`px-2 py-0.5 rounded-full border ${s.id === sub?.id ? 'border-[#14181F] bg-[#14181F] text-white' : 'border-[#DDE2E8] bg-[#FFFFFF] text-[#5A6472] hover:text-[#14181F] hover:border-[#5A6472]'}`}>
                  {s.label} {count(s.n, main.id)}
                </button>
              ))}
              {!chips.length && <span className="text-[#5A6472]">{find ? 'Nothing with that name' : 'Nothing in this category'}</span>}
              {used.length > TOP && !empty && <button onClick={() => setMore(!more)} className="underline text-[#14181F] px-1">{more ? 'Less' : `More (${used.length - TOP})`}</button>}
              {used.length < subs.filter((s) => !s.hidden).length && <label className="flex items-center gap-1 text-[#5A6472] ml-1"><input type="checkbox" checked={empty} onChange={(e) => { setEmpty(e.target.checked); setFind(''); }} /> Show empty</label>}
              {open && <input type="search" value={find} onChange={(e) => setFind(e.target.value)} placeholder="Find a kind of problem" className="border border-[#DDE2E8] rounded-sm px-2 py-0.5 w-44 bg-white" />}
            </>
          )}
        </div>
      )}
    </div>
  );
};

/** A small mark in the category's colour, with its icon, for tables and lists */
export const CategoryMark: React.FC<{ sub?: string | null; main?: string | null }> = ({ sub, main }) => (
  <span className="inline-flex items-center justify-center w-4 h-4 rounded-sm text-white shrink-0 align-[-3px] mr-1" style={{ background: mainColour(main) }}><Icon svg={iconOf(sub).svg} size={11} /></span>
);
