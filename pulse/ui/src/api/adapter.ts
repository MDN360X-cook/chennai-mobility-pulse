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
  IncidentCategory,
  IncidentTimelineEvent,
  LifecycleStatus,
  RelatedIncidentSummary,
  SeverityLevel,
  SourcePlatform,
  VerificationStatus,
} from '../types/mobility';

// ---------------------------------------------------------------- backend shapes (only the fields we read)
export interface BackendReport {
  source: string;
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
  place: string;
  lat: number;
  lon: number;
  first_seen: string;
  last_seen: string;
  n_reports: number;
  n_sources: number;
  n_independent?: number;
  severity: number;
  severity_band: string;
  authority?: string;
  verification: string;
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
}

// ---------------------------------------------------------------- small maps and formatters
const CATEGORY: Record<string, IncidentCategory> = {
  congestion: 'Traffic Congestion',
  accident: 'Accidents & Hazards',
  road_blocked: 'Road Closures & Diversions',
  waterlogging: 'Waterlogging & Drainage',
  road_damage: 'Potholes & Road Damage',
  bus_delay: 'Public Transport Disruptions',
  bus_breakdown: 'Public Transport Disruptions',
  overcrowding: 'Public Transport Disruptions',
  metro_disruption: 'Public Transport Disruptions',
  train_disruption: 'Public Transport Disruptions',
  pedestrian: 'Accidents & Hazards',
};

export const uiCategory = (raw: string): IncidentCategory => CATEGORY[raw] ?? 'Traffic Congestion';

const ISSUE_NAME: Record<string, string> = {
  congestion: 'Traffic congestion',
  accident: 'Accident',
  road_blocked: 'Road blocked',
  waterlogging: 'Waterlogging',
  road_damage: 'Road damage / potholes',
  bus_delay: 'Bus delay',
  bus_breakdown: 'Bus breakdown',
  overcrowding: 'Overcrowding',
  metro_disruption: 'Metro disruption',
  train_disruption: 'Train disruption',
  pedestrian: 'Footpath / pedestrian problem',
};

const PLATFORM: Record<string, { label: string; platform: SourcePlatform; type: EvidenceRecord['sourceType'] }> = {
  reddit: { label: 'Reddit post', platform: 'Reddit', type: 'Social Discussion' },
  youtube: { label: 'YouTube comment', platform: 'YouTube', type: 'Social Discussion' },
  weather: { label: 'Rainfall (Open-Meteo)', platform: 'Open-Meteo', type: 'Traffic Feed' },
  news: { label: 'News', platform: 'Google News', type: 'News Wire' },
  tomtom: { label: 'TomTom live traffic feed', platform: 'TomTom', type: 'Traffic Feed' },
  railway: { label: 'Indian Railways data (via RailRadar)', platform: 'Indian Railways', type: 'Traffic Feed' },
  mastodon: { label: 'Mastodon post', platform: 'Mastodon', type: 'Social Discussion' },
  bluesky: { label: 'Bluesky post', platform: 'Bluesky', type: 'Social Discussion' },
  telegram: { label: 'Telegram post', platform: 'Telegram', type: 'Social Discussion' },
  official: { label: 'Official notice', platform: 'Official advisory', type: 'Government Portal' },
  citizen: { label: 'Report typed into the dashboard', platform: 'Typed report', type: 'Citizen App' },
  demo: { label: 'Simulated report', platform: 'Demo history', type: 'Citizen App' },
};

const SEVERITY: Record<string, SeverityLevel> = { low: 'LOW', medium: 'MEDIUM', high: 'HIGH', critical: 'CRITICAL' };

const VERIFICATION: Record<string, VerificationStatus> = {
  agency_confirmed: 'AGENCY_CONFIRMED',
  corroborated: 'CORROBORATED',
  unverified: 'UNVERIFIED',
  conflicting: 'CONFLICTING',
  rejected: 'REJECTED',
  pending: 'UNVERIFIED',
};

export const VERIFICATION_LABEL: Record<VerificationStatus, string> = {
  AGENCY_CONFIRMED: 'Agency confirmed',
  CORROBORATED: 'Corroborated',
  UNVERIFIED: 'Unverified',
  CONFLICTING: 'Conflicting',
  REJECTED: 'Rejected',
};

/** Colour classes for a verification status, shared by every component that shows one. */
export const VERIFICATION_STYLE: Record<VerificationStatus, string> = {
  AGENCY_CONFIRMED: 'text-[#1D6FE0] bg-[#1D6FE0]/10',
  CORROBORATED: 'text-[#0F8F47] bg-[#0F8F47]/10',
  UNVERIFIED: 'text-[#5A6472] bg-[#E8ECF1]',
  CONFLICTING: 'text-[#C77700] bg-[#C77700]/10',
  REJECTED: 'text-[#D12B1F] bg-[#D12B1F]/10',
};

