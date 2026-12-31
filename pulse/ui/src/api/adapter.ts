/**
 * Turns what the Chennai Mobility Pulse backend returns (/incidents, /api/map/clusters ...) into the shapes the UI components
 * use. Nothing here invents data: a field the backend does not have is left empty (or the UI hides it).
 */
import {
  ClaimCheck,
  DataOrigin,
  EvidenceRecord,
  Hotspot,
  Incident,
  IncidentFacts,
  IncidentTimelineEvent,
  TrustPart,
  LifecycleStatus,
  RelatedIncidentSummary,
  SeverityLevel,
  SourcePlatform,
  VerificationStatus,
  OfficialAction,
  TakenOutReport,
  PlannedWork,
  Reach,
  Timetable,
} from '../types/mobility';
import { mainOf, pairLabel, shortLabel } from './Categories';

// ---------------------------------------------------------------- backend shapes (only the fields we read)
export interface BackendReport {
  source: string;
  source_id?: string;
  text: string;
  url?: string;
  posted_at?: string;
  image_url?: string | null;
  relation?: string | null;
  similarity?: number | null;
  analysis?: { language?: string; sentiment?: string; relevance?: number; [k: string]: unknown };
}

export interface BackendIncident {
  id: number;
  category: string;
  main_category?: string | null;
  sub_category?: string | null;
  category_note?: string | null;
  long_distance?: number;
  related?: { id: number; role: 'cause' | 'effect' | 'same' }[];
  place: string;
  lat: number | null;
  lon: number | null;
  kind?: string | null;
  scope?: string | null;
  line_id?: string | null;
  route_no?: string | null;
  from_stop?: string | null;
  to_stop?: string | null;
  start_date?: string | null;
  end_date?: string | null;
  /** this incident in the record of the chosen date */
  day?: { date: string; state: 'new' | 'continuing' | 'reopened' | 'cleared' | 'resolved' | 'earlier'; day_no: number; source?: { name: string; url: string } | null; /** when it happened, if it was reported on a later date */ happened?: string; n_reports: number; first_report: string | null; last_report: string | null; added_at: string | null } | null;
  /** the notice that announced it beforehand */
  notice?: Incident['notice'];
  planned?: { start_date: string | null; end_date: string | null; announced_at: string; sources: { source: string; url: string; text: string | null }[]; history: { at: string; what: string }[] } | null;
  first_seen: string;
  last_seen: string;
  n_reports: number;
  n_sources: number;
  n_independent?: number;
  publishers?: { name: string; url: string | null }[];
  reach?: Reach;
  timetable?: Timetable | null;
  work_planned?: PlannedWork[];
  facts?: IncidentFacts | null;
  radius_m?: number | null;
  severity: number;
  severity_band: string;
  authority?: string;
  verification: string;
  trust?: { level: string; label: string; why: string; parts: TrustPart[]; voices: number };
  verify_reason?: string | null;
  verify_confidence?: number | null;
  completeness?: number | null;
  summary?: string;
  status?: string;
  status_note?: string;
  direction?: string | null;
  cause?: string | null;
  language?: string;
  escalation?: string | null;
  review_status?: string;
  reviewed_by?: string | null;
  reports: BackendReport[];
  feed_only: boolean;
  pinned?: number;
  claims?: {
    claim: ClaimCheck['claim'];
    claimed: string;
    status: ClaimCheck['status'];
    confidence: number;
    note: string;
    supporting?: { source: string; name?: string | null; text?: string; quote?: string; url?: string | null; time?: string | null }[];
    contradicting?: { source: string; name?: string | null; text?: string; quote?: string; url?: string | null; time?: string | null }[];
  }[];
  evidence_log?: { at: string; n_reports: number; n_independent: number; verification: string; confidence: number | null }[];
  freshness?: { label: string; score: number; age_min: number };
  trend?: { label: string } | null;
  impact?: { level: string; factors: string[] };
  rank?: number;
  taken_out?: TakenOutReport[];
  severity_why?: { text: string; band: string } | null;
  priority_set?: boolean;
  action?: OfficialAction | null;
}

