import React, { useEffect, useState } from 'react';
import { useToast } from '../ui/Toast';
import { Incident, ClaimCheck, PlannedWork, Reach, Timetable } from '../../types/mobility';
import { RightNow } from './RightNow';
import { DataLabelBadge } from '../ui/DataLabelBadge';
import {
  X,
  MapPin,
  Clock,
  ShieldCheck,
  History,
  ExternalLink,
  ChevronRight,
  Globe,
  Radio,
  Video,
  Newspaper,
  MessageSquare,
  CheckCircle2,
  XCircle,
  HelpCircle,
  Link2,
  Pin,
  Train,
} from 'lucide-react';
import { getJSON, getReviewer, pinIncident, reviewAction, setReviewer, useLive } from '../../api/LiveData';
import { ActionBlock } from './ActionBlock';
import { NoticeDetails } from './OfficialNotices';
import { NotSupport, NotThisIncident, TakenOut } from './NotThis';
import { CopyButton, Description, FactsBlock, messageOf } from './Facts';
import { VERIFICATION_LABEL, VERIFICATION_STYLE, ago, dateRange, fmtTime, sourceName, statusText } from '../../api/adapter';


/** Keeps an incident on the map permanently, with an always-visible label, for the jury and reviewers. */
export const PinButton: React.FC<{ incident: Incident; className?: string }> = ({ incident, className = '' }) => {
  const live = useLive();
  const toast = useToast();
  return (
    <button
      onClick={async () => {
        const ok = await pinIncident(incident.rawId, !incident.pinned);
        if (ok) { live.refresh(); toast(incident.pinned ? 'Unpinned.' : 'Pinned. It stays on the map with a label until you unpin it.'); }
      }}
      aria-pressed={incident.pinned}
      className={`flex items-center gap-1.5 px-2 py-1.5 text-xs font-semibold transition-colors ${incident.pinned ? 'text-[#14181F] bg-[#FFC20E]' : 'text-[#5A6472] hover:text-[#14181F] hover:bg-[#F3F5F8]'} ${className}`}
    >
      <Pin className="w-4 h-4" />
      {incident.pinned ? 'Pinned' : 'Pin on map'}
    </button>
  );
};

/** When a piece of evidence was published, and a link to the original. */
export const SourceLink: React.FC<{ time?: string | null; url?: string | null }> = ({ time, url }) => (
  <span className="mt-1 flex items-center justify-between gap-2 text-[11px] text-[#5A6472]">
    <span>{fmtTime(time)}</span>
    {url?.startsWith('http') && (
      <a href={url} target="_blank" rel="noreferrer" className="text-[#14181F] hover:underline font-semibold flex items-center gap-1 shrink-0">
        Open source <ExternalLink className="w-3 h-3" />
      </a>
    )}
  </span>
);

interface Rain { mm_3h: number; mm_6h: number; level: 'rain' | 'light' | 'none'; source: string; from?: string; to?: string; url?: string }
const RAIN_TEXT = {
  rain: 'Rain was recorded nearby, which fits a waterlogging report.',
  light: 'Only light rain nearby. Waterlogging may have another cause, such as a blocked drain.',
  none: 'No rain recorded nearby in the 6 hours before it. Treat this report with care.',
};

/** Rainfall in the hours before the first report. Modelled, not a rain gauge. It can support a rain cause, never the problem itself. */
export const RainCheck: React.FC<{ id: string; category: string }> = ({ id, category }) => {
  const [rain, setRain] = useState<Rain | null | 'failed'>(null);
  useEffect(() => {
    setRain(null);
    getJSON<Rain>(`/api/incidents/${id}/rain`).then(setRain).catch(() => setRain('failed'));
  }, [id]);
  if (rain === 'failed') return null;
  return (
    <div className="p-4 lg:p-5 bg-[#FFFFFF] border border-[#DDE2E8] rounded-sm space-y-1 text-sm">
      <span className="font-bold text-[#14181F]">Rain check</span>
      {!rain ? <p className="text-[#5A6472]">Checking rainfall…</p> : (
        <>
          <p className="text-[#14181F]">{rain.mm_6h} mm in the 6 hours before the first report, {rain.mm_3h} mm in the last 3 of them. {category === 'waterlogging' && RAIN_TEXT[rain.level]}</p>
          {rain.from && <p className="text-xs text-[#5A6472]">Hours checked: {fmtTime(rain.from)} to {fmtTime(rain.to)}</p>}
          <p className="text-xs text-[#5A6472]">Source: {rain.source}. A model estimate for this area, not a rain gauge. It can support a rain cause, not the problem itself.</p>
          <SourceLink url={rain.url} />
        </>
      )}
    </div>
  );
};

interface BusItem { at: string; from: string; to: string; distance_m: number; kmph: number; usual: number | null; buses: number }
interface Bus { state: string; text: string; items: BusItem[]; supports: boolean; credit: string; credit_url: string }

