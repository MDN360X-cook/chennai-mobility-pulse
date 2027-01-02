import React, { useEffect, useRef, useState } from 'react';
import { CalendarDays, ChevronLeft, ChevronRight } from 'lucide-react';
import { Cycle, DayRecord, dmy, shift, useDay } from '../../api/Day';
import { fmtTime } from '../../api/adapter';

const btn = 'border border-[#DDE2E8] bg-[#FFFFFF] text-[#14181F] hover:bg-[#F3F5F8] transition-colors disabled:opacity-40 disabled:hover:bg-[#FFFFFF]';

/** What kind of record this date has, in words. */
const describe = (r: DayRecord | null, isToday: boolean) => {
  if (isToday) return `Partial: not final until ${r ? when(r.publish_at) : 'tomorrow 9 AM'}${r?.fetched ? '' : '. Not synced yet, so it shows problems that continue from earlier days'}`;
  if (!r || (!r.recorded && r.phase !== 'preparing' && r.phase !== 'late')) return 'Not recorded';
  if (r.phase === 'preparing') return `Being prepared, published at ${when(r.publish_at)}`;
  if (r.phase === 'late') return 'Not published yet: the morning fetch is not done';
  if (r.phase === 'published') return `Published, ${r.waiting} post${r.waiting === 1 ? '' : 's'} still to be read`;
  return r.rebuilt ? 'Rebuilt from saved reports' : 'Published';
};
const day = (d: Date) => new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Kolkata' }).format(d);
/** "9 AM", "tomorrow 9 AM" or "9 AM on 31/12/2026" */
const when = (iso: string) => {
  const t = new Date(iso);
  const hour = t.toLocaleTimeString('en-US', { hour: 'numeric', ...(t.getMinutes() % 30 ? { minute: '2-digit' } : {}), hour12: true, timeZone: 'Asia/Kolkata' });
  const d = day(t), now = day(new Date());
  return d === now ? hour : d === shift(now, 1) ? `tomorrow ${hour}` : `${hour} on ${dmy(d)}`;
};
/** Beside the last published day, while the next one is on its way. */
const next = (c: Cycle) =>
  c.late
    ? `The report of ${dmy(c.preparing ?? '')} is not ready: the morning fetch is not done`
    : `Next update at ${new Date(c.next_update).toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit', hour12: true, timeZone: 'Asia/Kolkata' })}`;

const Calendar: React.FC<{ onClose: () => void }> = ({ onClose }) => {
  const { date, today, days, setDate } = useDay();
  const [month, setMonth] = useState(date.slice(0, 7));
  const have = new Map(days.map((d) => [d.date, d]));
  const first = `${month}-01`;
  const lead = (new Date(first + 'T00:00:00Z').getUTCDay() + 6) % 7;                   // Monday first
  const count = new Date(Date.UTC(+month.slice(0, 4), +month.slice(5), 0)).getUTCDate();
  const cells = [...Array(lead).fill(''), ...Array.from({ length: count }, (_, i) => shift(first, i))];
  return (
    <div role="dialog" aria-label="Choose a date" className="absolute left-0 top-full mt-1 w-64 bg-[#FFFFFF] border border-[#DDE2E8] shadow-lg p-3 z-[1100] text-xs">
      <div className="flex items-center justify-between mb-2">
        <button onClick={() => setMonth(shift(first, -1).slice(0, 7))} aria-label="Previous month" className={`p-1 ${btn}`}><ChevronLeft className="w-3.5 h-3.5" /></button>
        <span className="font-semibold text-[#14181F]">{new Date(first + 'T00:00:00Z').toLocaleDateString('en-IN', { month: 'long', year: 'numeric', timeZone: 'UTC' })}</span>
        <button onClick={() => setMonth(shift(first, count).slice(0, 7))} disabled={month >= today.slice(0, 7)} aria-label="Next month" className={`p-1 ${btn}`}><ChevronRight className="w-3.5 h-3.5" /></button>
      </div>
      <div className="grid grid-cols-7 gap-0.5 text-center">
        {['Mo', 'Tu', 'We', 'Th', 'Fr', 'Sa', 'Su'].map((d) => <span key={d} className="text-[10px] text-[#5A6472] py-0.5">{d}</span>)}
        {cells.map((d, i) => {
          if (!d) return <span key={i} />;
          const r = have.get(d);
          const known = !!r?.recorded;
          return (
            <button
              key={d}
              disabled={d > today}
              aria-current={d === date ? 'date' : undefined}
              aria-label={`${dmy(d)}, ${known ? `${r.total} in the record` : 'not recorded'}`}
              title={known ? `${r.total} in the record` : 'Not recorded'}
              onClick={() => { setDate(d); onClose(); }}
              className={`relative h-8 rounded-sm disabled:opacity-30 ${d === date ? 'bg-[#FFC20E] font-semibold text-[#14181F]' : known ? 'text-[#14181F] font-medium hover:bg-[#F3F5F8]' : 'text-[#5A6472] hover:bg-[#F3F5F8]'}`}
            >
              {+d.slice(8)}
              {known && <span className="absolute left-1/2 -translate-x-1/2 bottom-0.5 w-1 h-1 rounded-full bg-[#14181F]" />}
            </button>
          );
        })}
      </div>
      <p className="mt-2 pt-2 border-t border-[#DDE2E8] text-[11px] text-[#5A6472]">A dot marks a date with a record.</p>
    </div>
  );
};

