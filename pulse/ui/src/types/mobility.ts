export type DataOrigin = 'REAL DATA' | 'SIMULATED DATA' | 'UNVERIFIED CLAIM';

export type SeverityLevel = 'CRITICAL' | 'HIGH' | 'MEDIUM' | 'LOW';

// How far an incident can be trusted, counted by the backend (trust.py): Confirmed, Strong, Likely, One report, and four other states.
export type VerificationStatus =
  | 'AGENCY_CONFIRMED'
  | 'CORROBORATED' // Strong
  | 'LIKELY'
  | 'UNVERIFIED' // One report
  | 'OLD_NEWS'
  | 'PENDING'
  | 'CONFLICTING'
  | 'REJECTED';

export interface TrustPart {
  name: 'What' | 'Where' | 'When' | 'Cause';
  state: 'confirmed' | 'one source' | 'disputed' | 'not stated';
  note: string;
}

export type LifecycleStatus = 'Active' | 'Investigating' | 'Remediating' | 'Escalated' | 'Closed';

export type SourcePlatform =
  | 'Reddit'
  | 'YouTube'
  | 'X (Twitter)'
  | 'The Hindu'
  | 'Dinamalar'
  | 'Citizen Grievance'
  | 'Traffic Police ITMS'
  | 'MTC Fleet'
  | 'MTC buses'
  | 'GCC Council Portal'
  | 'Indian Railways'
  | 'Google News'
  | 'Open-Meteo'
  | 'Mastodon'
  | 'Bluesky'
  | 'Telegram'
  | 'Official advisory'
  | 'Typed report'
  | 'Demo history';

export interface EvidenceRecord {
  source?: string;
  sourceId?: string;
  id: string;
  sourceText: string;
  sourceName: string;
  sourcePlatform?: SourcePlatform;
  originalTitle?: string;
  author?: string;
  sourceType: 'Citizen App' | 'X / Twitter' | 'ITMS Sensors' | 'MTC Telemetry' | 'Police Dispatch' | 'News Wire' | 'Government Portal' | 'Social Discussion' | 'Traffic Feed';
  publishedAt: string;
  retrievalDate?: string;
  sourceUrl: string;
  language: 'Tamil' | 'English' | 'Tanglish' | 'Not known';
  verificationStatus: string;      // e.g. "Independent report", "Copy of an earlier post (92% similar)"
  imageUrl?: string;
  dataOrigin: DataOrigin;
  mediaType?: 'photo' | 'cctv_still' | 'sensor_telemetry' | 'text_only' | 'video';
}

export interface ClaimQuote {
  source: string;
  name?: string | null;    // the outlet or channel, e.g. "DT Next"
  text: string;
  quote?: string;
  url?: string | null;
  time?: string | null;    // ISO, when it was published or began
}

/** "When, where, why" from the reports. Null means that no source states it. */
export interface IncidentFacts {
  when: { label: 'stated' | 'reported at'; iso: string; time?: string | null; first_report?: string };
  /** null for a problem on a line or a whole network */
  exactness: 'Exact point' | 'On this road' | 'Near this landmark' | 'Area only' | null;
  road: string | null;
  junction: string | null;
  landmark: string | null;
  direction: string | null;
  area: string | null;
  /** only a long road is named, so there is no pin */
  unplaced: boolean;
  why: { text: string; quote: string; by: string | null; url: string | null } | null;
  agency: string | null;
  missing: string[];
  maps: { url: string; label: string } | null;
  en: string | null;
  ta: string | null;
}

/** One claim of an incident (issue, place, time, cause, impact) and what the evidence says about it. */
export interface ClaimCheck {
  claim: 'issue' | 'location' | 'time' | 'cause' | 'service_impact';
  claimed: string;
  status: 'supported' | 'contradicted' | 'unverified';
  confidence: number;      // 0-1
  note: string;
  supporting: ClaimQuote[];
  contradicting: ClaimQuote[];
}

export interface IncidentTimelineEvent {
  timestamp: string;
  event: string;
  actor: string;
  type: 'detection' | 'report' | 'official' | 'action' | 'verification';
}