// ---------------------------------------------------------------- small maps and formatters
const PLATFORM: Record<string, { label: string; platform: SourcePlatform; type: EvidenceRecord['sourceType'] }> = {
  reddit: { label: 'Reddit post', platform: 'Reddit', type: 'Social Discussion' },
  youtube: { label: 'YouTube comment', platform: 'YouTube', type: 'Social Discussion' },
  weather: { label: 'Rainfall (Open-Meteo)', platform: 'Open-Meteo', type: 'Traffic Feed' },
  bus: { label: 'MTC bus speeds, via reclaim.city', platform: 'MTC buses', type: 'Traffic Feed' },
  news: { label: 'News', platform: 'Google News', type: 'News Wire' },
  railway: { label: 'Railway record via RailRadar', platform: 'Indian Railways', type: 'Traffic Feed' },
  mastodon: { label: 'Mastodon post', platform: 'Mastodon', type: 'Social Discussion' },
  bluesky: { label: 'Bluesky post', platform: 'Bluesky', type: 'Social Discussion' },
  telegram: { label: 'Telegram post', platform: 'Telegram', type: 'Social Discussion' },
  official: { label: 'Official notice', platform: 'Official advisory', type: 'Government Portal' },
  citizen: { label: 'Report typed into the dashboard', platform: 'Typed report', type: 'Citizen App' },
  demo: { label: 'Simulated report', platform: 'Demo history', type: 'Citizen App' },
};

const SEVERITY: Record<string, SeverityLevel> = { low: 'LOW', medium: 'MEDIUM', high: 'HIGH', critical: 'CRITICAL' };

const VERIFICATION: Record<string, VerificationStatus> = {
  confirmed: 'AGENCY_CONFIRMED',
  strong: 'CORROBORATED',
  likely: 'LIKELY',
  one: 'UNVERIFIED',
  old: 'OLD_NEWS',
  conflicting: 'CONFLICTING',
  rejected: 'REJECTED',
  pending: 'PENDING',
};

export const VERIFICATION_LABEL: Record<VerificationStatus, string> = {
  AGENCY_CONFIRMED: 'Confirmed',
  CORROBORATED: 'Strong',
  LIKELY: 'Likely',
  UNVERIFIED: 'One report',
  OLD_NEWS: 'Old news',
  PENDING: 'Not checked yet',
  CONFLICTING: 'Conflicting',
  REJECTED: 'Rejected',
};

/** Severity as people read it, and its colours: the same hues as the map markers, darker for text so that it stays readable. */
export const SEVERITY_LABEL: Record<Incident['severity'], string> = { CRITICAL: 'Critical', HIGH: 'High', MEDIUM: 'Medium', LOW: 'Low' };
export const SEVERITY_STYLE: Record<Incident['severity'], string> = {
  CRITICAL: 'text-[#B3201A] bg-[#D12B1F]/12',
  HIGH: 'text-[#A83C08] bg-[#E0540F]/12',
  MEDIUM: 'text-[#8A5200] bg-[#C77700]/12',
  LOW: 'text-[#0B6B35] bg-[#0F8F47]/12',
};
export const SEVERITY_EDGE: Record<Incident['severity'], string> = {
  CRITICAL: 'border-l-[#D12B1F]',
  HIGH: 'border-l-[#E0540F]',
  MEDIUM: 'border-l-[#C77700]',
  LOW: 'border-l-[#0F8F47]',
};

/** Colour classes for a verification status, shared by every component that shows one. */
export const VERIFICATION_STYLE: Record<VerificationStatus, string> = {
  AGENCY_CONFIRMED: 'text-[#1D6FE0] bg-[#1D6FE0]/10',
  CORROBORATED: 'text-[#0F8F47] bg-[#0F8F47]/10',
  LIKELY: 'text-[#0F8F47] bg-[#FFFFFF] border border-[#0F8F47]/40',
  UNVERIFIED: 'text-[#5A6472] bg-[#EFEFF3]',
  OLD_NEWS: 'text-[#5A6472] bg-[#EFEFF3]',
  PENDING: 'text-[#5A6472] bg-[#FFFFFF] border border-[#C9D0D9]',
  CONFLICTING: 'text-[#C77700] bg-[#C77700]/10',
  REJECTED: 'text-[#D12B1F] bg-[#D12B1F]/10',
};

/** Readable name for a backend source id, e.g. "railway" -> its label. */
export const sourceName = (raw: string) => {
  const p = PLATFORM[raw];
  return p ? p.platform : raw;
};

