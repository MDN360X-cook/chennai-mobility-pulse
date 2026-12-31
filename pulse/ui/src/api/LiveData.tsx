import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { Hotspot, Incident, NoticeFacts, SourceHealth } from '../types/mobility';
import { useCategories } from './Categories';
import { useDay } from './Day';
import { BackendCluster, BackendIncident, toHotspots, toIncident, withRelated } from './adapter';

export async function getJSON<T>(url: string): Promise<T> {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`${url} -> HTTP ${r.status}`);
  return r.json();
}

// ---------------------------------------------------------------- shapes of the secondary endpoints
export interface LocalityStat {
  place: string;
  incidents: number;
  days_seen: number;
  reports: number;
  independent: number;
  verified_share: number;
  top_category: string;
  avg_severity: number;
  lat: number;
  lon: number;
  score: number;
  hotspot: boolean;
}
export interface TrendDay {
  date: string;
  /** false: nobody read the sources for this date, so its zero is not a real zero */
  recorded?: boolean;
  incidents: number;
  reports: number;
}
export interface TrendsResponse {
  days: TrendDay[];
  /** by subcategory ID */
  sub_change: { category: string; recent: number; previous: number }[];
  recent_window_days: number;
  note: string;
  demo_data?: boolean;
}
export interface InsightsResponse {
  emerging: { place: string; category: string; [k: string]: unknown }[];
  recurring: { place: string; category: string; sub_category: string; days: number; incidents: number }[];
  status_changes: { at: string; incident_id: number; place: string; category: string; old_status: string; new_status: string; note: string }[];
}

export interface SourceRead {
  name: string;
  state: 'ok' | 'partly' | 'failed';
  at: string | null;
}

/** An announced closure or cancellation. A plan, never an incident and never counted as one. */
export interface PlannedEvent {
  id: number;
  sub_category: string;
  place: string;
  start_date: string;
  end_date: string | null;
  status: 'planned' | 'cancelled';
  /** "Planned", "Planned for today, not yet confirmed", "Called off" */
  label: string;
  note: string | null;
  summary: string;
  sources: { source: string; url: string; posted_at: string; says: string; text: string | null }[];
  history: { at: string; what: string }[];
  notice?: NoticeFacts;
}
/** A notice that is still valid on a date on which nobody reported it again */
export interface InForce {
  id: number;
  sub_category: string | null;
  place: string;
  valid_till: string | null;
  last_reported: string;
  notice?: NoticeFacts;
  title: string;
  url: string | null;
}

export interface Upcoming {
  events: PlannedEvent[];
  waiting_for_review: number;
}

export type Connection = 'connecting' | 'live' | 'reconnecting' | 'snapshot';

interface LiveData {
  /** every active incident, people-reported and known only from a railway record; the UI decides what to show */
  incidents: Incident[];
  hotspots: Hotspot[];
  localities: LocalityStat[];
  sources: SourceHealth[];
  insights: InsightsResponse | null;
  trends: TrendsResponse | null;
  postsTotal: number;
  postsPending: number;
  connection: Connection;
  /** set on the hosted read-only demo: when the snapshot was taken. There is no live stream then */
  snapshotAt: string | null;
  /** when a source last answered (not when this page last asked the server) */
  lastFetch: string | null;
  /** the server allows simulated agency reports (demo only) */
  allowSimulated: boolean;
  demoData: boolean;
  /** how each source's latest fetch went; empty when none is recorded yet */
  sourcesRead: SourceRead[];
  /** null until it has been read */
  upcoming: Upcoming | null;
  /** not in the main list and not in its numbers */
  inForce: InForce[];
  /** true once the first /incidents request has finished (successfully or not); until then pages show placeholders */
  loaded: boolean;
  /** the last /incidents request failed */
  failed: boolean;
  refresh: () => void;
}

const Ctx = createContext<LiveData | null>(null);
export const useLive = () => {
  const v = useContext(Ctx);
  if (!v) throw new Error('useLive must be used inside <LiveDataProvider>');
  return v;
};

const dropped = (i: BackendIncident) => i.verification === 'rejected' || i.review_status === 'merged';

