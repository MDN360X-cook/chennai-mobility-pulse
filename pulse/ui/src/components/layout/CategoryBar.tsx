import React, { useEffect, useState } from 'react';
import { X } from 'lucide-react';
import { Categorised, MainCategory, NOWHERE, iconOf, mainColour, softColour, useCategories } from '../../api/Categories';
import { useDay } from '../../api/Day';

const TOP = 6;
const Icon: React.FC<{ svg: string; size: number }> = ({ svg, size }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" dangerouslySetInnerHTML={{ __html: svg }} />
);

/** Which problems the page shows: one row of large tabs, the same on every page that lists problems. The kinds of a category appear only after it is
    chosen, as smaller plain chips. The choice is in the address, so it stays when the page or the date changes. */
export const CategoryBar: React.FC<{ items: Categorised[]; big?: boolean }> = ({ items: ofPage, big = false }) => {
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

  const tabs = [
    { id: '', label: 'All', n: count(items.length), bg: 'var(--brand-tint)', fg: 'var(--brand-ink)', on: !main, go: clear,
      svg: '<rect x="4" y="4" width="6" height="6" rx="1.5"/><rect x="14" y="4" width="6" height="6" rx="1.5"/><rect x="4" y="14" width="6" height="6" rx="1.5"/><rect x="14" y="14" width="6" height="6" rx="1.5"/>' },
    ...shown.map((m) => ({ id: m.id, label: m.label, n: count(of(m.id), m.id), bg: softColour(m.id)[0], fg: softColour(m.id)[1], svg: icons[m.icon]?.svg ?? '', on: m === main, go: () => (m === main ? clear() : choose(m.id)) })),
  ];
  return (
    <div role="group" aria-label="Filter by category" className={`no-print shrink-0 space-y-3 ${big ? 'card p-4 lg:px-6' : 'px-4 lg:px-6 pb-3'}`}>
      <div className={`no-bar flex items-stretch overflow-x-auto ${big ? 'gap-1 sm:gap-6 justify-between sm:justify-start pt-1.5' : 'gap-2 -mx-4 px-4 py-1 -my-1 lg:-mx-6 lg:px-6'}`}>
        {tabs.map((t) => big ? (
          <button key={t.id} onClick={t.go} aria-pressed={t.on} className="group flex flex-col items-center gap-1.5 shrink-0 w-[62px] sm:w-[84px] text-xs">
            <span className="relative flex items-center justify-center w-12 h-12 sm:w-14 sm:h-14 rounded-full transition-transform group-hover:scale-105"
              style={{ background: t.bg, color: t.fg, boxShadow: t.on ? '0 0 0 3px #fff, 0 0 0 5px var(--brand-ink)' : undefined }}>
              <Icon svg={t.svg} size={24} />
              <span className="absolute -top-1 -right-1 min-w-[20px] h-5 px-1 rounded-full bg-[#FFFFFF] soft text-[11px] font-bold text-[#14181F] flex items-center justify-center">{t.n}</span>
            </span>
            <span className={`text-center leading-tight ${t.on ? 'font-bold text-[#14181F]' : 'font-medium text-[#5A6472]'}`}>{t.label}</span>
          </button>
        ) : (
          <button key={t.id} onClick={t.go} aria-pressed={t.on} className={`flex items-center gap-2 h-10 pl-1.5 pr-3.5 rounded-full soft text-[13px] font-semibold shrink-0 whitespace-nowrap transition-colors ${t.on ? 'bg-[#14181F] text-white' : 'bg-[#FFFFFF] text-[#14181F] hover:bg-[#F5F5F7]'}`}>
            <span className="flex items-center justify-center w-7 h-7 rounded-full" style={{ background: t.bg, color: t.fg }}><Icon svg={t.svg} size={16} /></span>
            {t.label} <span className={t.on ? 'text-white/70' : 'text-[#5A6472]'}>{t.n}</span>
          </button>
        ))}
        {(main?.id === 'suburban' || long) && <label className="flex items-center gap-1.5 text-xs text-[#5A6472] shrink-0 whitespace-nowrap pl-1.5" title="Railway records of long-distance trains, via RailRadar. They are not part of the counts.">
          <input type="checkbox" checked={long} onChange={(e) => setLong(e.target.checked)} /> Long-distance trains
        </label>}
      </div>
      {main && (
        <div className="flex flex-wrap items-center gap-1.5 text-xs">
          <span className="flex items-center gap-1 font-semibold text-[#14181F] mr-1.5">
            {main.label}{sub && sub.id !== NOWHERE ? ` › ${sub.label}` : ''}
            <button onClick={() => (sub ? choose(main.id) : clear())} aria-label={sub ? `Clear ${sub.label}` : `Clear ${main.label}`} title="Clear" className="p-0.5 rounded-sm text-[#5A6472] hover:text-[#14181F] hover:bg-[#EFEFF3]"><X className="w-3.5 h-3.5" /></button>
          </span>
          {main.id !== NOWHERE && (
            <>
              {chips.map((s) => (
                <button key={s.id} onClick={() => choose(main.id, s.id === sub?.id ? undefined : s.id)} aria-pressed={s.id === sub?.id}
                  className={`px-2 py-0.5 rounded-full border ${s.id === sub?.id ? 'border-[#14181F] bg-[#14181F] text-white' : 'border-[#EBEBF0] bg-[#FFFFFF] text-[#5A6472] hover:text-[#14181F] hover:border-[#5A6472]'}`}>
                  {s.label} {count(s.n, main.id)}
                </button>
              ))}
              {!chips.length && <span className="text-[#5A6472]">{find ? 'Nothing with that name' : 'Nothing in this category'}</span>}
              {used.length > TOP && !empty && <button onClick={() => setMore(!more)} className="underline text-[#14181F] px-1">{more ? 'Less' : `More (${used.length - TOP})`}</button>}
              {used.length < subs.filter((s) => !s.hidden).length && <label className="flex items-center gap-1 text-[#5A6472] ml-1"><input type="checkbox" checked={empty} onChange={(e) => { setEmpty(e.target.checked); setFind(''); }} /> Show empty</label>}
              {open && <input type="search" value={find} onChange={(e) => setFind(e.target.value)} placeholder="Find a kind of problem" className="border border-[#EBEBF0] rounded-sm px-2 py-0.5 w-44 bg-white" />}
            </>
          )}
        </div>
      )}
    </div>
  );
};

/** A small mark in the category's colour, with its icon, for tables and lists */
export const CategoryMark: React.FC<{ sub?: string | null; main?: string | null }> = ({ sub, main }) => (
  <span className="inline-flex items-center justify-center w-4 h-4 rounded-[3px] text-white shrink-0 align-[-3px] mr-1" style={{ background: mainColour(main) }}><Icon svg={iconOf(sub).svg} size={11} /></span>
);