/** How fast MTC buses moved beside the place at the hour of the report. It can support a jam, never its cause. */
export const BusCheck: React.FC<{ id: string | number; compact?: boolean }> = ({ id, compact }) => {
  const [bus, setBus] = useState<Bus | null | 'failed'>(null);
  useEffect(() => {
    setBus(null);
    getJSON<Bus>(`/api/incidents/${id}/bus`).then(setBus).catch(() => setBus('failed'));
  }, [id]);
  if (!bus || bus === 'failed' || bus.state === 'off') return null;
  return (
    <div className={compact ? 'p-2.5 bg-[#F3F5F8] rounded-sm space-y-1 text-xs' : 'p-4 lg:p-5 bg-[#FFFFFF] border border-[#DDE2E8] rounded-sm space-y-1 text-sm'}>
      <span className={compact ? 'font-semibold' : 'font-bold text-[#14181F]'}>Bus speed check</span>
      <p className={bus.state === 'found' ? 'text-[#14181F]' : 'text-[#5A6472]'}>{bus.text}</p>
      {bus.items.map((x, i) => (
        <p key={i} className="text-xs text-[#5A6472]">
          {x.from || 'Stop not named'} to {x.to || 'stop not named'}: {x.kmph} km/h{x.usual != null && `, usual ${x.usual}`} · {x.buses} buses in the hour to {fmtTime(x.at)}
        </p>
      ))}
      <p className="text-xs text-[#5A6472]">
        {bus.state === 'found' && 'Bus speeds, with stops and signals included. They can support a jam, not show its cause. '}
        <a href={bus.credit_url} target="_blank" rel="noreferrer" className="underline">{bus.credit}</a>
      </p>
    </div>
  );
};

export interface Where { known: boolean; why: string | null; body: string | null; ward: string | null; zone: string | null; police: string | null; road: string | null; distance_m: number | null; source: string }

/** "Ward 171, Zone 13, Greater Chennai Corporation". What the boundary files do not cover is said to be not known. */
export const wardText = (w: Where) =>
  !w.known ? w.why ?? 'Ward not known' : !w.body ? 'Local body not known' : [w.ward && `Ward ${w.ward}`, w.zone && (/zone/i.test(w.zone) ? w.zone : `Zone ${w.zone}`), w.body].filter(Boolean).join(', ');

/** Ward, local body and likely police station, only when the spot itself is known: the pin of an area can lie in the wrong ward. */
export const WardInfo: React.FC<{ id: string }> = ({ id }) => {
  const [w, setW] = useState<Where | null | 'failed' | 'none'>(null);
  useEffect(() => {
    setW(null);
    getJSON<Where>(`/api/incidents/${id}/location`).then(setW).catch((e) => setW(String(e).includes('404') ? 'none' : 'failed'));
  }, [id]);
  if (w === 'failed') return null;
  return (
    <div className="p-4 lg:p-5 bg-[#FFFFFF] border border-[#DDE2E8] rounded-sm space-y-1 text-sm">
      <span className="font-bold text-[#14181F]">Ward and local body</span>
      {!w ? <p className="text-[#5A6472]">Looking up…</p> : w === 'none' ? <p className="text-[#5A6472]">This problem has no single place</p> : (
        <>
          <p className={w.known ? 'text-[#14181F]' : 'text-[#5A6472]'}>
            {wardText(w)}
            {w.road && <> · Nearest road: <strong>{w.road}</strong> ({w.distance_m} m)</>}
          </p>
          {w.known && <p className="text-[#14181F]">Likely police station: {w.police ?? 'not known'}</p>}
          {w.known && <p className="text-xs text-[#5A6472]">{w.source}</p>}
        </>
      )}
    </div>
  );
};

/** How often the bus route in a complaint should run, from the MTC timetable. */
export const TimetableLine: React.FC<{ t?: Timetable | null }> = ({ t }) =>
  !t ? null : (
    <p className="text-xs text-[#5A6472]">
      Route {t.route}{t.from && t.to && `, ${t.from} to ${t.to}`}: {t.every ? `timetabled about every ${t.every} minutes` : 'how often it runs is not stated in the timetable'}
      {t.first && t.last && `, first bus ${t.first}, last bus ${t.last}`}. This is the plan, not what really ran.{' '}
      <a href={t.credit_url} target="_blank" rel="noreferrer" className="underline">{t.credit}</a>
    </p>
  );

/** Different people, shares and publishers, each counted apart. Nothing is shown when no person or share was seen. */
export const ReachLine: React.FC<{ reach?: Reach | null }> = ({ reach: r }) =>
  !r || !(r.people || r.shares) ? null : (
    <p className="text-xs text-[#5A6472]">
      {r.people} {r.people === 1 ? 'person' : 'different people'} posted about it{r.shares > 0 && `, shared ${r.shares} time${r.shares === 1 ? '' : 's'}`}. This shows how often it is reported, not that it is true. YouTube comments are not counted.
    </p>
  );