export interface RelatedIncidentSummary {
  id: string;
  title: string;
  category: string;                 // "Road › Waterlogging"
  locality: string;
  distanceMeters: number | null;   // null when one of the two has no position
  severity: SeverityLevel;
  /** the system linked them: this one probably caused, or was caused by, the open incident, or may be the same event */
  link?: 'cause' | 'effect' | 'same';
}

/** What an official decided about an incident, with the suggestion where nothing was decided. */
export interface OfficialAction {
  agency: string;
  agency_note: string | null;
  agency_why: string;
  agency_suggested: string;
  agency_set: boolean;
  term: 'quick' | 'long';
  term_why: string;
  term_set: boolean;
  step: string;
  changes: Partial<Record<'priority' | 'category' | 'place' | 'description' | 'agency' | 'term' | 'nature' | 'spot', { label: string; value: string | null; original: string | null; actor: string; at: string; reason: string | null }>>;
}

/** A report a reviewer took out of an incident ("Not this incident"). */
export interface TakenOutReport {
  id: number;
  mode: 'separate' | 'move' | 'not_mobility';
  was_in: number;
  went_to: number | null;
  actor: string;
  at: string;
  reason: string | null;
  undone_at: string | null;
  text: string;
  url: string | null;
}

/** what the sources say about a notice; null or empty where they do not say */
export interface NoticeFacts {
  ordered_by?: string | null;
  start?: string | null;
  end?: string | null;
  alternatives?: { text: string; url: string | null }[];
}

export interface Incident {
  id: string;
  title: string;
  category: string;                 // "Road › Waterlogging"
  location: string;
  locality: string;
  zone: string;
  coordinates: [number, number] | null; // [lat, lng]; null when the problem is on a line, a route or the whole network
  severity: SeverityLevel;
  priorityScore: number; // 0 - 100
  /** "High: road closed, 9 days, 12 reports": damage and frequency, never how sure we are */
  severityWhy?: string;
  subCategory?: string | null;
  action?: OfficialAction | null;
  takenOut: TakenOutReport[];
  confidenceScore: number; // 0 - 100
  verificationStatus: VerificationStatus;
  lifecycleStatus: LifecycleStatus;
  firstDetected: string;
  latestReport: string;
  relatedReportCount: number;
  dataOrigin: DataOrigin;
  aiInterpretation: {
    extractedComplaint: string;
    detectedLanguage: 'Tamil' | 'English' | 'Tanglish / Mixed' | 'Not known';
    infrastructureSentiment: string;
    classification: string;
    locationExtraction: string;
    duplicateDetectionCount: number;
  };
  evidence: EvidenceRecord[];
  timeline: IncidentTimelineEvent[];
  relatedIncidents: RelatedIncidentSummary[];
  officialCommitmentId?: string;
  // ---- real data from the verification engine ----
  /** what is confirmed of what, where, when and cause */
  trustParts: TrustPart[];
  rawId: number;                    // numeric id in the backend
  main: string | null;              // main category ID, null when a person still has to decide
  sub: string | null;               // subcategory ID
  categoryNote?: string | null;     // why the category needs a check
  longDistance: boolean;            // a long-distance train, not a suburban one
  /** service_issue: a continuing complaint such as too few buses, not something happening at this moment */
  kind: 'incident' | 'service_issue';
  scope: 'point' | 'line' | 'route' | 'network';
  lineId?: string | null;
  routeNo?: string | null;
  fromStop?: string | null;
  toStop?: string | null;
  startDate?: string | null;        // YYYY-MM-DD, Chennai date, when a notice gives one
  endDate?: string | null;
  /** planned by somebody (official notice) or a problem that was reported, with the reason */
  notice: (NoticeFacts & { nature: 'notice' | 'problem'; label: string; why: string }) | null;
  /** the notice that announced it, when there was one */
  announced: { on: string; url: string | null; changes: string[] } | null;
  dayNote: string;                  // "Continuing, day 3" in the record of the chosen date
  dayState?: 'new' | 'continuing' | 'reopened' | 'cleared' | 'resolved' | 'earlier';
  /** who said that it reopened or was cleared */
  daySource?: { name: string; url: string } | null;
  dayNo?: number;
  linked: { id: number; role: 'cause' | 'effect' | 'same' }[];
  categoryRaw: string;              // backend category, e.g. "waterlogging"
  firstDetectedAt: string;          // ISO
  lastSeenAt: string;               // ISO
  statusLabel: string;              // ongoing / potentially_resolved / resolved / unknown
  authority?: string;
  direction?: string | null;
  cause?: string | null;
  independentCount: number;
  /** the newspapers and channels that reported it, one entry each */
  publishers: { name: string; url: string | null }[];
  reach: Reach | null;
  timetable: Timetable | null;
  /** project news about the same place and kind of problem. Shown in the report of the incident only */
  workPlanned: PlannedWork[];
  facts: IncidentFacts | null;
  radiusM: number;
  authorCount: number;
  verifyReason?: string;
  completeness?: number;
  claims: ClaimCheck[];
  impact?: { level: string; factors: string[] };
  freshness?: { label: string; ageMin: number };
  trendLabel?: string;
  escalation?: string | null;
  reviewStatus: string;             // pending / confirmed / rejected / resolved / merged
  reviewedBy?: string | null;
  pinned: boolean;                  // kept on the map permanently with a label, for review
  feedOnly: boolean;                // known only from a railway record; nobody has reported it
  fromYouTube: boolean;
  impactMetrics?: {
    avgDelayMinutes?: number;
    affectedCommutersEstimate?: number;
    roadWidthRestrictedPercent?: number;
  };
}

