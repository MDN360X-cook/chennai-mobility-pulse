import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { Hotspot, Incident, SourceHealth } from '../types/mobility';
import { useCategories } from './Categories';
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
  const [postsTotal, setPostsTotal] = useState(0);
  const [postsPending, setPostsPending] = useState(0);
  const [demoData, setDemoData] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const [failed, setFailed] = useState(false);
  const [connection, setConnection] = useState<Connection>('connecting');
  const [snapshotAt, setSnapshotAt] = useState<string | null>(null);
  const [lastFetch, setLastFetch] = useState<string | null>(null);
  const [allowSimulated, setAllowSimulated] = useState(false);
  const { ready: typesReady, query } = useCategories();
  const alive = useRef(true);

  const loadIncidents = useCallback(async () => {
    try {
      const j = await getJSON<{ incidents: BackendIncident[]; posts_total: number; posts_pending: number; last_fetch?: string | null }>('/incidents');
      if (!alive.current) return;
      setRaw(new Map(j.incidents.filter((i) => !dropped(i)).map((i) => [i.id, i])));
      setPostsTotal(j.posts_total);
      setPostsPending(j.posts_pending);
      setLastFetch(j.last_fetch ?? null);
      setFailed(false);
    } catch {
      setFailed(true);                    // the stream keeps retrying; the app shows a banner while this is true
    } finally {
      setLoaded(true);
    }
  }, []);

  const loadSecondary = useCallback(async () => {
    const [c, l, s, t, i] = await Promise.allSettled([
      getJSON<{ clusters: BackendCluster[] }>(`/api/map/clusters?hours=24${query}`),
      getJSON<{ localities: LocalityStat[] }>('/api/analytics/localities?days=30'),
      getJSON<{ sources: SourceHealth[] }>('/api/sources'),
      getJSON<TrendsResponse>(`/api/analytics/trends?days=14${query}`),
      getJSON<InsightsResponse>('/api/trends'),
    ]);
    if (!alive.current) return;
    if (c.status === 'fulfilled') setClusters(c.value.clusters);
    if (l.status === 'fulfilled') setLocalities(l.value.localities);
    if (s.status === 'fulfilled') setSources(s.value.sources);
    if (t.status === 'fulfilled') {
      setDemoData(!!t.value.demo_data);
      setTrends(t.value);
    }
    if (i.status === 'fulfilled') setInsights(i.value);
  }, [query]);

  const refresh = useCallback(() => {
    loadIncidents();
    loadSecondary();
  }, [loadIncidents, loadSecondary]);

  // on arrival, when the category filter changes, and every minute (which also drops incidents that aged out of the active window)
  useEffect(() => {
    alive.current = true;
    loadIncidents();
    const every = setInterval(loadIncidents, 60_000);

    // live updates: the server pushes only the incidents that changed. A hosted read-only snapshot has no stream.
    let es: EventSource | null = null;
    const openStream = () => {
      if (!alive.current) return;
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
    getJSON<{ demo: boolean; snapshot_at: string | null; allow_simulated?: boolean }>('/api/mode')
      .then((m) => {
        if (!alive.current) return;
        setAllowSimulated(!!m.allow_simulated);
        if (m.demo) {
          setSnapshotAt(m.snapshot_at);
          setConnection('snapshot');
        } else openStream();
      })
      .catch(openStream);
    return () => {
      alive.current = false;
      clearInterval(every);
      es?.close();
    };
  }, [loadIncidents]);

  useEffect(() => {
    loadSecondary();
    const every = setInterval(loadSecondary, 60_000);
    return () => clearInterval(every);
  }, [loadSecondary]);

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
    loaded,
    failed,
    refresh,
  };
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
};

// ---------------------------------------------------------------- reviewer actions (same endpoint as the classic review page)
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
    const r = await fetch(`/api/review/${rawId}/action`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ actor, action, reason }),
    });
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

/** Post a typed report through the same pipeline as everything else. */
export async function sendTestReport(text: string, simulated: boolean): Promise<{ ok: boolean; message: string }> {
  const r = await fetch('/report', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text, simulated }) }).catch(() => null);
  if (!r) return { ok: false, message: 'Could not send the report. Is the server running?' };
  if (r.ok) return { ok: true, message: 'Report sent. It appears within a minute if it passes the checks.' };
  const j = await r.json().catch(() => ({}));
  return { ok: false, message: typeof j.detail === 'string' ? j.detail : 'Could not send the report.' };
}

/** Pin or unpin an incident: pinned ones stay on the map with a permanent label. */
export async function pinIncident(rawId: number, pinned: boolean): Promise<boolean> {
  const r = await fetch(`/api/incidents/${rawId}/pin`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ pinned }),
  });
  if (r.ok) window.dispatchEvent(new Event('pins-changed'));
  return r.ok;
}
