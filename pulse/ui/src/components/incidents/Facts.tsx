import React, { useEffect, useState } from 'react';
import { ExternalLink } from 'lucide-react';
import { fmtTime, VERIFICATION_LABEL } from '../../api/adapter';
import { getJSON } from '../../api/LiveData';
import type { Incident, IncidentFacts } from '../../types/mobility';
import { useToast } from '../ui/Toast';

/** "29 Dec 2026", or with the time when the server gives one */
export const eventDay = (iso: string) =>
  iso.length > 10 ? fmtTime(iso) : new Date(`${iso}T00:00:00+05:30`).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'Asia/Kolkata' });

const whenText = (f: IncidentFacts) => (f.when.label === 'stated' ? `${eventDay(f.when.iso)}${f.when.time ? `, “${f.when.time}”` : ''} (stated)` : `Reported at ${eventDay(f.when.iso)}${f.when.time ? `; time stated: “${f.when.time}”` : ''}`);

/** the most exact name first: "Adyar Flyover, Adyar" */
export const whereText = (f: IncidentFacts, fallback: string) => {
  const parts = [f.junction, f.landmark, f.road, f.area].filter(Boolean) as string[];
  const out = parts.filter((p, i) => !parts.some((q, j) => j !== i && (q.toLowerCase().includes(p.toLowerCase()) && (q.length > p.length || j < i))) || p === f.area);
  return [...new Set(out)].join(', ') || fallback;
};

export const MapsButton: React.FC<{ facts?: IncidentFacts | null; className?: string; short?: boolean }> = ({ facts, className = '', short }) =>
  !facts?.maps ? null : (
    <a href={facts.maps.url} target="_blank" rel="noreferrer" onClick={(e) => e.stopPropagation()} title={`${facts.maps.label} (Google Maps, new tab)`}
      className={`inline-flex items-center gap-1 underline text-[#14181F] hover:text-[#5A6472] ${className}`}>
      {short ? (facts.exactness === 'Exact point' ? 'Open in Maps' : 'Search in Maps') : facts.maps.label} <ExternalLink className="w-3 h-3 shrink-0" />
    </a>
  );

const Row: React.FC<{ name: string; children: React.ReactNode }> = ({ name, children }) => (
  <div className="grid grid-cols-[5.5rem_1fr] gap-x-3 py-1.5">
    <dt className="font-bold text-[#14181F]">{name}</dt>
    <dd className="min-w-0 text-[#14181F] break-words">{children}</dd>
  </div>
);

/** When, where, why and who, with what the sources do not say. */
export const FactsBlock: React.FC<{ facts: IncidentFacts; place: string }> = ({ facts: f, place }) => (
  <section aria-label="When, where, why" className="px-4 py-2 bg-[#FFFFFF] border border-[#DDE2E8] rounded-sm text-sm">
    <dl className="divide-y divide-[#EEF1F4]">
      <Row name="When">
        {whenText(f)}
        {f.when.first_report && <span className="block text-xs text-[#5A6472]">First reported {fmtTime(f.when.first_report)}</span>}
      </Row>
      <Row name="Where">
        {whereText(f, place)}
        {f.exactness && <span className="ml-2 text-[11px] font-semibold px-1.5 py-0.5 rounded-sm bg-[#E8ECF1] text-[#14181F] whitespace-nowrap">{f.exactness}</span>}
        {f.direction && <span className="block text-xs text-[#5A6472]">Direction: “{f.direction}”</span>}
        {f.maps && <span className="block text-xs mt-0.5"><MapsButton facts={f} /></span>}
      </Row>
      <Row name="Why">
        {f.why ? (
          <>
            {f.why.text}
            <span className="block text-xs text-[#5A6472]">
              “{f.why.quote}”{f.why.by && <>, {f.why.url ? <a href={f.why.url} target="_blank" rel="noreferrer" className="underline">{f.why.by}</a> : f.why.by}</>}
            </span>
          </>
        ) : 'Not stated in the source'}
      </Row>
      <Row name="Agency">{f.agency ?? 'Not known'}</Row>
      {f.missing.length > 0 && <Row name="Missing"><span className="text-[#5A6472]">{f.missing.join(' · ')}</span></Row>}
    </dl>
  </section>
);

/** Two or three sentences made only from the reports, in English and Tamil. */
export const Description: React.FC<{ facts?: IncidentFacts | null }> = ({ facts }) => {
  const [tamil, setTamil] = useState(false);
  if (!facts?.en || !facts.ta) return null;
  return (
    <div className="mt-2 text-sm text-[#14181F] leading-relaxed">
      <p lang={tamil ? 'ta' : 'en'}>{tamil ? facts.ta : facts.en}</p>
      <div className="mt-1 flex gap-1 text-xs" role="group" aria-label="Language of the description">
        {([['English', false], ['தமிழ்', true]] as const).map(([name, t]) => (
          <button key={name} onClick={() => setTamil(t)} aria-pressed={tamil === t}
            className={`px-2 py-0.5 rounded-sm font-semibold ${tamil === t ? 'bg-[#FFC20E] text-[#14181F]' : 'bg-[#E8ECF1] text-[#5A6472] hover:text-[#14181F]'}`}>
            {name}
          </button>
        ))}
      </div>
    </div>
  );
};

// ---------------------------------------------------------------- text for WhatsApp
const sure = (i: Incident) => `${VERIFICATION_LABEL[i.verificationStatus]}${i.publishers.length ? `, reported by ${i.publishers.length} publisher${i.publishers.length === 1 ? '' : 's'}` : ''}`;