/** The backend explains itself in sentences like "3 independent reports agree". The dashboard shows them without the word. */
// null, not only undefined: an incident has no reason yet during the seconds before its first verification
export const noIndependent = (t?: string | null): string => (t ?? '').replace(/\bindependent\s+/gi, '');

export const isSolid = (v: VerificationStatus) => v === 'LIKELY' || v === 'CORROBORATED' || v === 'AGENCY_CONFIRMED';

export const fmtTime = (iso?: string | null) =>
  iso
    ? new Date(iso).toLocaleString('en-IN', {
        day: '2-digit',
        month: 'short',
        hour: '2-digit',
        minute: '2-digit',
        hour12: true,
        timeZone: 'Asia/Kolkata',
      })
    : '';

export const ago = (iso?: string | null) => {
  if (!iso) return '';
  const m = Math.round((Date.now() - new Date(iso).getTime()) / 60000);
  return m < 1 ? 'just now' : m < 60 ? `${m} min ago` : m < 1440 ? `${Math.round(m / 60)} h ago` : `${Math.round(m / 1440)} d ago`;
};

/** "29 Dec, 4:26 pm", always Chennai time */
export const clock = (iso: string) =>
  new Date(iso).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit', hour12: true, timeZone: 'Asia/Kolkata' });

/** Status words as shown on screen */
export const statusText = (s: string) => (s === 'needs_check' ? 'Needs a check' : s.replace(/_/g, ' '));

