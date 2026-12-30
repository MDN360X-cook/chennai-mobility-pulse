import React, { useEffect } from 'react';
import { shortLabel } from '../../api/Categories';
import { CheckCircle2, CloudRain, ExternalLink, HelpCircle, MapPin, Play, ShieldCheck, X, XCircle } from 'lucide-react';
import { ago, fmtTime, noIndependent } from '../../api/adapter';
import { BusCheck, Publishers, ReachLine, WorkPlanned, wardText } from '../incidents/IncidentDetailDrawer';
import { Description, FactsBlock } from '../incidents/Facts';
import { RightNow } from '../incidents/RightNow';
import type { PinCard } from './ReviewPins';

const CLAIM_NAME: Record<string, string> = { issue: 'Problem', location: 'Place', time: 'Time', cause: 'Cause', service_impact: 'Impact' };
const SOURCE_NAME: Record<string, string> = {
  railway: 'Indian Railways (via RailRadar)', weather: 'Weather model (Open-Meteo)', bus: 'MTC bus speeds, via reclaim.city', reddit: 'Reddit', news: 'News', youtube: 'YouTube',
  mastodon: 'Mastodon', official: 'Official notice', citizen: 'Dashboard report', collected_posts: 'Other platforms',
};
const VERIF: Record<string, string> = {
  agency_confirmed: 'Confirmed by an agency', corroborated: 'Verified by other sources', unverified: 'Not yet verified',
  conflicting: 'Sources disagree', pending: 'Not checked yet',
};
const LEVEL_COLOUR = ['', '#0F8F47', '#5A7D00', '#C77700', '#D9480F', '#D12B1F'];
const BAND: Record<string, string> = { Low: '#0F8F47', Medium: '#C77700', High: '#E0540F', Critical: '#D12B1F' };

const when = (t?: string | null) => (t ? new Date(t).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) : '–');

