import React, { useState } from 'react';
import { ArrowRight, ChevronRight, Search } from 'lucide-react';
import { Incident, Hotspot } from '../types/mobility';
import { ChennaiLeafletMap } from '../components/maps/ChennaiLeafletMap';
import { DataLabelBadge } from '../components/ui/DataLabelBadge';
import { SeverityBadge } from '../components/ui/SeverityBadge';
import { Skeleton } from '../components/ui/Skeleton';
import { CopyButton, listMessage, RepeatedProblems } from '../components/incidents/Facts';
import { ReportProblem } from '../components/incidents/ReportProblem';
import { OfficialNotices } from '../components/incidents/OfficialNotices';
import { SourcesRead } from '../components/incidents/SourcesRead';
import { CategoryBar } from '../components/layout/CategoryBar';
import { iconOf, softColour } from '../api/Categories';
import { useBoundary } from '../api/boundary';
import { useLive } from '../api/LiveData';
import { dmy, useDay } from '../api/Day';
import { isSolid, SEVERITY_LABEL, VERIFICATION_LABEL } from '../api/adapter';

interface OverviewPageProps {
  /** before the category filter */
  all: Incident[];
  incidents: Incident[];
  hotspots: Hotspot[];
  onSelectIncident: (incident: Incident) => void;
  /** an incident that may belong to another date */
  onOpenOther: (id: string, date: string) => void;
  onNavigateToMap: () => void;
  onNavigateToIncidents: () => void;
  /** opens the list with this search */
  onSearch: (text: string) => void;
}

const LAYERS = { incidents: true, hotspots: true };
const many = (n: number, word: string) => `${n} ${word}${n === 1 ? '' : 's'}`;