/** "Work already planned": project news about the same place and kind of problem. */
export const WorkPlanned: React.FC<{ list?: PlannedWork[] }> = ({ list }) =>
  !list?.length ? null : (
    <div className="p-4 lg:p-5 bg-[#F3F5F8] border border-[#DDE2E8] rounded-sm space-y-1 text-sm">
      <span className="text-sm font-bold text-[#14181F]">Work already planned</span>
      {list.map((w) => (
        <p key={w.url ?? w.title} className="text-[#14181F]">
          {w.title} <span className="text-xs text-[#5A6472]">({[w.publisher, fmtTime(w.posted_at)].filter(Boolean).join(', ')})</span>
          {w.url && <> <a href={w.url} target="_blank" rel="noreferrer" className="underline text-xs">Open</a></>}
        </p>
      ))}
    </div>
  );

/** "Reported by 9 publishers", each with a link to its report. */
export const Publishers: React.FC<{ list: { name: string; url: string | null }[] }> = ({ list }) =>
  list.length === 0 ? null : (
    <p className="text-xs text-[#5A6472]">
      <strong className="text-[#14181F]">Reported by {list.length} publisher{list.length === 1 ? '' : 's'}:</strong>{' '}
      {list.map((p, i) => (
        <React.Fragment key={p.name}>
          {i > 0 && ', '}
          {p.url ? <a href={p.url} target="_blank" rel="noreferrer" className="underline text-[#14181F]">{p.name}</a> : p.name}
        </React.Fragment>
      ))}
    </p>
  );

interface Factor { name: string; weight: number; score: number | null; note: string; source: string }
interface Assessment {
  group: string; score: number | null; level: number | null; label: string; coverage: number; confidence: number;
  provisional: boolean; needs_review: boolean; factors: Factor[]; stored_severity: number; stored_band: string;
}
const LEVEL_COLOUR = ['', 'text-[#0F8F47]', 'text-[#5A7D00]', 'text-[#C77700]', 'text-[#D9480F]', 'text-[#D12B1F]'];

/** Category-specific severity from the evidence we can measure. A factor with no data is shown as Unknown and left out, never counted as zero. */
export const SeverityAssessment: React.FC<{ id: string }> = ({ id }) => {
  const [a, setA] = useState<Assessment | null | 'failed'>(null);
  const [open, setOpen] = useState(false);
  useEffect(() => {
    setA(null);
    setOpen(false);
    getJSON<Assessment>(`/api/incidents/${id}/assessment`).then(setA).catch(() => setA('failed'));
  }, [id]);
  if (a === 'failed') return null;
  return (
    <div className="px-4 py-3 bg-[#FFFFFF] border border-[#DDE2E8] rounded-sm text-sm">
      {!a ? <p className="text-[#5A6472]">Severity assessment: checking the weather…</p> : (
        <>
          <div className="flex flex-wrap items-baseline gap-x-4 gap-y-0.5">
            <span className="font-bold text-[#14181F]">Severity assessment</span>
            <span className={`font-bold ${a.level ? LEVEL_COLOUR[a.level] : 'text-[#5A6472]'}`}>{a.level ? `Level ${a.level} · ${a.label}` : a.label}</span>
            <span className="text-xs text-[#5A6472]">score {a.score ?? '–'} · confidence {a.confidence} · evidence {a.coverage}%{a.provisional && ' · provisional'}</span>
          </div>
          {a.needs_review && <p className="mt-1 text-xs font-semibold text-[#D12B1F]">Possibly severe but not yet verified. A person should review it.</p>}
          <button onClick={() => setOpen((o) => !o)} aria-expanded={open} className="mt-1 text-xs underline text-[#5A6472] hover:text-[#14181F]">
            {open ? 'Hide the factors' : `Show the ${a.factors.length} factors`}
          </button>
          {open && (
            <>
              <ul className="mt-1 divide-y divide-[#EEF1F4]">
                {a.factors.map((f) => (
                  <li key={f.name} className="py-1 grid grid-cols-[1fr_auto] gap-x-3 text-xs">
                    <span className="text-[#14181F]">{f.name} <span className="text-[#5A6472]">({f.weight}%)</span></span>
                    <span className={f.score === null ? 'text-[#5A6472] italic' : 'font-semibold text-[#14181F]'}>{f.score === null ? 'Unknown' : f.score}</span>
                    <span className="col-span-2 text-[#5A6472]">{f.note}</span>
                  </li>
                ))}
              </ul>
              <p className="mt-1 text-[11px] text-[#5A6472]">
                {a.group}. Proposed method, not yet checked against real incidents. The map shows {a.stored_band} ({a.stored_severity}) and is unchanged.
              </p>
            </>
          )}
        </>
      )}
    </div>
  );
};

interface IncidentDetailDrawerProps {
  incident: Incident | null;
  onClose: () => void;
  onSelectRelatedIncident?: (id: string) => void;
  onChanged?: () => void;
  onFollow?: (id: string) => void;
}

type Tab = 'overview' | 'verification' | 'ai' | 'evidence' | 'related' | 'timeline';

const CLAIM_NAME: Record<ClaimCheck['claim'], string> = {
  issue: 'Issue',
  location: 'Place',
  time: 'Time',
  cause: 'Cause',
  service_impact: 'Service impact',
};