/** One incident, everything in one place: the verdict, what was checked claim by claim, the evidence, live context and timeline. */
export const CaseFile: React.FC<{ pin: PinCard; onClose: () => void; onOpenIncident: () => void }> = ({ pin, onClose, onOpenIncident }) => {
  useEffect(() => {
    const on = (e: KeyboardEvent) => e.key === 'Escape' && onClose();
    window.addEventListener('keydown', on);
    return () => window.removeEventListener('keydown', on);
  }, [onClose]);

  const checked = pin.claims.length;
  const done = pin.claims.filter((c) => c.status === 'supported').length;
  const verified = pin.verification === 'corroborated' || pin.verification === 'agency_confirmed';
  const col = BAND[pin.band] ?? '#14181F';
  const a = pin.assessment;
  const sourcesOf = (c: PinCard['claims'][number]) => {
    const n = new Map<string, number>();
    [...c.supporting, ...c.contradicting].forEach((x) => n.set(x.source, (n.get(x.source) ?? 0) + 1));
    return [...n.entries()].map(([s, k]) => `${SOURCE_NAME[s] ?? s}${k > 1 ? ` ×${k}` : ''}`).join(', ');
  };

  return (
    <div className="fixed inset-0 z-[1000] bg-[#14181F]/50 flex items-start justify-center overflow-y-auto p-4 md:p-8" onClick={onClose}>
      <div role="dialog" aria-modal="true" aria-label={`Case file for ${pin.place}`} onClick={(e) => e.stopPropagation()}
        className="w-full max-w-3xl bg-white rounded-sm shadow-2xl text-sm text-[#14181F]">
        <div className="flex items-start gap-3 p-5 border-b border-[#DDE2E8]">
          <span className="shrink-0 w-9 h-9 rounded-full flex items-center justify-center text-white font-bold" style={{ background: col }}>{pin.n}</span>
          <div className="min-w-0 flex-1">
            <h2 className="text-lg font-bold">{shortLabel(pin.sub_category ?? pin.category)} · {pin.place}</h2>
            <p className="text-xs text-[#5A6472]">
              Incident #{pin.id} · first reported {when(pin.timeline.first_seen)} · {(pin.timeline.status ?? 'unknown').replace(/_/g, ' ')}
            </p>
          </div>
          <span className="shrink-0 font-bold text-base" style={{ color: col }}>{pin.band} {pin.severity}</span>
          <button onClick={onClose} aria-label="Close" className="p-1 text-[#5A6472] hover:text-[#14181F]"><X className="w-5 h-5" /></button>
        </div>

        <div className={`mx-5 mt-4 px-4 py-3 rounded-sm flex items-center gap-3 ${verified ? 'bg-[#E6F4EC]' : 'bg-[#FFF4E0]'}`}>
          <ShieldCheck className={`w-6 h-6 shrink-0 ${verified ? 'text-[#0F8F47]' : 'text-[#C77700]'}`} />
          <div>
            <p className="font-bold">{VERIF[pin.verification] ?? pin.verification}{pin.confidence != null && verified && ` · ${Math.round(pin.confidence * 100)}% confidence`}</p>
            <p className="text-xs text-[#5A6472]">{checked ? `${done} of ${checked} claims confirmed by something other than the report itself.` : 'No claims were checked yet.'}</p>
            <Publishers list={pin.publishers} />
            <ReachLine reach={pin.reach} />
          </div>
        </div>
        <WorkPlanned list={pin.work_planned} />

        {pin.facts && <div className="px-5 pt-4"><FactsBlock facts={pin.facts} place={pin.place} /><Description facts={pin.facts} /></div>}

        <section className="px-5 pt-4">
          <h3 className="text-xs font-bold uppercase tracking-wide text-[#5A6472] mb-2">What was checked</h3>
          <ul className="divide-y divide-[#EEF1F4] border border-[#EEF1F4] rounded-sm">
            {pin.claims.map((c) => (
              <li key={c.claim} className="px-3 py-2 grid grid-cols-[auto_5rem_1fr] gap-x-3 items-start">
                {c.status === 'supported' ? <CheckCircle2 className="w-4 h-4 mt-0.5 text-[#0F8F47]" /> : c.status === 'contradicted' ? <XCircle className="w-4 h-4 mt-0.5 text-[#D12B1F]" /> : <HelpCircle className="w-4 h-4 mt-0.5 text-[#8693A3]" />}
                <span className="font-semibold">{CLAIM_NAME[c.claim] ?? c.claim}</span>
                <span>
                  <span className="text-[#14181F]">{noIndependent(c.note) || (c.status === 'supported' ? 'Confirmed' : 'Not confirmed')}</span>
                  {sourcesOf(c) && <span className="block text-xs text-[#5A6472]">{c.status === 'contradicted' ? 'Contradicted' : 'Confirmed'} by: {sourcesOf(c)}</span>}
                  {[...c.supporting, ...c.contradicting].filter((x) => x.url?.startsWith('http')).slice(0, 4).map((x, i) => (
                    <a key={i} href={x.url ?? ''} target="_blank" rel="noreferrer" className="mr-3 inline-flex items-center gap-0.5 text-xs underline">
                      {x.name || SOURCE_NAME[x.source] || x.source}{x.time && `, ${fmtTime(x.time)}`} <ExternalLink className="w-3 h-3" />
                    </a>
                  ))}
                </span>
              </li>
            ))}
            {pin.claims.length === 0 && <li className="px-3 py-2 text-[#5A6472]">Nothing to check yet.</li>}
          </ul>
        </section>

        <section className="px-5 pt-4 grid md:grid-cols-2 gap-4">
          <div>
            <h3 className="text-xs font-bold uppercase tracking-wide text-[#5A6472] mb-2">Reported by ({pin.all_reports.length})</h3>
            <ul className="space-y-2">
              {pin.all_reports.map((r, i) => (
                <li key={i} className="flex gap-2">
                  {r.kind === 'YouTube' ? <Play className="w-3.5 h-3.5 mt-0.5 shrink-0 text-[#D12B1F]" /> : <span className="w-1.5 h-1.5 mt-1.5 shrink-0 rounded-full bg-[#5A6472]" />}
                  <span className="min-w-0">
                    <strong>{r.kind}</strong> · {r.name} <span className="text-xs text-[#8693A3]">{fmtTime(r.time)} ({ago(r.time)})</span>
                    <span className="block text-xs text-[#5A6472] line-clamp-2">{r.title}</span>
                    {r.url && <a href={r.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-0.5 text-xs underline">Open <ExternalLink className="w-3 h-3" /></a>}
                  </span>
                </li>
              ))}
            </ul>
          </div>
          <div>
            <h3 className="text-xs font-bold uppercase tracking-wide text-[#5A6472] mb-2">Checked against ({pin.outside.length})</h3>
            {pin.outside.length === 0 && <p className="text-xs text-[#5A6472]">No outside item was found for this one.</p>}
            <ul className="space-y-2">
              {pin.outside.map((e, i) => (
                <li key={i} className="flex gap-2">
                  <span className="w-1.5 h-1.5 mt-1.5 shrink-0 rounded-full bg-[#0F8F47]" />
                  <span className="min-w-0">
                    <strong>{e.name || SOURCE_NAME[e.source] || e.source}</strong> <span className="text-xs text-[#8693A3]">{fmtTime(e.time)}</span>
                    <span className="block text-xs text-[#5A6472] line-clamp-2">{e.text}</span>
                    {e.url?.startsWith('http') && <a href={e.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-0.5 text-xs underline">Open <ExternalLink className="w-3 h-3" /></a>}
                  </span>
                </li>
              ))}
            </ul>
          </div>
        </section>

        <section className="px-5 pt-4">
          <h3 className="text-xs font-bold uppercase tracking-wide text-[#5A6472] mb-2">Conditions around the report</h3>
          <div className="grid grid-cols-2 md:grid-cols-3 gap-2 text-xs">
            <div className="p-2.5 bg-[#F3F5F8] rounded-sm">
              <span className="flex items-center gap-1 font-semibold"><CloudRain className="w-3.5 h-3.5" />Rain</span>
              {pin.rain ? (<>
                <div className="mt-1.5 h-1.5 bg-[#DDE2E8] rounded-full overflow-hidden"><div className="h-full bg-[#2B7DE9]" style={{ width: `${Math.min(100, (pin.rain.mm_6h / 30) * 100)}%` }} /></div>
                <span className="text-[#5A6472]">{pin.rain.mm_6h} mm in the 6 h before the report</span>
                {pin.rain.url && <a href={pin.rain.url} target="_blank" rel="noreferrer" className="block underline">Open reading</a>}
              </>) : <span className="block mt-1 text-[#5A6472]">Not available</span>}
            </div>
            <div className="p-2.5 bg-[#F3F5F8] rounded-sm">
              <span className="flex items-center gap-1 font-semibold"><MapPin className="w-3.5 h-3.5" />Location</span>
              <span className="block mt-1 text-[#5A6472]">
                {pin.lat == null ? 'Whole line or network' : pin.road ? wardText(pin.road) : 'Ward not known'}
                {pin.road?.known && <span className="block">Likely police station: {pin.road.police ?? 'not known'}</span>}
                {pin.road?.road && <span className="block">Nearest road: {pin.road.road}</span>}
                <span className="block">{pin.lat != null && pin.lon != null ? `${pin.lat.toFixed(4)}, ${pin.lon.toFixed(4)}` : 'No single place'}</span>
              </span>
            </div>
            <div className="p-2.5 bg-[#F3F5F8] rounded-sm">
              <span className="font-semibold">Severity assessment</span>
              {a && a.level ? <span className="block mt-1" style={{ color: LEVEL_COLOUR[a.level] }}><strong>Level {a.level} · {a.label}</strong></span> : <span className="block mt-1 text-[#5A6472]">Not enough data</span>}
              {a && <span className="block text-[#5A6472]">score {a.score ?? '–'} · confidence {a.confidence}{a.provisional && ' · provisional'}</span>}
            </div>
          </div>
        </section>

        <section className="px-5 pt-4">
          {pin.lat != null && <RightNow id={pin.id} />}
        </section>
        <section className="px-5 pt-2"><BusCheck id={pin.id} compact /></section>

        <section className="px-5 py-4">
          <h3 className="text-xs font-bold uppercase tracking-wide text-[#5A6472] mb-2">Timeline</h3>
          <p className="text-xs text-[#5A6472] leading-relaxed">
            First reported <strong className="text-[#14181F]">{when(pin.timeline.first_seen)}</strong> · latest report <strong className="text-[#14181F]">{when(pin.timeline.last_seen)}</strong>
            {pin.timeline.verified_at && <> · verified <strong className="text-[#14181F]">{when(pin.timeline.verified_at)}</strong></>}
            {pin.timeline.cause && <> · stated cause: <strong className="text-[#14181F]">{pin.timeline.cause}</strong></>}
            {pin.timeline.status_note && <> · {pin.timeline.status_note}</>}
          </p>
        </section>

        <div className="flex items-center justify-between gap-3 px-5 py-3 border-t border-[#DDE2E8] bg-[#F9FAFB] text-xs text-[#5A6472]">
          <span>Rain is for the hours before the first report, a weather-model estimate, not a rain gauge.</span>
          <button onClick={onOpenIncident} className="shrink-0 px-3 py-1.5 bg-[#FFC20E] hover:bg-[#E5AC00] text-[#14181F] font-semibold rounded-sm">Open the incident</button>
        </div>
      </div>
    </div>
  );
};