export const LiveDataProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [raw, setRaw] = useState<Map<number, BackendIncident>>(new Map());
  const [clusters, setClusters] = useState<BackendCluster[]>([]);
  const [localities, setLocalities] = useState<LocalityStat[]>([]);
  const [sources, setSources] = useState<SourceHealth[]>([]);
  const [insights, setInsights] = useState<InsightsResponse | null>(null);
  const [trends, setTrends] = useState<TrendsResponse | null>(null);
  const [upcoming, setUpcoming] = useState<Upcoming | null>(null);
  const [inForce, setInForce] = useState<InForce[]>([]);
  const [postsTotal, setPostsTotal] = useState(0);
  const [postsPending, setPostsPending] = useState(0);
  const [demoData, setDemoData] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const [failed, setFailed] = useState(false);
  const [connection, setConnection] = useState<Connection>('connecting');
  const [snapshotAt, setSnapshotAt] = useState<string | null>(null);
  const [lastFetch, setLastFetch] = useState<string | null>(null);
  const [sourcesRead, setSourcesRead] = useState<SourceRead[]>([]);
  const [allowSimulated, setAllowSimulated] = useState(false);
  const { ready: typesReady, query } = useCategories();
  const { date, isToday, query: dayQuery, reload: reloadDays, record } = useDay();
  const alive = useRef(true);
  const wanted = useRef(date);
  wanted.current = date;

  const loadIncidents = useCallback(async () => {
    try {
      const j = await getJSON<{ incidents: BackendIncident[]; posts_total: number; posts_pending: number; last_fetch?: string | null; sources_read?: SourceRead[] }>(`/incidents${dayQuery.replace('&', '?')}`);
      if (!alive.current || wanted.current !== date) return;
      setRaw(new Map(j.incidents.filter((i) => !dropped(i)).map((i) => [i.id, i])));
      setPostsTotal(j.posts_total);
      setPostsPending(j.posts_pending);
      setLastFetch(j.last_fetch ?? null);
      setSourcesRead(j.sources_read ?? []);
      setFailed(false);
    } catch {
      if (wanted.current === date) setFailed(true);                    // the stream keeps retrying; the app shows a banner while this is true
    } finally {
      if (wanted.current === date) setLoaded(true);
    }
  }, [date, dayQuery]);

  const loadSecondary = useCallback(async () => {
    const [c, l, s, t, i, u, f] = await Promise.allSettled([
      getJSON<{ clusters: BackendCluster[] }>(`/api/map/clusters?hours=24${query}${dayQuery}`),
      getJSON<{ localities: LocalityStat[] }>(`/api/analytics/localities?days=30${dayQuery}`),
      getJSON<{ sources: SourceHealth[] }>('/api/sources'),
      getJSON<TrendsResponse>(`/api/analytics/trends?days=14${query}${dayQuery}`),
      getJSON<InsightsResponse>(`/api/trends${dayQuery.replace('&', '?')}`),
      getJSON<Upcoming>(`/api/planned${dayQuery.replace('&', '?')}`),
      getJSON<{ items: InForce[] }>(`/api/in-force${dayQuery.replace('&', '?')}`),
    ]);
    if (!alive.current || wanted.current !== date) return;
    if (c.status === 'fulfilled') setClusters(c.value.clusters);
    if (l.status === 'fulfilled') setLocalities(l.value.localities);
    if (s.status === 'fulfilled') setSources(s.value.sources);
    if (t.status === 'fulfilled') {
      setDemoData(!!t.value.demo_data);
      setTrends(t.value);
    }
    if (i.status === 'fulfilled') setInsights(i.value);
    if (u.status === 'fulfilled') setUpcoming(u.value);
    if (f.status === 'fulfilled') setInForce(f.value.items);
  }, [query, date, dayQuery]);

  const refresh = useCallback(() => {
    reloadDays();
    loadIncidents();
    loadSecondary();
  }, [loadIncidents, loadSecondary, reloadDays]);

  // another date: empty the page first, so one day's incidents are never shown under another day's label
  useEffect(() => {
    setLoaded(false);
    setRaw(new Map());
    setClusters([]);
    setUpcoming(null);
    setInForce([]);
  }, [date]);

  // on arrival, when the date changes, and every minute for today. A past date is a recording: it is read once and does not update live
  useEffect(() => {
    alive.current = true;
    loadIncidents();
    const every = isToday ? window.setInterval(loadIncidents, 60_000) : 0;

    // live updates: the server pushes only the incidents that changed. A hosted read-only snapshot has no stream.
    // A browser allows six open connections to one site, so only the tab on screen keeps a stream; otherwise the seventh tab never loads.
    let es: EventSource | null = null;
    let streaming = false;
    const openStream = () => {
      streaming = true;
      if (!alive.current || es || document.hidden) return;
      es = new EventSource('/events');
      es.onopen = () => setConnection('live');
      es.onerror = () => setConnection('reconnecting');
      es.onmessage = (ev) => {
        try {
          const rows: BackendIncident[] = JSON.parse(ev.data);
          setRaw((prev) => {
            const next = new Map(prev);
            rows.forEach((r) => (dropped(r) ? next.delete(r.id) : next.set(r.id, r)));
            return next;
          });
        } catch {
          /* ignore a malformed frame */
        }
      };
    };
    const onVisibility = () => {
      if (!streaming) return;
      if (document.hidden) {
        es?.close();
        es = null;
      } else {
        loadIncidents();              // what changed while the tab was hidden
        openStream();
      }
    };
    document.addEventListener('visibilitychange', onVisibility);
    getJSON<{ demo: boolean; snapshot_at: string | null; allow_simulated?: boolean }>('/api/mode')
      .then((m) => {
        if (!alive.current) return;
        setAllowSimulated(!!m.allow_simulated);
        if (m.demo) {
          setSnapshotAt(m.snapshot_at);
          setConnection('snapshot');
        } else if (isToday) openStream();
        else setConnection('live');
      })
      .catch(() => isToday && openStream());
    return () => {
      alive.current = false;
      clearInterval(every);
      document.removeEventListener('visibilitychange', onVisibility);
      es?.close();
    };
  }, [loadIncidents, isToday]);

  useEffect(() => {
    loadSecondary();
    if (!isToday) return;
    const every = setInterval(loadSecondary, 60_000);
    return () => clearInterval(every);
  }, [loadSecondary, isToday]);

  const incidents = useMemo(
    () => withRelated([...raw.values()].map(toIncident)).sort((a, b) => b.priorityScore - a.priorityScore),
    [raw, typesReady],               // the names come from the category list
  );
  const hotspots = useMemo(() => toHotspots(clusters), [clusters, typesReady]);

  const value: LiveData = {
    incidents,
    hotspots,
    localities,
    sources,
    insights,
    trends,
    postsTotal,
    postsPending,
    connection,
    snapshotAt,
    lastFetch,
    allowSimulated,
    demoData,
    upcoming,
    inForce,
    sourcesRead: isToday ? sourcesRead : (record?.sources ?? []),
    loaded,
    failed,
    refresh,
  };
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
};