const CLAIM_STATUS: Record<ClaimCheck['status'], { label: string; cls: string; icon: React.ReactNode }> = {
  supported: { label: 'Supported', cls: 'text-[#0F8F47] bg-[#0F8F47]/10', icon: <CheckCircle2 className="w-4 h-4" /> },
  contradicted: { label: 'Contradicted', cls: 'text-[#D12B1F] bg-[#D12B1F]/10', icon: <XCircle className="w-4 h-4" /> },
  unverified: { label: 'Not verified', cls: 'text-[#5A6472] bg-[#E8ECF1]', icon: <HelpCircle className="w-4 h-4" /> },
};

const platformIcon = (platform?: string) => {
  switch (platform) {
    case 'Reddit':
      return <MessageSquare className="w-4 h-4 text-[#FF4500]" />;
    case 'YouTube':
      return <Video className="w-4 h-4 text-[#FF0000]" />;
    case 'Google News':
      return <Newspaper className="w-4 h-4 text-[#14181F]" />;
    case 'Indian Railways':
      return <Train className="w-4 h-4 text-[#0F8F47]" />;
    default:
      return <Globe className="w-4 h-4 text-[#5A6472]" />;
  }
};

export const IncidentDetailDrawer: React.FC<IncidentDetailDrawerProps> = ({ incident, onClose, onSelectRelatedIncident, onChanged, onFollow }) => {
  const [activeTab, setActiveTab] = useState<Tab>('overview');
  const [reviewer, setReviewerState] = useState(getReviewer());
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  const toast = useToast();

  // Esc closes the panel, as people expect from a side panel
  useEffect(() => {
    const on = (e: KeyboardEvent) => e.key === 'Escape' && onClose();
    window.addEventListener('keydown', on);
    return () => window.removeEventListener('keydown', on);
  }, [onClose]);

  if (!incident) return null;
  const isCritical = incident.severity === 'CRITICAL';
  const supported = incident.claims.filter((c) => c.status === 'supported').length;

  const act = async (action: 'confirm' | 'reject' | 'resolve' | 'keep_pending') => {
    let reason = '';
    if (action === 'reject') {
      reason = window.prompt('Why is this incident being rejected? (required, recorded in the audit log)') ?? '';
      if (!reason.trim()) return;
    }
    if (action === 'resolve' && !window.confirm('Mark this incident as resolved? It will leave the active list and stop counting as ongoing.')) return;
    setReviewer(reviewer);
    setBusy(true);
    const res = await reviewAction(incident.rawId, action, reason);
    setBusy(false);
    setMessage(res.message);
    toast(res.message, res.ok ? 'ok' : 'error');
    if (res.ok) onChanged?.();
  };

  const tabs: { id: Tab; label: string }[] = [
    { id: 'overview', label: 'Overview' },
    { id: 'verification', label: `Verification (${supported}/${incident.claims.length})` },
    { id: 'ai', label: 'Automated reading' },
    { id: 'evidence', label: `Evidence (${incident.evidence.length})` },
    { id: 'related', label: `Related (${incident.relatedIncidents.length})` },
    { id: 'timeline', label: 'Timeline' },
  ];

  return (
    <div role="dialog" aria-label={`Incident ${incident.id}: ${incident.title}`} className="no-print fixed inset-y-0 right-0 w-full max-w-2xl bg-[#FFFFFF] border-l border-[#DDE2E8] shadow-2xl z-[520] flex flex-col overflow-hidden">
      <div className="p-4 lg:p-5 bg-[#FFFFFF] border-b border-[#DDE2E8] flex items-center justify-between shrink-0">
        <div className="flex items-center gap-2.5 flex-wrap">
          <span className="font-mono text-sm font-bold text-[#14181F] bg-[#E8ECF1] px-2.5 py-1 rounded-sm">#{incident.id}</span>
          <DataLabelBadge label={incident.dataOrigin} size="sm" />
          <span className={`text-xs font-semibold px-2.5 py-1 rounded-sm ${isCritical ? 'text-[#D12B1F] bg-[#D12B1F]/10' : 'text-[#C77700] bg-[#C77700]/10'}`}>
            {incident.severity}
          </span>
          <span className={`text-xs font-semibold px-2.5 py-1 rounded-sm ${VERIFICATION_STYLE[incident.verificationStatus]}`}>
            {VERIFICATION_LABEL[incident.verificationStatus]}
          </span>
          {incident.publishers.length > 0 && <span className="text-xs text-[#5A6472]">Reported by {incident.publishers.length} publisher{incident.publishers.length === 1 ? '' : 's'}</span>}
        </div>
        <PinButton incident={incident} className="ml-auto" />
        <button
          onClick={() => {
            navigator.clipboard?.writeText(`${window.location.origin}${window.location.pathname}#/incident/${incident.id}`);
            toast('Link copied. Anyone with access to this dashboard can open this incident.');
          }}
          aria-label="Copy link to this incident"
          title="Copy link to this incident"
          className="mr-1 flex items-center gap-1.5 px-2 py-1.5 text-xs text-[#5A6472] hover:text-[#14181F] hover:bg-[#F3F5F8] transition-colors"
        >
          <Link2 className="w-4 h-4" />
          Copy link
        </button>
        <button onClick={onClose} aria-label="Close" className="p-1.5 rounded-sm text-[#5A6472] hover:text-[#14181F] hover:bg-[#F3F5F8] transition-colors">
          <X className="w-5 h-5" />
        </button>
      </div>

      <div className="p-5 lg:p-6 border-b border-[#DDE2E8] bg-[#FFFFFF] shrink-0">
        <span className="text-xs font-semibold text-[#14181F] block mb-1">{[incident.category, incident.kind === 'service_issue' && 'Service complaint', incident.feedOnly && 'Railway record via RailRadar', incident.longDistance && 'Long-distance train', dateRange(incident.startDate, incident.endDate)].filter(Boolean).join(' · ')}</span>
        <h2 className="text-lg lg:text-xl font-bold text-[#14181F] leading-snug">{incident.title}</h2>
        <Description key={incident.id} facts={incident.facts} />
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 mt-2 text-sm text-[#5A6472]">
          <span className="flex items-center gap-1.5 text-[#14181F] font-semibold">
            <MapPin className="w-4 h-4 text-[#14181F]" />
            {incident.location}
          </span>
          {incident.authority && (
            <>
              <span>·</span>
              <span>{incident.zone}</span>
            </>
          )}
          <span>·</span>
          <span className="flex items-center gap-1">
            <Clock className="w-3.5 h-3.5 shrink-0" />
            <span>{incident.dayNote && <><strong className="text-[#14181F]">{incident.dayNote}</strong>{incident.daySource && <> (<a href={incident.daySource.url} target="_blank" rel="noreferrer" className="underline text-[#14181F]">{incident.daySource.name}</a>)</>} · </>}First reported {incident.firstDetected} ({ago(incident.firstDetectedAt)}) · latest {incident.latestReport}</span>
          </span>
          {incident.announced && (
            <>
              <span>·</span>
              <span title={incident.announced.changes.join(' → ')}>
                Announced beforehand, {incident.announced.on}
                {incident.announced.url && <>, <a href={incident.announced.url} target="_blank" rel="noreferrer" className="underline text-[#14181F]">notice</a></>}
              </span>
            </>
          )}
        </div>
      </div>

      <div className="flex items-center px-5 lg:px-6 bg-[#F3F5F8] border-b border-[#DDE2E8] gap-1 overflow-x-auto shrink-0 select-none">
        {tabs.map((tab) => (
          <button
            key={tab.id}
            onClick={() => setActiveTab(tab.id)}
            className={`py-3 px-2.5 text-sm font-medium whitespace-nowrap border-b-2 transition-colors ${
              activeTab === tab.id ? 'text-[#14181F] border-[#FFC20E] font-bold' : 'text-[#5A6472] border-transparent hover:text-[#14181F]'
            }`}
          >
            {tab.label}
          </button>
        ))}
      </div>

      <div className="flex-1 overflow-y-auto p-5 lg:p-6 space-y-6">
        {activeTab === 'overview' && (
          <div className="space-y-5">
            {incident.facts && <FactsBlock facts={incident.facts} place={incident.location} />}
            {incident.notice?.nature === 'notice' && (
              <section aria-label="Official notice" className="p-4 bg-[#F3F5F8] border border-[#DDE2E8] rounded-sm text-sm">
                <span className="font-bold text-[#14181F]">Official notice</span>
                <p className="text-xs text-[#5A6472]">{incident.notice.why}. If that is wrong, change "Planned or not" under Action.</p>
                <NoticeDetails notice={incident.notice} />
              </section>
            )}
            <CopyButton text={() => messageOf(incident)} label="Copy for WhatsApp" />
            <div className="grid grid-cols-3 gap-3.5">
              <div className="p-4 bg-[#F3F5F8] border border-[#DDE2E8] rounded-sm">
                <span className="text-xs text-[#5A6472] font-medium block">Priority</span>
                <span className="text-2xl font-bold text-[#14181F] mt-1 block">
                  {incident.priorityScore}
                  <span className="text-xs font-normal text-[#5A6472]">/100</span>
                </span>
              </div>
              <div className="p-4 bg-[#F3F5F8] border border-[#DDE2E8] rounded-sm">
                <span className="text-xs text-[#5A6472] font-medium block">Verification confidence</span>
                <span className="text-2xl font-bold text-[#0F8F47] mt-1 block">{incident.confidenceScore}%</span>
              </div>
              <div className="p-4 bg-[#F3F5F8] border border-[#DDE2E8] rounded-sm">
                <span className="text-xs text-[#5A6472] font-medium block">Reports</span>
                <span className="text-2xl font-bold text-[#14181F] mt-1 block">{incident.relatedReportCount}</span>
              </div>
            </div>

            {incident.severityWhy && (
              <p className="text-sm text-[#14181F]"><strong>Why this level.</strong> {incident.severityWhy}. <span className="text-[#5A6472]">How sure we are is separate, under “Why this status”.</span></p>
            )}

            <div className="p-4 lg:p-5 bg-[#FFFFFF] border border-[#DDE2E8] rounded-sm space-y-2">
              <span className="text-sm font-bold text-[#14181F]">Summary</span>
              <p className="text-sm md:text-base text-[#14181F] leading-relaxed">{incident.aiInterpretation.extractedComplaint}</p>
            </div>

            <ActionBlock incident={incident} onChanged={onChanged} />

            <SeverityAssessment id={incident.id} />
            {incident.coordinates && (
              <>
                <RightNow id={incident.id} />
                <WardInfo id={incident.id} />
                <RainCheck id={incident.id} category={incident.categoryRaw} />
                <BusCheck id={incident.id} />
              </>
            )}

            <div className="p-4 lg:p-5 bg-[#F3F5F8] border border-[#DDE2E8] rounded-sm space-y-2 text-sm">
              <span className="text-sm font-bold text-[#14181F]">Why this status</span>
              <p className="text-[#14181F]">{incident.verifyReason || 'Checking other sources…'}</p>
              {incident.trustParts.length > 0 && (
                <p className="text-xs text-[#5A6472] flex flex-wrap gap-x-3 gap-y-1">
                  {incident.trustParts.map((t) => (
                    <span key={t.name} title={t.note || undefined}>
                      {t.name}: <strong className={t.state === 'confirmed' ? 'text-[#0F8F47]' : t.state === 'disputed' ? 'text-[#C77700]' : 'text-[#14181F]'}>{t.state}</strong>
                    </span>
                  ))}
                </p>
              )}
              <p className="text-xs text-[#5A6472]">
                {incident.relatedReportCount} report{incident.relatedReportCount === 1 ? '' : 's'} from {incident.authorCount} author{incident.authorCount === 1 ? '' : 's'}.
              </p>
              <Publishers list={incident.publishers} />
              <ReachLine reach={incident.reach} />
              <TimetableLine t={incident.timetable} />
            </div>
            <WorkPlanned list={incident.workPlanned} />

            <div className="grid grid-cols-2 gap-3 text-sm">
              <div className="p-3.5 border border-[#DDE2E8] rounded-sm">
                <span className="text-xs text-[#5A6472] block">Current status</span>
                <strong className="text-[#14181F] first-letter:uppercase inline-block">{statusText(incident.statusLabel)}</strong>
                {incident.freshness && <span className="text-xs text-[#5A6472] block">{incident.freshness.label}, last report {ago(incident.lastSeenAt)}</span>}
              </div>
              <div className="p-3.5 border border-[#DDE2E8] rounded-sm">
                <span className="text-xs text-[#5A6472] block">Impact</span>
                <strong className="text-[#14181F] capitalize">{incident.impact?.level ?? 'not assessed'}</strong>
                {incident.impact && incident.impact.factors.length > 0 && <span className="text-xs text-[#5A6472] block">{incident.impact.factors.join(', ')}</span>}
              </div>
              {incident.direction && (
                <div className="p-3.5 border border-[#DDE2E8] rounded-sm">
                  <span className="text-xs text-[#5A6472] block">Direction</span>
                  <strong className="text-[#14181F]">{incident.direction}</strong>
                </div>
              )}
              {incident.cause && (
                <div className="p-3.5 border border-[#DDE2E8] rounded-sm">
                  <span className="text-xs text-[#5A6472] block">Stated cause</span>
                  <strong className="text-[#14181F]">{incident.cause}</strong>
                </div>
              )}
              {incident.trendLabel && (
                <div className="p-3.5 border border-[#DDE2E8] rounded-sm">
                  <span className="text-xs text-[#5A6472] block">Trend</span>
                  <strong className="text-[#14181F] capitalize">{incident.trendLabel}</strong>
                </div>
              )}
              {incident.escalation && (
                <div className="p-3.5 border border-[#D12B1F]/40 rounded-sm">
                  <span className="text-xs text-[#D12B1F] block">Escalation</span>
                  <strong className="text-[#14181F]">{incident.escalation}</strong>
                </div>
              )}
            </div>
          </div>
        )}

        {activeTab === 'verification' && (
          <div className="space-y-4 text-sm">
            <p className="text-xs md:text-sm text-[#5A6472]">
              The incident is split into claims. Each one is checked against other sources from around the same time. A post never supports its own claim.
              {incident.completeness != null && <> Evidence completeness: <strong className="text-[#14181F]">{Math.round(incident.completeness * 100)}%</strong>.</>}
            </p>
            {incident.claims.length === 0 && <p className="p-5 text-center bg-[#F3F5F8] border border-[#DDE2E8] rounded-sm text-[#5A6472]">Claim checks have not run yet for this incident.</p>}
            {incident.claims.map((c) => {
              const st = CLAIM_STATUS[c.status];
              return (
                <div key={c.claim} className="p-4 bg-[#FFFFFF] border border-[#DDE2E8] rounded-sm space-y-2">
                  <div className="flex items-center justify-between gap-3">
                    <span className="font-bold text-[#14181F]">{CLAIM_NAME[c.claim]}</span>
                    <span className={`flex items-center gap-1.5 text-xs font-semibold px-2.5 py-1 rounded-sm ${st.cls}`}>
                      {st.icon}
                      {st.label} · {Math.round(c.confidence * 100)}%
                    </span>
                  </div>
                  <p className="text-xs text-[#5A6472] break-words">Claimed: “{c.claimed}”</p>
                  <p className="text-sm text-[#14181F]">{c.note}</p>
                  {c.supporting.map((q, i) => (
                    <p key={`s${i}`} className="text-xs bg-[#0F8F47]/5 border border-[#0F8F47]/20 rounded-sm p-2 text-[#14181F]">
                      <strong className="text-[#0F8F47]">Supported by {q.name || sourceName(q.source)}:</strong> “{q.quote || q.text.slice(0, 140)}”
                      <SourceLink time={q.time} url={q.url} />
                      <NotSupport incident={incident} url={q.url} name={q.name || sourceName(q.source)} onChanged={onChanged} />
                    </p>
                  ))}
                  {c.contradicting.map((q, i) => (
                    <p key={`c${i}`} className="text-xs bg-[#D12B1F]/5 border border-[#D12B1F]/20 rounded-sm p-2 text-[#14181F]">
                      <strong className="text-[#D12B1F]">Contradicted by {q.name || sourceName(q.source)}:</strong> “{q.quote || q.text.slice(0, 140)}”
                      <SourceLink time={q.time} url={q.url} />
                      <NotSupport incident={incident} url={q.url} name={q.name || sourceName(q.source)} onChanged={onChanged} />
                    </p>
                  ))}
                </div>
              );
            })}
          </div>
        )}

        {activeTab === 'ai' && (
          <div className="space-y-5 text-sm">
            <div className="p-5 bg-[#FFFFFF] border border-[#DDE2E8] rounded-sm space-y-4">
              <div>
                <span className="text-sm font-bold text-[#14181F] block mb-1">Report as received</span>
                <p className="text-sm md:text-base text-[#14181F] bg-[#F3F5F8] p-4 rounded-sm leading-relaxed border border-[#DDE2E8]">
                  “{incident.evidence[0]?.sourceText ?? incident.aiInterpretation.extractedComplaint}”
                </p>
              </div>
              <div className="grid grid-cols-2 gap-4 pt-2">
                <div>
                  <span className="text-xs text-[#5A6472] block">Detected language</span>
                  <span className="text-sm font-semibold text-[#14181F]">{incident.aiInterpretation.detectedLanguage}</span>
                </div>
                <div>
                  <span className="text-xs text-[#5A6472] block">Sentiment</span>
                  <span className="text-sm font-semibold text-[#14181F]">{incident.aiInterpretation.infrastructureSentiment}</span>
                </div>
                <div>
                  <span className="text-xs text-[#5A6472] block">Classification</span>
                  <span className="text-sm font-semibold text-[#14181F]">{incident.aiInterpretation.classification}</span>
                </div>
                <div>
                  <span className="text-xs text-[#5A6472] block">Location extracted</span>
                  <span className="text-sm font-semibold text-[#14181F]">{incident.aiInterpretation.locationExtraction}</span>
                </div>
                <div className="col-span-2">
                  <span className="text-xs text-[#5A6472] block">Duplicates merged</span>
                  <span className="text-sm font-semibold text-[#14181F]">
                    {incident.aiInterpretation.duplicateDetectionCount} copied or reposted post{incident.aiInterpretation.duplicateDetectionCount === 1 ? '' : 's'} merged into this record
                  </span>
                </div>
              </div>
            </div>
          </div>
        )}

        {activeTab === 'evidence' && (
          <div className="space-y-4 text-sm">
            <p className="text-xs md:text-sm text-[#5A6472]">Every post and feed record behind this incident, with a link to the original.</p>
            <TakenOut incident={incident} onFollow={onFollow} />
            {incident.evidence.map((ev) => (
              <div key={ev.id} className="p-4 lg:p-5 bg-[#FFFFFF] border border-[#DDE2E8] rounded-sm space-y-3">
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2.5 min-w-0">
                    {platformIcon(ev.sourcePlatform)}
                    <span className="font-bold text-sm text-[#14181F] truncate">{ev.sourceName}</span>
                    <DataLabelBadge label={ev.dataOrigin} size="sm" />
                  </div>
                  <span className="text-xs text-[#5A6472] shrink-0">{ev.publishedAt}</span>
                </div>
                <p className="text-sm text-[#14181F] bg-[#F3F5F8] p-3.5 rounded-sm leading-relaxed italic border border-[#DDE2E8] break-words">“{ev.sourceText}”</p>
                {ev.imageUrl && <img src={ev.imageUrl} alt="Attached to the post" className="max-h-64 rounded-sm border border-[#DDE2E8] object-contain" loading="lazy" />}
                <div className="flex flex-wrap items-center justify-end text-xs pt-1 border-t border-[#DDE2E8] gap-2">
                  <NotThisIncident incident={incident} report={ev} onFollow={onFollow} />
                  {ev.sourceUrl?.startsWith('http') && (
                    <a href={ev.sourceUrl} target="_blank" rel="noreferrer" className="text-[#14181F] hover:underline font-semibold flex items-center gap-1 shrink-0">
                      <span>Open original</span>
                      <ExternalLink className="w-3.5 h-3.5" />
                    </a>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}

        {activeTab === 'related' && (
          <div className="space-y-3 text-sm">
            <p className="text-xs md:text-sm text-[#5A6472]">Other active incidents within 1.5 km:</p>
            {incident.relatedIncidents.length > 0 ? (
              incident.relatedIncidents.map((rel) => (
                <div
                  key={rel.id}
                  onClick={() => onSelectRelatedIncident?.(rel.id)}
                  className="p-4 bg-[#FFFFFF] border border-[#DDE2E8] rounded-sm hover:border-[#FFC20E] transition-all cursor-pointer flex items-center justify-between"
                >
                  <div>
                    <span className="font-mono text-xs text-[#14181F] font-bold">#{rel.id}</span>
                    <h3 className="font-bold text-sm md:text-base text-[#14181F] mt-0.5">{rel.title}</h3>
                    <span className="text-xs text-[#5A6472] mt-1 block">
                      {rel.link && <strong className="text-[#14181F]">{rel.link === 'same' ? 'Possibly the same event' : rel.link === 'cause' ? 'Related: probably a cause of this' : 'Related: probably caused by this'} · </strong>}
                      {rel.locality}{rel.distanceMeters != null && ` · ~${rel.distanceMeters} m away`}
                    </span>
                  </div>
                  <ChevronRight className="w-5 h-5 text-[#5A6472]" />
                </div>
              ))
            ) : (
              <p className="text-sm text-[#5A6472] p-6 text-center bg-[#F3F5F8] rounded-sm border border-[#DDE2E8]">No other active incidents nearby.</p>
            )}
          </div>
        )}

        {activeTab === 'timeline' && (
          <div className="space-y-5 text-sm">
            <h3 className="font-bold text-sm md:text-base text-[#14181F] flex items-center gap-2">
              <History className="w-4 h-4 text-[#14181F]" />
              What happened, in order
            </h3>
            <div className="relative pl-6 space-y-6 before:absolute before:left-2.5 before:top-2 before:bottom-2 before:w-0.5 before:bg-[#DDE2E8]">
              {incident.timeline.map((item, idx) => (
                <div key={idx} className="relative">
                  <div className="absolute -left-6 top-1 w-3 h-3 rounded-full bg-[#FFC20E] ring-4 ring-[#FFFFFF]" />
                  <div>
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="font-bold text-sm text-[#14181F]">{item.timestamp}</span>
                      <span className="text-xs text-[#5A6472]">· {item.actor}</span>
                    </div>
                    <p className="text-sm text-[#5A6472] mt-1 leading-relaxed break-words">{item.event}</p>
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* Reviewer decision: the AI proposes, a person decides. Same endpoint and audit log as the classic review page. */}
      <div className="p-4 bg-[#FFFFFF] border-t border-[#DDE2E8] shrink-0 space-y-2">
        <div className="flex items-center justify-between gap-3 text-xs text-[#5A6472]">
          <span>
            Review: <strong className="text-[#14181F] first-letter:uppercase inline-block">{incident.reviewStatus === 'pending' ? 'Not checked by staff' : incident.reviewStatus}</strong>
            {incident.reviewedBy ? ` by ${incident.reviewedBy}` : ''}
          </span>
          <input
            value={reviewer}
            onChange={(e) => setReviewerState(e.target.value)}
            onBlur={() => setReviewer(reviewer)}
            placeholder="Your name (required)"
            className="px-2.5 py-1.5 border border-[#DDE2E8] rounded-sm text-xs w-44 outline-none focus:border-[#FFC20E]"
          />
        </div>
        <div className="flex items-center gap-2">
          <button disabled={busy} onClick={() => act('confirm')} className="flex-1 px-3 py-2 rounded-sm text-xs font-semibold bg-[#0F8F47] text-white hover:opacity-90 disabled:opacity-50">
            Confirm
          </button>
          <button disabled={busy} onClick={() => act('resolve')} className="flex-1 px-3 py-2 rounded-sm text-xs font-semibold bg-[#FFC20E] text-[#14181F] hover:opacity-90 disabled:opacity-50">
            Mark resolved
          </button>
          <button disabled={busy} onClick={() => act('keep_pending')} className="flex-1 px-3 py-2 rounded-sm text-xs font-semibold border border-[#DDE2E8] text-[#14181F] hover:bg-[#F3F5F8] disabled:opacity-50">
            Keep pending
          </button>
          <button disabled={busy} onClick={() => act('reject')} className="flex-1 px-3 py-2 rounded-sm text-xs font-semibold bg-[#D12B1F] text-white hover:opacity-90 disabled:opacity-50">
            Reject
          </button>
        </div>
        {message && <p className="text-xs text-[#5A6472]">{message}</p>}
      </div>
    </div>
  );
};