export const OverviewPage: React.FC<OverviewPageProps> = ({ all, incidents, hotspots, onSelectIncident, onOpenOther, onNavigateToMap, onNavigateToIncidents, onSearch }) => {
  const live = useLive();
  const boundary = useBoundary();
  const { date, isToday, unknown } = useDay();
  const [selected, setSelected] = useState<Incident | null>(null);
  const [showReport, setShowReport] = useState(false);
  const [text, setText] = useState('');

  // railway records of long-distance trains can be shown on request, but are never counted
  const counted = incidents.filter((i) => !(i.feedOnly && i.longDistance));
  const complaints = counted.filter((i) => i.kind === 'service_issue').length;
  const records = counted.filter((i) => i.feedOnly).length;
  const notices = counted.filter((i) => i.notice?.nature === 'notice').length;
  const waiting = incidents.filter((i) => !i.feedOnly && i.reviewStatus === 'pending').length;
  const nothingRead = !counted.length && (live.failed || !!unknown());       // nothing was read for this date, so nothing can be counted
  const shown = (n: number) => (!live.loaded ? '…' : nothingRead ? '–' : n);

  const top = [...incidents].sort((a, b) => b.priorityScore - a.priorityScore).slice(0, 5);
  const week = live.trends?.days.slice(-7) ?? [];
  const most = Math.max(1, ...week.map((d) => d.incidents));
  const open = (inc: Incident) => {
    setSelected(inc);
    onSelectIncident(inc);
  };

  const numbers: { label: string; value: number | string; href?: string }[] = [
    { label: 'Critical', value: shown(counted.filter((i) => i.severity === 'CRITICAL').length) },
    { label: 'High', value: shown(counted.filter((i) => i.severity === 'HIGH').length) },
    { label: 'Backed by other sources', value: shown(counted.filter((i) => isSolid(i.verificationStatus)).length) },
    { label: 'Waiting for a reviewer', value: shown(waiting), href: '/review' },
  ];

  return (
    <div className="px-4 lg:px-6 pb-6 space-y-4 max-w-[1360px] mx-auto w-full">
      {/* 1. The answer: how many problems, how bad, and what to do next */}
      <section className="brand relative overflow-hidden rounded-[28px] text-white p-5 sm:p-7">
        <svg className="absolute right-0 bottom-0 h-full w-2/3 opacity-[.13] pointer-events-none" viewBox="0 0 600 200" preserveAspectRatio="xMaxYMid slice" fill="none" stroke="#fff" strokeWidth="14" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <polyline points="0,110 150,110 205,30 285,180 345,80 380,110 600,110" />
        </svg>
        <div className="relative grid grid-cols-[minmax(0,1fr)] lg:grid-cols-[minmax(0,1fr)_auto] gap-5 lg:gap-10 lg:items-end">
          <div className="min-w-0">
            <p className="text-sm font-medium text-white/90">Vanakkam, Chennai</p>
            <h1 className="hero-title mt-0.5">
              {!live.loaded ? 'Loading the city…' : nothingRead ? (live.failed ? 'The server cannot be reached' : unknown()) : `${many(counted.length, 'problem')} ${isToday ? 'active now' : `on ${dmy(date)}`}`}
            </h1>
            <p className="text-sm text-white/90 mt-1">
              {notices > 0 && `${many(notices, 'official notice')} and `}{notices > 0 && `${many(counted.length - notices, 'reported problem')}. `}
              {complaints > 0 && `${many(complaints, 'service complaint')} among them. `}
              {records > 0 && `${records} from railway records only. `}
              {counted.length !== all.length && `${all.length} in all categories. `}
              {isToday ? 'Reported today, or still going on.' : 'Reported that day, or continued from earlier days.'}
            </p>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                onSearch(text.trim());
              }}
              className="no-print mt-4 flex items-center h-13 rounded-full bg-[#FFFFFF] pl-4 pr-1.5 max-w-xl shadow-lg"
            >
              <Search className="w-5 h-5 text-[color:var(--brand-ink)] shrink-0" aria-hidden="true" />
              <input value={text} onChange={(e) => setText(e.target.value)} placeholder="Search a road or area" aria-label="Search a road or area" className="flex-1 min-w-0 px-3 text-base text-[#14181F] placeholder-[#5A6472] bg-transparent outline-none" />
              <button aria-label="Search" className="flex items-center justify-center w-10 h-10 rounded-full bg-[#14181F] text-white shrink-0"><ArrowRight className="w-5 h-5" /></button>
            </form>
          </div>

          <div className="space-y-4">
            <dl className="flex justify-between gap-3 sm:gap-7">
              {numbers.map((n) => (
                <div key={n.label} className="flex flex-col-reverse justify-end flex-1 min-w-0 lg:flex-none lg:w-[76px]">
                  <dt className="text-xs leading-tight text-white/90">
                    {n.href ? <a href={n.href} target="_blank" rel="noreferrer" className="underline">{n.label}</a> : n.label}
                  </dt>
                  <dd className="text-3xl leading-tight font-extrabold" style={{ fontFamily: 'var(--font-display)' }}>{n.value}</dd>
                </div>
              ))}
            </dl>
            <div className="no-print flex flex-wrap gap-2">
              <button onClick={() => setShowReport((v) => !v)} className="h-9 px-4 rounded-full bg-[#FFFFFF] text-[color:var(--brand-ink)] text-xs font-bold hover:bg-white/90">Report a problem</button>
              <CopyButton label="Copy list" disabled={!counted.length} className="on-brand"
                text={() => listMessage([...counted].sort((a, b) => b.priorityScore - a.priorityScore), `Chennai mobility problems, ${dmy(date)}`)} />
              <button onClick={() => window.print()} title="Print or save this page as a PDF" className="on-brand hidden sm:block text-xs font-semibold">Print</button>
            </div>
          </div>
        </div>
      </section>

      {showReport && <ReportProblem onClose={() => setShowReport(false)} />}

      <CategoryBar items={all} big />

      {/* 2. Where it is, and what to look at first */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-stretch">
        <section aria-label="Map" className="lg:col-span-7 card overflow-hidden flex flex-col min-w-0">
          <div className="flex items-center justify-between gap-2 px-5 pt-4 pb-3">
            <h2 className="text-base text-[#14181F]">
              On the map <span className="text-xs font-normal text-[#5A6472] ml-1" style={{ fontFamily: 'var(--font-sans)' }}>{boundary?.label || 'Chennai Metropolitan Area'}</span>
            </h2>
            <button onClick={onNavigateToMap} className="text-xs font-semibold text-[color:var(--brand-ink)] hover:underline flex items-center gap-1 shrink-0">Open map <ArrowRight className="w-3.5 h-3.5" /></button>
          </div>
          <div className="relative flex-1 min-h-[360px] lg:min-h-[420px]">
            <div className="absolute inset-0">
              <ChennaiLeafletMap incidents={incidents} hotspots={hotspots} selectedIncident={selected} onSelectIncident={open} activeLayers={LAYERS} height="100%" compactLegend />
            </div>
          </div>
        </section>

        <section aria-label="Needs attention" className="lg:col-span-5 card p-5 min-w-0">
          <div className="flex items-center justify-between mb-1">
            <h2 className="text-base text-[#14181F]">Needs attention</h2>
            <button onClick={onNavigateToIncidents} className="text-xs font-semibold text-[color:var(--brand-ink)] hover:underline flex items-center gap-1">See all {counted.length} <ArrowRight className="w-3.5 h-3.5" /></button>
          </div>
          {live.loaded && top.length === 0 && (
            <div className="py-6 text-sm text-[#5A6472]">
              <p className="font-semibold text-[#14181F]">{live.failed ? 'The server cannot be reached, so it is not known what was reported.' : unknown() ? `${unknown()}.` : isToday ? 'No reports found today.' : 'No reports found on this date.'}</p>
              <div className="mt-1"><SourcesRead /></div>
            </div>
          )}
          {!live.loaded && [0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-14 w-full my-1.5 rounded-sm" />)}
          <ul className="divide-y divide-[#EBEBF0]">
            {top.map((inc) => {
              const [bg, fg] = softColour(inc.main);
              return (
                <li key={inc.id}>
                  <button onClick={() => open(inc)} aria-label={`Open incident ${inc.id}: ${inc.title}, ${SEVERITY_LABEL[inc.severity]}`} className="group w-full flex items-center gap-3 py-3 text-left rounded-sm hover:bg-[#F5F5F7]">
                    <span className="flex items-center justify-center w-11 h-11 rounded-full shrink-0" style={{ background: bg, color: fg }}>
                      <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" dangerouslySetInnerHTML={{ __html: iconOf(inc.sub ?? inc.categoryRaw).svg }} />
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="block text-sm font-semibold text-[#14181F] leading-snug line-clamp-1">{inc.title}</span>
                      <span className="block text-xs text-[#5A6472] line-clamp-1 mt-0.5">
                        {VERIFICATION_LABEL[inc.verificationStatus]} · {inc.latestReport}{inc.dayNote && ` · ${inc.dayNote}`}{inc.kind === 'service_issue' && ' · Service complaint'}{inc.feedOnly && ' · Railway record via RailRadar'}
                      </span>
                    </span>
                    <DataLabelBadge label={inc.dataOrigin} size="sm" />
                    <SeverityBadge severity={inc.severity} />
                    <ChevronRight className="w-4 h-4 text-[#9AA4B2] shrink-0 transition-transform group-hover:translate-x-0.5" />
                  </button>
                </li>
              );
            })}
          </ul>
        </section>
      </div>

      {/* 3. What is changing */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <section aria-label="Last 7 days" className="card p-5">
          <div className="flex items-baseline justify-between gap-2">
            <h2 className="text-base text-[#14181F]">{isToday ? 'Last 7 days' : `7 days up to ${dmy(date)}`}</h2>
            <span className="text-xs text-[#5A6472]">{many(week.reduce((a, d) => a + d.incidents, 0), 'incident')}, {many(week.reduce((a, d) => a + d.reports, 0), 'report')}</span>
          </div>
          <div className="h-32 flex items-end gap-2 sm:gap-3 mt-3" title="Incidents that people reported, per day. Railway records are excluded">
            {week.map((d, i) => (
              <div key={d.date} className="flex-1 flex flex-col items-center gap-1 text-xs text-[#5A6472]" title={d.recorded === false ? `${dmy(d.date)}: not recorded` : `${dmy(d.date)}: ${d.incidents} incidents, ${d.reports} reports`}>
                <span className="font-semibold text-[#14181F]">{d.recorded === false ? '–' : d.incidents}</span>
                <span style={{ height: `${Math.max(4, (d.incidents / most) * 76)}px` }} className={`w-full max-w-10 rounded-[8px] ${i === week.length - 1 ? 'brand' : 'bg-[#E3E5EB]'}`} />
                {new Date(d.date + 'T00:00:00').toLocaleDateString('en-IN', { weekday: 'short' })}
              </div>
            ))}
            {week.length === 0 && <span className="text-xs text-[#5A6472] pb-2">No history yet.</span>}
          </div>
        </section>

        <section aria-label="Problem areas" className="card p-5">
          <div className="flex items-baseline justify-between gap-2">
            <h2 className="text-base text-[#14181F]">Problem areas</h2>
            <span className="text-xs text-[#5A6472]">Within 1.5 km of each other</span>
          </div>
          <ul className="mt-2 divide-y divide-[#EBEBF0]">
            {hotspots.slice(0, 3).map((h, i) => (
              <li key={h.id} className="flex items-center gap-3 py-2.5">
                <span className="flex items-center justify-center w-7 h-7 rounded-full bg-[color:var(--brand-tint)] text-[color:var(--brand-ink)] text-xs font-bold shrink-0">{i + 1}</span>
                <span className="min-w-0 flex-1">
                  <span className="block text-sm font-semibold text-[#14181F] truncate">{h.name}</span>
                  <span className="block text-xs text-[#5A6472] truncate">{h.primaryCategory}</span>
                </span>
                <span className="text-xs text-[#5A6472] shrink-0">{h.trend}</span>
              </li>
            ))}
          </ul>
          {hotspots.length === 0 && <p className="text-sm text-[#5A6472] py-3">{isToday ? 'No grouped areas right now.' : 'No grouped areas on this date.'}</p>}
        </section>
      </div>

      <RepeatedProblems onOpen={onOpenOther} />
      <OfficialNotices onOpen={onOpenOther} />
    </div>
  );
};