/** Previous day, the date (opens a calendar), next day and Today. Every page shows the chosen date. */
export const DateBar: React.FC = () => {
  const { date, today, cycle, isToday, record, setDate } = useDay();
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const away = (e: MouseEvent) => !box.current?.contains(e.target as Node) && setOpen(false);
    const esc = (e: KeyboardEvent) => e.key === 'Escape' && setOpen(false);
    document.addEventListener('mousedown', away);
    document.addEventListener('keydown', esc);
    return () => {
      document.removeEventListener('mousedown', away);
      document.removeEventListener('keydown', esc);
    };
  }, [open]);

  const read = record?.sources.filter((s) => s.state !== 'failed').map((s) => s.name) ?? [];
  const failed = record?.failed ?? [];
  return (
    <div className="no-print bg-[#FFFFFF] border-b border-[#DDE2E8] px-3 sm:px-5 py-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs shrink-0 relative z-[505]" aria-label="Date shown">
      <div className="flex items-center gap-1 relative" ref={box}>
        <button onClick={() => setDate(shift(date, -1))} aria-label="Previous day" title="Previous day" className={`p-1.5 ${btn}`}><ChevronLeft className="w-4 h-4" /></button>
        <button onClick={() => setOpen((v) => !v)} aria-expanded={open} aria-haspopup="dialog" title="Choose a date" className={`px-2.5 py-1.5 font-semibold flex items-center gap-1.5 ${btn}`}>
          <CalendarDays className="w-3.5 h-3.5 text-[#5A6472]" /> {dmy(date)}
        </button>
        <button onClick={() => setDate(shift(date, 1))} disabled={isToday} aria-label="Next day" title="Next day" className={`p-1.5 ${btn}`}><ChevronRight className="w-4 h-4" /></button>
        <button onClick={() => setDate(today)} aria-pressed={isToday} className={`px-2.5 py-1.5 border font-medium transition-colors ${isToday ? 'bg-[#FFC20E] text-[#14181F] border-[#FFC20E]' : btn}`}>Today</button>
        {open && <Calendar onClose={() => setOpen(false)} />}
      </div>
      <span
        className="text-[#5A6472] min-w-0"
        title={[read.length ? `Read: ${read.join(', ')}` : 'Which sources were read is not recorded', record?.closed_at ? `Closed ${fmtTime(record.closed_at)}` : ''].filter(Boolean).join('. ')}
      >
        <strong className="text-[#14181F] font-semibold">{describe(record, isToday)}</strong>
        {cycle?.preparing && date === cycle.published && <strong className="text-[#14181F] font-semibold"> · {next(cycle)}</strong>}
        {read.length > 0 && ` · ${read.length} source${read.length === 1 ? '' : 's'} read`}
        {failed.length > 0 && <span className="text-[#C77700]"> · Could not be read: {failed.join(', ')}</span>}
        {cycle?.stuck && <strong role="alert" className="text-[#D12B1F] font-semibold"> · Reading has stopped: {cycle.stuck.waiting} post{cycle.stuck.waiting === 1 ? '' : 's'} waiting, none read for {cycle.stuck.minutes < 120 ? `${cycle.stuck.minutes} minutes` : `${Math.floor(cycle.stuck.minutes / 60)} hours`}. Restart the server.</strong>}
      </span>
    </div>
  );
};