const isSimulatedReport = (r: BackendReport) =>
  r.source === 'demo' || /\[SIMULATED|\[DEMO/i.test(r.text || '');

const isYouTube = (r: BackendReport) => r.source === 'youtube' || /youtube\.com|youtu\.be/.test(r.url || '');

const haversine = (a: [number, number] | null, b: [number, number] | null) => {
  if (!a || !b) return Infinity;
  const R = 6371000;
  const rad = (x: number) => (x * Math.PI) / 180;
  const dLat = rad(b[0] - a[0]);
  const dLon = rad(b[1] - a[1]);
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(rad(a[0])) * Math.cos(rad(b[0])) * Math.sin(dLon / 2) ** 2;
  return 2 * R * Math.asin(Math.sqrt(h));
};

// ---------------------------------------------------------------- one incident
function toEvidence(inc: BackendIncident, r: BackendReport, idx: number): EvidenceRecord {
  const p = PLATFORM[r.source] ?? { label: r.source, platform: 'Reddit' as SourcePlatform, type: 'Social Discussion' as const };
  const lang = (r.analysis?.language ?? inc.language ?? 'english').toLowerCase();
  const platform: SourcePlatform = isYouTube(r) && r.source === 'news' ? 'YouTube' : p.platform;
  const copy = r.relation && r.relation !== 'original';
  return {
    id: `${inc.id}-${idx}`,
    source: r.source,
    sourceId: r.source_id,
    sourceText: r.text,
    sourceName:
      isYouTube(r) && r.source === 'news'
        ? 'YouTube news-video headline'
        : r.source === 'demo' && /\[SIMULATED/.test(r.text || '')
          ? 'Agency advisory (simulated)'
          : p.label,
    sourcePlatform: platform,
    sourceType: p.type,
    publishedAt: fmtTime(r.posted_at),
    sourceUrl: r.url || '',
    language: lang === 'tamil' ? 'Tamil' : lang === 'english' ? 'English' : 'Tanglish',
    verificationStatus:
      r.source === 'railway'
        ? 'Rail data feed'
        : copy
          ? `Copy of an earlier post (${Math.round(r.similarity ?? 0)}% similar)`
          : 'Original report',
    dataOrigin: isSimulatedReport(r) ? 'SIMULATED DATA' : 'REAL DATA',
    mediaType: r.image_url ? 'photo' : 'text_only',
    imageUrl: r.image_url || undefined,
  };
}

function toTimeline(inc: BackendIncident): IncidentTimelineEvent[] {
  const ev: { at: string; item: IncidentTimelineEvent }[] = [];
  ev.push({
    at: inc.first_seen,
    item: { timestamp: fmtTime(inc.first_seen), event: `First detected as ${shortLabel(inc.sub_category ?? inc.category)}${placed(inc)}`, actor: 'System', type: 'detection' },
  });
  inc.reports.slice(0, 12).forEach((r) => {
    if (!r.posted_at) return;
    const p = PLATFORM[r.source];
    ev.push({
      at: r.posted_at,
      item: {
        timestamp: fmtTime(r.posted_at),
        event: `${r.relation && r.relation !== 'original' ? 'Copy' : 'Report'}: "${r.text.slice(0, 110)}${r.text.length > 110 ? '…' : ''}"`,
        actor: p?.label ?? r.source,
        type: 'report',
      },
    });
  });
  let prev = '';
  (inc.evidence_log ?? []).forEach((e) => {
    const label = `${e.verification}:${e.n_reports}`;
    if (label === prev) return;
    prev = label;
    ev.push({
      at: e.at,
      item: {
        timestamp: fmtTime(e.at),
        event: `Verification: ${e.verification} (${e.n_reports} report${e.n_reports === 1 ? '' : 's'}${e.confidence != null ? `, confidence ${Math.round(e.confidence * 100)}%` : ''})`,
        actor: 'Verification engine',
        type: 'verification',
      },
    });
  });
  (inc.taken_out ?? []).forEach((t) => {
    const out = t.was_in === inc.id;
    const where = t.mode === 'not_mobility' ? 'set aside, not a mobility problem' : out ? `now in #${t.went_to}` : `it was in #${t.was_in}`;
    const said = (event: string, at: string) => ev.push({ at, item: { timestamp: fmtTime(at), event, actor: t.actor, type: 'action' } });
    said(`${out ? 'Report taken out' : 'Report moved here'}: "${t.text}" (${where})${t.reason ? `. ${t.reason}` : ''}`, t.at);
    if (t.undone_at) said(`Undone: "${t.text}" was put back in #${t.was_in}`, t.undone_at);
  });
  if (inc.status_note) {
    ev.push({ at: inc.last_seen, item: { timestamp: fmtTime(inc.last_seen), event: inc.status_note, actor: 'Status tracker', type: 'action' } });
  }
  return ev.sort((a, b) => new Date(a.at).getTime() - new Date(b.at).getTime()).map((x) => x.item);
}

/** The reason for the level in words. A closed day keeps the level it was closed with, so the two can differ: then both are said. */
function whySevere(inc: BackendIncident): string | undefined {
  const w = inc.severity_why;
  if (!w) return undefined;
  if (inc.priority_set) return `${inc.severity_band}, set by an official. Worked out: ${w.text}`;
  return w.band === inc.severity_band ? w.text : `${inc.severity_band} is what was recorded for this day. By the present rule it would be ${w.text}`;
}

/** "at Saidapet, route 21G", or ", Beach – Tambaram" and ", Whole network" for a problem without one place */
const placed = (inc: BackendIncident) =>
  inc.facts?.unplaced ? ` on ${inc.place}` : (inc.scope ?? 'point') === 'point' ? ` at ${inc.place}${inc.route_no ? `, route ${inc.route_no}` : ''}` : `, ${inc.place}`;

/** "27 Dec to 3 Jan", or '' when no date was given */
export const dateRange = (a?: string | null, b?: string | null) => {
  const f = (d: string) => new Date(`${d}T00:00:00+05:30`).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', timeZone: 'Asia/Kolkata' });
  return a && b ? (a === b ? f(a) : `${f(a)} to ${f(b)}`) : b ? `until ${f(b)}` : a ? `from ${f(a)}` : '';
};

const dmy = (d: string) => d.split('-').reverse().join('/');
/** "Continuing, day 3", "Reported 29/12/2026, happened 27/12/2026", and when it was added to a record that was already closed */
const dayNote = (inc: BackendIncident) => {
  const d = inc.day;
  if (!d) return '';
  if (d.state === 'earlier') return `Reported ${dmy(d.date)}, happened ${dmy(d.happened ?? d.date)}`;
  const state = d.state === 'new' ? 'New' : d.state === 'reopened' ? 'Reopened' : d.state === 'cleared' ? 'Cleared' : d.state === 'resolved' ? 'Resolved' : `Continuing, day ${d.day_no}`;
  return state + (d.added_at ? ` · Added later, ${fmtTime(d.added_at)}` : '');
};

export function toIncident(inc: BackendIncident): Incident {
  // no subcategory means a person still has to decide (overcrowding with no bus, metro or train named)
  const type = inc.sub_category ?? inc.category;
  const reports = inc.reports ?? [];
  const lang = (inc.language ?? reports[0]?.analysis?.language ?? 'english').toLowerCase();
  const verification = VERIFICATION[inc.trust?.level ?? inc.verification] ?? 'UNVERIFIED';
  const sentiments = reports.map((r) => r.analysis?.sentiment).filter(Boolean) as string[];
  const topSentiment = sentiments.length
    ? Object.entries(sentiments.reduce<Record<string, number>>((a, s) => ({ ...a, [s]: (a[s] ?? 0) + 1 }), {})).sort((a, b) => b[1] - a[1])[0][0]
    : null;
  const allSimulated = reports.length > 0 && reports.every(isSimulatedReport);
  const dataOrigin: DataOrigin = allSimulated || (inc.summary ?? '').startsWith('[DEMO]') ? 'SIMULATED DATA' : 'REAL DATA';

  let lifecycle: LifecycleStatus = 'Active';
  if (inc.review_status === 'resolved' || inc.status === 'resolved') lifecycle = 'Closed';
  else if (inc.escalation) lifecycle = 'Escalated';
  else if (inc.status === 'potentially_resolved' || inc.status === 'needs_check') lifecycle = 'Investigating';

  const claims: ClaimCheck[] = (inc.claims ?? []).map((c) => ({
    claim: c.claim,
    claimed: c.claimed,
    status: c.status,
    confidence: c.confidence,
    note: noIndependent(c.note),
    supporting: (c.supporting ?? []).map((s) => ({ ...s, text: s.text ?? '' })),
    contradicting: (c.contradicting ?? []).map((s) => ({ ...s, text: s.text ?? '' })),
  }));

  return {
    id: String(inc.id),
    rawId: inc.id,
    title: `${shortLabel(type)}${placed(inc)}`,
    category: pairLabel(type),
    main: inc.sub_category ? mainOf(inc.sub_category) : null,
    sub: inc.sub_category ?? null,
    categoryNote: inc.category_note,
    longDistance: !!inc.long_distance,
    kind: inc.kind === 'service_issue' ? 'service_issue' : 'incident',
    scope: (inc.scope ?? 'point') as Incident['scope'],
    lineId: inc.line_id,
    routeNo: inc.route_no,
    fromStop: inc.from_stop,
    toStop: inc.to_stop,
    startDate: inc.start_date,
    endDate: inc.end_date,
    dayNote: dayNote(inc),
    notice: inc.notice ?? null,
    announced: inc.planned ? { on: fmtTime(inc.planned.announced_at), url: inc.planned.sources.find((s) => s.url)?.url ?? null, changes: inc.planned.history.map((h) => h.what) } : null,
    dayState: inc.day?.state,
    daySource: inc.day?.source,
    dayNo: inc.day?.day_no,
    linked: inc.related ?? [],
    categoryRaw: inc.category,
    location: inc.place,
    locality: inc.place,
    zone: inc.authority === 'Not known yet' ? 'Agency not known yet' : inc.authority ? `Routed to ${inc.authority}` : '',
    coordinates: inc.lat != null && inc.lon != null ? [inc.lat, inc.lon] : null,
    severity: SEVERITY[(inc.severity_band ?? '').toLowerCase()] ?? 'LOW',
    severityWhy: whySevere(inc),
    subCategory: inc.sub_category,
    action: inc.action ?? null,
    takenOut: inc.taken_out ?? [],
    priorityScore: Math.max(0, Math.min(100, Math.round(inc.rank ?? inc.severity ?? 0))),
    confidenceScore: Math.round((inc.verify_confidence ?? 0) * 100),
    verificationStatus: verification,
    lifecycleStatus: lifecycle,
    firstDetected: fmtTime(inc.first_seen),
    latestReport: fmtTime(inc.last_seen),
    firstDetectedAt: inc.first_seen,
    lastSeenAt: inc.last_seen,
    statusLabel: inc.status ?? 'unknown',
    relatedReportCount: inc.n_reports,
    independentCount: inc.n_independent ?? 0,
    publishers: inc.publishers ?? [],
    reach: inc.reach ?? null,
    timetable: inc.timetable ?? null,
    workPlanned: inc.work_planned ?? [],
    facts: inc.facts ?? null,
    radiusM: inc.radius_m || 1000,
    authorCount: inc.n_sources,
    dataOrigin,
    authority: inc.authority,
    direction: inc.direction,
    cause: inc.cause,
    verifyReason: inc.trust?.why || noIndependent(inc.verify_reason),
    trustParts: inc.trust?.parts ?? [],
    completeness: inc.completeness ?? undefined,
    claims,
    impact: inc.impact,
    freshness: inc.freshness ? { label: inc.freshness.label, ageMin: inc.freshness.age_min } : undefined,
    trendLabel: inc.trend?.label,
    escalation: inc.escalation,
    reviewStatus: inc.review_status ?? 'pending',
    reviewedBy: inc.reviewed_by,
    pinned: !!inc.pinned,
    feedOnly: !!inc.feed_only,
    fromYouTube: reports.some(isYouTube),
    aiInterpretation: {
      extractedComplaint: inc.summary?.replace(/^\[DEMO\]\s*/, '') || reports[0]?.text || '',
      detectedLanguage: lang === 'tamil' ? 'Tamil' : lang === 'english' ? 'English' : 'Tanglish / Mixed',
      infrastructureSentiment: topSentiment ? topSentiment[0].toUpperCase() + topSentiment.slice(1) : 'Not stated',
      classification: `${pairLabel(type)}${inc.authority ? ` · routed to ${inc.authority}` : ''}`,
      locationExtraction: inc.lat != null && inc.lon != null ? `${inc.place} (${inc.lat.toFixed(4)}° N, ${inc.lon.toFixed(4)}° E)` : `${inc.place} (no single place, so no pin)`,
      duplicateDetectionCount: reports.filter((r) => r.relation && r.relation !== 'original').length,
    },
    evidence: reports.map((r, i) => toEvidence(inc, r, i)),
    timeline: toTimeline(inc),
    relatedIncidents: [],
  };
}

/** Fill each incident's "related" list: the ones the system linked to it, then others within 1.5 km. Needs the whole list, so it runs after toIncident. */
export function withRelated(list: Incident[]): Incident[] {
  return list.map((inc) => {
    const related: RelatedIncidentSummary[] = list
      .filter((o) => o.id !== inc.id)
      .map((o) => ({ o, d: haversine(inc.coordinates, o.coordinates), link: inc.linked.find((l) => String(l.id) === o.id)?.role }))
      .filter((x) => x.link || x.d <= 1500)
      .sort((a, b) => Number(!!b.link) - Number(!!a.link) || (a.d === b.d ? 0 : a.d - b.d))
      .slice(0, 5)
      .map(({ o, d, link }) => ({ link, id: o.id, title: o.title, category: o.category, locality: o.locality, distanceMeters: Number.isFinite(d) ? Math.round(d) : null, severity: o.severity }));
    return { ...inc, relatedIncidents: related };
  });
}

// ---------------------------------------------------------------- hotspots (area clusters of people-reported incidents)
export interface BackendCluster {
  lat: number;
  lon: number;
  incidents: number;
  reports: number;
  places: string[];
  subs: Record<string, number>;
  max_severity: number;
}

export function toHotspots(clusters: BackendCluster[]): Hotspot[] {
  return clusters.map((c, i) => {
    const top = Object.entries(c.subs).sort((a, b) => b[1] - a[1])[0]?.[0] ?? 'congestion';
    return {
      id: `cluster-${i}`,
      name: c.places.join(', '),
      locality: c.places[0] ?? 'Area',
      zone: '',
      coordinates: [c.lat, c.lon] as [number, number],
      activeIncidentCount: c.incidents,
      trend: `${c.incidents} incident${c.incidents === 1 ? '' : 's'} · ${c.reports} report${c.reports === 1 ? '' : 's'}`,
      primaryCategory: pairLabel(top),
      confidence: 0,
      riskLevel: c.max_severity >= 80 ? 'CRITICAL' : c.max_severity >= 55 ? 'ELEVATED' : 'MODERATE',
      speedReductionPercent: 0,
    };
  });
}