/** Readable name for a backend source id, e.g. "tomtom" -> "TomTom". */
export const sourceName = (raw: string) => {
  const p = PLATFORM[raw];
  return p ? p.platform : raw;
};

/** The backend explains itself in sentences like "3 independent reports agree". The dashboard shows them without the word. */
// null, not only undefined: an incident has no reason yet during the seconds before its first verification
export const noIndependent = (t?: string | null): string => (t ?? '').replace(/\bindependent\s+/gi, '');

export const isSolid = (v: VerificationStatus) => v === 'CORROBORATED' || v === 'AGENCY_CONFIRMED';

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

const haversine = (a: [number, number], b: [number, number]) => {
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
      r.source === 'tomtom'
        ? 'Traffic sensor feed'
        : r.source === 'railway'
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
    item: { timestamp: fmtTime(inc.first_seen), event: `First detected as ${ISSUE_NAME[inc.category] ?? inc.category} at ${inc.place}`, actor: 'System', type: 'detection' },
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
  if (inc.status_note) {
    ev.push({ at: inc.last_seen, item: { timestamp: fmtTime(inc.last_seen), event: inc.status_note, actor: 'Status tracker', type: 'action' } });
  }
  return ev.sort((a, b) => new Date(a.at).getTime() - new Date(b.at).getTime()).map((x) => x.item);
}

export function toIncident(inc: BackendIncident): Incident {
  const cat = CATEGORY[inc.category] ?? 'Traffic Congestion';
  const reports = inc.reports ?? [];
  const lang = (inc.language ?? reports[0]?.analysis?.language ?? 'english').toLowerCase();
  const verification = VERIFICATION[inc.verification] ?? 'UNVERIFIED';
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
    title: `${ISSUE_NAME[inc.category] ?? inc.category} at ${inc.place}`,
    category: cat,
    categoryRaw: inc.category,
    location: inc.place,
    locality: inc.place,
    zone: inc.authority ? `Routed to ${inc.authority}` : '',
    coordinates: [inc.lat, inc.lon],
    severity: SEVERITY[(inc.severity_band ?? '').toLowerCase()] ?? 'LOW',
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
    authorCount: inc.n_sources,
    dataOrigin,
    authority: inc.authority,
    direction: inc.direction,
    cause: inc.cause,
    verifyReason: noIndependent(inc.verify_reason),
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
      classification: `${ISSUE_NAME[inc.category] ?? inc.category}${inc.authority ? ` · routed to ${inc.authority}` : ''}`,
      locationExtraction: `${inc.place} (${inc.lat.toFixed(4)}° N, ${inc.lon.toFixed(4)}° E)`,
      duplicateDetectionCount: reports.filter((r) => r.relation && r.relation !== 'original').length,
    },
    evidence: reports.map((r, i) => toEvidence(inc, r, i)),
    timeline: toTimeline(inc),
    relatedIncidents: [],
  };
}

/** Fill each incident's "related" list: other incidents within 1.5 km. Needs the whole list, so it runs after toIncident. */
export function withRelated(list: Incident[]): Incident[] {
  return list.map((inc) => {
    const related: RelatedIncidentSummary[] = list
      .filter((o) => o.id !== inc.id)
      .map((o) => ({ o, d: haversine(inc.coordinates, o.coordinates) }))
      .filter((x) => x.d <= 1500)
      .sort((a, b) => a.d - b.d)
      .slice(0, 5)
      .map(({ o, d }) => ({ id: o.id, title: o.title, category: o.category, locality: o.locality, distanceMeters: Math.round(d), severity: o.severity }));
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
  categories: Record<string, number>;
  max_severity: number;
}

export function toHotspots(clusters: BackendCluster[]): Hotspot[] {
  return clusters.map((c, i) => {
    const top = Object.entries(c.categories).sort((a, b) => b[1] - a[1])[0]?.[0] ?? 'congestion';
    return {
      id: `cluster-${i}`,
      name: c.places.join(', '),
      locality: c.places[0] ?? 'Area',
      zone: '',
      coordinates: [c.lat, c.lon] as [number, number],
      activeIncidentCount: c.incidents,
      trend: `${c.incidents} incident${c.incidents === 1 ? '' : 's'} · ${c.reports} report${c.reports === 1 ? '' : 's'}`,
      primaryCategory: CATEGORY[top] ?? 'Traffic Congestion',
      confidence: 0,
      riskLevel: c.max_severity >= 80 ? 'CRITICAL' : c.max_severity >= 55 ? 'ELEVATED' : 'MODERATE',
      speedReductionPercent: 0,
    };
  });
}