export interface Hotspot {
  id: string;
  name: string;
  locality: string;
  zone: string;
  coordinates: [number, number];
  activeIncidentCount: number;
  trend: string;
  primaryCategory: string;
  confidence: number;
  riskLevel: 'CRITICAL' | 'ELEVATED' | 'MODERATE';
  speedReductionPercent: number;
}

export type CommitmentDeadlineStatus =
  | 'Upcoming'
  | 'Due soon'
  | 'Overdue'
  | 'Completion not verified'
  | 'Completion confirmed'
  | 'Deadline unavailable';

export interface OfficialCommitment {
  id: string;
  announcementTitle: string;
  responsibleDepartment: string;
  affectedLocality: string;
  announcementDate: string;
  expectedCompletionDate: string;
  relatedIncidentId?: string;
  sourceDocument: string;
  sourceLink: string;
  deadlineStatus: CommitmentDeadlineStatus;
  physicalProgressClaimed?: string;
  notes: string;
  budgetAllocatedLakhs?: number;
}

/** One data source, with what it actually delivered (from /api/sources). */
export interface SourceHealth {
  id: string;
  name: string;
  kind: string;
  how: string;
  every_min: number;
  status: 'active' | 'quiet' | 'none yet' | 'on demand';
  collected: number;
  last24h: number;
  in_incidents: number;
  last_new: string | null;
  simulated: boolean;
}

export interface PredictiveInsight {
  id: string;
  title: string;
  locality: string;
  forecastWindow: string;
  predictedImpact: string;
  confidenceScore: number;
  weatherCorrelation?: string;
  historicalPrecedent: string;
  recommendedIntervention: string;
}

export interface PatternInsight {
  id: string;
  patternType: 'Recurring Congestion' | 'Repeated Road Damage' | 'Recurrent Waterlogging' | 'Cross-Locality Spillover';
  title: string;
  locality: string;
  occurrencesIn90d: number;
  rootCauseHypothesis: string;
  evidenceConfidence: number;
  affectedRoadLengthKm: number;
}

/** different people, shares and publishers: people and shares say how often, only publishers are independent sources */
export interface Reach { people: number; shares: number; publishers: number; frequency: number }
export interface PlannedWork { title: string; url: string | null; posted_at: string | null; publisher: string | null }

/** The MTC timetable and line of one bus route (its busiest pattern). */
export interface Timetable { route: string; from: string; to: string; every: number | null; first: string | null; last: string | null; line: [number, number][]; credit: string; credit_url: string }