// ---------------------------------------------------------------- reviewer actions (same endpoint as the classic review page)
/** POST a change. A server that asks for a review key gets it from a prompt; it is kept until this tab closes. */
export async function postChange(url: string, body: object): Promise<Response> {
  const send = (key: string) => fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ...body, key }) });
  let r = await send(sessionStorage.getItem('cmp_review_key') ?? '');
  if (r.status !== 403) return r;
  const why = await r.clone().json().catch(() => ({}));
  if (!/review key/i.test(why.detail ?? '')) return r;
  sessionStorage.removeItem('cmp_review_key');
  const key = window.prompt('This server asks for the review key.');
  if (!key) return r;
  r = await send(key);
  if (r.status !== 403) sessionStorage.setItem('cmp_review_key', key);
  return r;
}

const REVIEWER_KEY = 'cmp_reviewer';
export const getReviewer = () => localStorage.getItem(REVIEWER_KEY) ?? '';
export const setReviewer = (name: string) => localStorage.setItem(REVIEWER_KEY, name.trim());

export async function reviewAction(
  rawId: number,
  action: 'confirm' | 'reject' | 'resolve' | 'keep_pending',
  reason = '',
): Promise<{ ok: boolean; message: string }> {
  const actor = getReviewer();
  if (!actor) return { ok: false, message: 'Enter your reviewer name first.' };
  try {
    const r = await postChange(`/api/review/${rawId}/action`, { actor, action, reason });
    if (!r.ok) {
      const j = await r.json().catch(() => ({}));
      return { ok: false, message: j.detail ?? `HTTP ${r.status}` };
    }
    const done = { confirm: 'confirmed', reject: 'rejected', resolve: 'resolved', keep_pending: 'kept pending' }[action];
    return { ok: true, message: `Incident ${done}.` };
  } catch (e) {
    return { ok: false, message: String(e) };
  }
}

/** Pin or unpin an incident: pinned ones stay on the map with a permanent label. */
export async function pinIncident(rawId: number, pinned: boolean): Promise<boolean> {
  const r = await postChange(`/api/incidents/${rawId}/pin`, { pinned });
  if (r.ok) window.dispatchEvent(new Event('pins-changed'));
  return r.ok;
}
