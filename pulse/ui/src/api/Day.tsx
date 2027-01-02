import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import { setParam } from './Categories';

/** The date being looked at. It lives in the address as &date=2026-12-29; without it the page shows the last published day.
    A day runs from 6 AM to 6 AM and is published at 9 AM; today is a partial report until then. */
export interface DaySource {
  job: string;
  name: string;
  state: 'ok' | 'partly' | 'failed';
  at: string | null;
}
export interface DayRecord {
  date: string;
  state: 'open' | 'final' | 'none';
  is_today: boolean;
  recorded: boolean;
  /** it is known which sources were read for this date */
  fetched: boolean;
  /** made from saved reports, for a date before daily records existed */
  rebuilt: boolean;
  closed_at: string | null;
  /** partial = being filled now; preparing = published at the next 9 AM; late = the morning fetch is not done; published = some posts still to be read */
  phase: 'partial' | 'preparing' | 'late' | 'published' | 'final' | 'none';
  publish_at: string;
  /** posts of this date that are fetched but not read yet */
  waiting: number;
  /** total is null when it is not known: the sources behind that category were not read */
  totals: Record<string, { incidents: number; complaints: number; total: number | null }>;
  total: number;
  sources: DaySource[];
  failed: string[];
}

/** where the daily cycle stands */
export interface Cycle {
  published: string | null;
  /** the hour at which a day begins */
  day_start: number;
  /** yesterday, while its report is not published yet */
  preparing: string | null;
  next_update: string;
  /** the publish hour has passed and the morning fetch is not done */
  late: boolean;
  waiting: number;
  /** posts are ready but none was read for half an hour; not set while they wait for the free AI limit */
  stuck?: { waiting: number; minutes: number; error: string } | null;
}

interface Day {
  date: string;
  today: string;
  cycle: Cycle | null;
  isToday: boolean;
  days: DayRecord[];
  record: DayRecord | null;
  /** go to a date ('' = the last published day) */
  setDate: (d: string) => void;
  reload: () => void;
  /** "&date=2026-12-29" for the API, or '' for today */
  query: string;
  /** a zero of this main category (or of everything) is not a real zero: "Not recorded", or "Not fetched yet" today. Else null */
  unknown: (main?: string) => string | null;
}

const Ctx = createContext<Day | null>(null);
export const useDay = () => {
  const v = useContext(Ctx);
  if (!v) throw new Error('useDay must be used inside <DayProvider>');
  return v;
};

const chennaiToday = () => new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Kolkata' }).format(new Date());
/** 2026-12-29 -> 29/12/2026 */
export const dmy = (d: string) => d.split('-').reverse().join('/');
export const shift = (d: string, n: number) => new Date(Date.parse(d + 'T00:00:00Z') + n * 86_400_000).toISOString().slice(0, 10);
const read = () => new URLSearchParams(window.location.hash.split('?')[1] ?? '').get('date') ?? '';
const isDate = (d: string) => /^\d{4}-\d{2}-\d{2}$/.test(d) && !Number.isNaN(Date.parse(d)) && shift(d, 0) === d;

export const DayProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [asked, setAsked] = useState(read);
  const [today, setToday] = useState(chennaiToday);
  const [days, setDays] = useState<DayRecord[]>([]);
  const [cycle, setCycle] = useState<Cycle | null>(null);
  const [ready, setReady] = useState(false);       // which date to show is known only after the first answer

  useEffect(() => {
    const on = () => setAsked(read());
    window.addEventListener('hashchange', on);
    return () => window.removeEventListener('hashchange', on);
  }, []);

  const reload = useCallback(() => {
    fetch('/api/days')
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))))
      .then((j: Cycle & { today: string; days: DayRecord[] }) => {
        setToday(j.today);
        setDays(j.days);
        setCycle(j);
      })
      .catch(() => {})                   // the page already says when the server cannot be reached
      .finally(() => setReady(true));
  }, []);
  useEffect(() => {
    reload();
    const t = setInterval(reload, 60_000);
    const slow = setTimeout(() => setReady(true), 4000);
    return () => {
      clearInterval(t);
      clearTimeout(slow);
    };
  }, [reload]);

  // a mistyped address, or a date that has not come yet, shows the last published day
  const usual = cycle?.published ?? today;
  const date = isDate(asked) && asked <= today ? asked : usual;
  const isToday = date === today;
  const record = useMemo(() => days.find((d) => d.date === date) ?? null, [days, date]);
  const setDate = useCallback((d: string) => setParam('date', d && d <= today && d !== usual ? d : ''), [today, usual]);
  const unknown = useCallback(
    (main?: string) => {
      if (!days.length) return null;
      const all = Object.values(record?.totals ?? {});
      const missing = !record || (main ? (record.totals[main]?.total ?? null) === null : all.every((t) => t.total === null));
      return !missing ? null : isToday && !record?.fetched ? 'Not synced yet' : 'Not recorded';
    },
    [days.length, record, isToday],
  );
  const value = useMemo<Day>(
    () => ({ date, today, cycle, isToday, days, record, setDate, reload, query: isToday ? '' : `&date=${date}`, unknown }),
    [date, today, cycle, isToday, days, record, setDate, reload, unknown],
  );
  return <Ctx.Provider value={value}>{ready && children}</Ctx.Provider>;
};