/** One incident as a plain message. What is not known is said, never filled in. */
export const messageOf = (i: Incident, links = 3) => {
  const f = i.facts;
  const urls = [...new Set([...i.publishers.map((p) => p.url), ...i.evidence.map((e) => e.sourceUrl)].filter((u): u is string => !!u?.startsWith('http')))].slice(0, links);
  return [
    i.title,
    f ? `When: ${whenText(f)}` : `First reported: ${i.firstDetected}`,
    `Where: ${f ? whereText(f, i.location) : i.location}${f?.exactness ? ` (${f.exactness.toLowerCase()})` : ''}`,
    f?.maps && `Map: ${f.maps.url}`,
    `Cause: ${f?.why?.text ?? 'not stated in the source'}`,
    `How sure: ${sure(i)}`,
    `Agency: ${f?.agency ?? 'not known'}`,
    urls.length > 0 && `Source${urls.length === 1 ? '' : 's'}: ${urls.join('\n')}`,
  ].filter(Boolean).join('\n');
};

export const listMessage = (list: Incident[], heading: string) =>
  [`${heading}: ${list.length} problem${list.length === 1 ? '' : 's'}`, ...list.map((i, n) => `${n + 1}. ${messageOf(i, 1)}`)].join('\n\n');

async function copyText(text: string) {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {                                         // not allowed, or the page is not on https
    const t = document.createElement('textarea');
    t.value = text;
    t.style.position = 'fixed';
    t.style.opacity = '0';
    document.body.appendChild(t);
    t.select();
    const ok = document.execCommand('copy');
    t.remove();
    return ok;
  }
}

/** Copies only. Nothing is sent. */
export const CopyButton: React.FC<{ text: () => string; label: string; className?: string; disabled?: boolean }> = ({ text, label, className = '', disabled }) => {
  const toast = useToast();
  return (
    <button disabled={disabled} title="Copies a plain text message. Nothing is sent."
      onClick={async () => ((await copyText(text())) ? toast('Copied. Paste it into WhatsApp.') : toast('Could not copy. Allow the clipboard for this page.', 'error'))}
      className={`px-3 py-1.5 border border-[#DDE2E8] bg-[#FFFFFF] hover:bg-[#F3F5F8] text-xs font-semibold disabled:opacity-50 ${className}`}>
      {label}
    </button>
  );
};

// ---------------------------------------------------------------- repeated problems
interface Group { where: string; sub_category: string; label: string; days: number; incidents: number; dates: string[]; last: string; time_of_day: string | null; sources: number; ids: number[] }

export const RepeatedProblems: React.FC<{ onOpen: (id: string, date: string) => void }> = ({ onOpen }) => {
  const [r, setR] = useState<{ since: string | null; groups: Group[] } | null | 'failed'>(null);
  const [all, setAll] = useState(false);
  useEffect(() => {
    let on = true;
    const load = () => getJSON<{ since: string | null; groups: Group[] }>('/api/repeated').then((x) => on && setR(x)).catch(() => on && setR((old) => old ?? 'failed'));
    load();
    const t = setInterval(load, 120000);
    return () => { on = false; clearInterval(t); };
  }, []);
  const groups = r && r !== 'failed' ? r.groups : [];
  return (
    <section aria-label="Repeated problems" className="bg-[#FFFFFF] border border-[#DDE2E8] rounded-sm p-3.5 lg:p-4">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 mb-2">
        <h2 className="text-sm font-bold text-[#14181F]">Repeated problems</h2>
        <span className="text-xs text-[#5A6472]">Last 30 days.{r && r !== 'failed' && r.since && ` Based on data since ${eventDay(r.since)}.`}</span>
      </div>
      {r === null && <p className="text-xs text-[#5A6472]">Loading…</p>}
      {r === 'failed' && <p className="text-xs text-[#5A6472]">Could not be loaded.</p>}
      {r && r !== 'failed' && groups.length === 0 && (
        <p className="text-xs text-[#5A6472]">No problem has come back on another day at the same place yet. A closure or cancellation that goes on, or several articles about one event, count as one.</p>
      )}
      <ul className="divide-y divide-[#EEF1F4]">
        {groups.slice(0, all ? undefined : 5).map((g) => (
          <li key={g.where + g.sub_category}>
            <button onClick={() => onOpen(String(g.ids[0]), g.last)} className="w-full text-left py-2 grid grid-cols-[3.5rem_1fr] gap-x-3 hover:bg-[#F3F5F8]">
              <span className="text-center"><span className="block text-2xl leading-none font-bold text-[#14181F]">{g.days}</span><span className="text-[11px] text-[#5A6472]">days</span></span>
              <span className="min-w-0">
                <span className="block text-sm font-bold text-[#14181F]">{g.where} · {g.label}</span>
                <span className="block text-xs text-[#5A6472]">
                  {g.incidents} incidents · {g.time_of_day ? `mostly reported in the ${g.time_of_day}`.replace('in the night', 'at night') : 'no usual time of day'} · last on {eventDay(g.last)} · {g.sources} independent source{g.sources === 1 ? '' : 's'}
                </span>
              </span>
            </button>
          </li>
        ))}
      </ul>
      {groups.length > 5 && <button onClick={() => setAll((x) => !x)} className="mt-1 text-xs underline text-[#14181F]">{all ? 'Show fewer' : `Show all ${groups.length}`}</button>}
    </section>
  );
};
