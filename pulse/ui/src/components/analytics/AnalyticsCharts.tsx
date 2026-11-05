import React, { useEffect, useMemo, useState } from 'react';
import { TrendingUp, BarChart2, PieChart, ShieldCheck, Languages, Info } from 'lucide-react';
import { Incident, VerificationStatus } from '../../types/mobility';
import { LocalityStat, TrendsResponse, getJSON } from '../../api/LiveData';
import { VERIFICATION_LABEL, uiCategory } from '../../api/adapter';

export type Range = 7 | 14 | 30 | 90;

interface AnalyticsChartsProps {
  days: Range;
  incidents: Incident[];
}

const CATEGORY_COLORS: Record<string, string> = {
  'Traffic Congestion': '#21627F',
  'Waterlogging & Drainage': '#278B7A',
  'Potholes & Road Damage': '#D99535',
  'Road Closures & Diversions': '#64748B',
  'Accidents & Hazards': '#C94F52',
  'Public Transport Disruptions': '#059669',
};

const STATUS_COLORS: Record<VerificationStatus, string> = {
  AGENCY_CONFIRMED: '#21627F',
  CORROBORATED: '#278B7A',
  UNVERIFIED: '#94A3B8',
  CONFLICTING: '#D99535',
  REJECTED: '#C94F52',
};

const tally = <T,>(items: T[], key: (x: T) => string) =>
  Object.entries(items.reduce<Record<string, number>>((a, x) => ({ ...a, [key(x)]: (a[key(x)] ?? 0) + 1 }), {})).sort((a, b) => b[1] - a[1]);

export const AnalyticsCharts: React.FC<AnalyticsChartsProps> = ({ days, incidents }) => {
  const [areaSort, setAreaSort] = useState<'count' | 'severity'>('count');
  const [trends, setTrends] = useState<TrendsResponse | null>(null);
  const [localities, setLocalities] = useState<LocalityStat[]>([]);
  const [error, setError] = useState('');

  useEffect(() => {
    let cancelled = false;
    setError('');
    Promise.all([getJSON<TrendsResponse>(`/api/analytics/trends?days=${days}`), getJSON<{ localities: LocalityStat[] }>(`/api/analytics/localities?days=${days}`)])
      .then(([t, l]) => {
        if (cancelled) return;
        setTrends(t);
        setLocalities(l.localities);
      })
      .catch((e) => !cancelled && setError(String(e)));
    return () => {
      cancelled = true;
    };
  }, [days]);

  const series = trends?.days ?? [];
  const maxIncidents = Math.max(1, ...series.map((d) => d.incidents));
  const maxReports = Math.max(1, ...series.map((d) => d.reports));
  const sortedLocalities = useMemo(
    () => [...localities].sort((a, b) => (areaSort === 'count' ? b.incidents - a.incidents : b.avg_severity - a.avg_severity)),
    [localities, areaSort],
  );
  const maxLoc = Math.max(1, ...localities.map((l) => l.incidents));

  const people = incidents.filter((i) => !i.feedOnly);
  const byCategory = tally(incidents, (i) => i.category);
  const byStatus = tally(incidents, (i) => i.verificationStatus) as [VerificationStatus, number][];
  const byLanguage = tally(people, (i) => i.aiInterpretation.detectedLanguage);
  const bySentiment = tally(people, (i) => i.aiInterpretation.infrastructureSentiment);
  // per-category change between the two halves of the window, grouped by the names shown in this UI
  const changeByLabel = (trends?.category_change ?? []).reduce<Record<string, { recent: number; previous: number }>>((acc, c) => {
    const k = uiCategory(c.category);
    acc[k] = { recent: (acc[k]?.recent ?? 0) + c.recent, previous: (acc[k]?.previous ?? 0) + c.previous };
    return acc;
  }, {});

  return (
    <div className="space-y-4">
      <div className="py-2.5 px-3.5 bg-[#FFFFFF] border border-[#DFE6EA] rounded-lg flex items-center gap-2.5 text-xs text-[#61758A] shadow-xs">
        <Info className="w-4 h-4 text-[#21627F] shrink-0" />
        <span className="leading-snug">
          <strong className="text-[#183247]">What these numbers are:</strong> counts of reports and incidents from the sources we collect, not measured traffic.
          Copied posts are merged, so many posts about one flooded subway count as one incident. TomTom-only incidents are excluded from history.
        </span>
      </div>
      {error && <div className="p-3 bg-[#C94F52]/10 border border-[#C94F52]/30 rounded-lg text-xs text-[#C94F52]">Could not load analytics: {error}</div>}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-3 items-stretch">
        <div className="lg:col-span-7 p-4 bg-[#FFFFFF] border border-[#DFE6EA] rounded-xl shadow-xs flex flex-col justify-between">
          <div>
            <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
              <div>
                <h3 className="text-sm font-bold text-[#183247] flex items-center gap-1.5">
                  <TrendingUp className="w-4 h-4 text-[#21627F]" />
                  Incident volume over time
                </h3>
                <p className="text-xs text-[#61758A]">Unique incidents compared with independent public reports (UTC days)</p>
              </div>
              <div className="flex items-center gap-3 text-xs text-[#61758A]">
                <span className="flex items-center gap-1.5">
                  <span className="w-2.5 h-2.5 bg-[#21627F] rounded-xs" />
                  <strong className="text-[#183247]">Incidents</strong>
                </span>
                <span className="flex items-center gap-1.5">
                  <span className="w-2.5 h-2.5 bg-[#CBD5E1] rounded-xs" />
                  Reports
                </span>
              </div>
            </div>
            <div className="h-56 flex items-end gap-1.5 pt-4 border-b border-[#DFE6EA]">
              {series.map((d) => (
                <div key={d.date} className="flex-1 flex flex-col items-center h-full justify-end group min-w-0">
                  <div className="w-full flex items-end justify-center gap-0.5 h-[170px]">
                    <div style={{ height: `${(d.reports / maxReports) * 160}px` }} className="w-1/3 bg-[#E2E8F0] group-hover:bg-[#CBD5E1] rounded-t-xs" title={`${d.reports} reports`} />
                    <div style={{ height: `${(d.incidents / maxIncidents) * 160}px` }} className="w-1/2 bg-[#21627F] group-hover:bg-[#1a4e66] rounded-t-xs" title={`${d.incidents} incidents`} />
                  </div>
                  <span className="text-[10px] font-medium text-[#61758A] mt-1.5 block truncate">
                    {days <= 14 ? new Date(d.date + 'T00:00:00').toLocaleDateString('en-IN', { day: 'numeric', month: 'short' }) : d.date.slice(5)}
                  </span>
                </div>
              ))}
              {series.length === 0 && !error && <span className="text-xs text-[#61758A] pb-4">Loading…</span>}
            </div>
          </div>
          <div className="mt-3 flex items-center justify-between text-xs text-[#61758A]">
            <span>
              Total incidents: <strong className="text-[#183247]">{series.reduce((a, d) => a + d.incidents, 0)}</strong>
            </span>
            <span>
              Total reports: <strong className="text-[#183247]">{series.reduce((a, d) => a + d.reports, 0)}</strong>
            </span>
          </div>
        </div>

        <div className="lg:col-span-5 p-4 bg-[#FFFFFF] border border-[#DFE6EA] rounded-xl shadow-xs flex flex-col justify-between">
          <div>
            <div className="flex items-center justify-between gap-2 mb-3">
              <div>
                <h3 className="text-sm font-bold text-[#183247] flex items-center gap-1.5">
                  <BarChart2 className="w-4 h-4 text-[#21627F]" />
                  Area comparison
                </h3>
                <p className="text-xs text-[#61758A]">Localities with reported incidents</p>
              </div>
              <div className="flex items-center gap-1 bg-[#EDF2F5] p-0.5 rounded-md text-[11px] font-medium text-[#61758A]">
                {(['count', 'severity'] as const).map((k) => (
                  <button
                    key={k}
                    onClick={() => setAreaSort(k)}
                    className={`px-2 py-0.5 rounded transition-colors ${areaSort === k ? 'bg-[#FFFFFF] text-[#183247] font-bold shadow-xs' : 'hover:text-[#183247]'}`}
                  >
                    {k === 'count' ? 'Count' : 'Severity'}
                  </button>
                ))}
              </div>
            </div>
            <div className="space-y-2.5">
              {sortedLocalities.slice(0, 7).map((loc) => (
                <div key={loc.place} className="text-xs">
                  <div className="flex items-center justify-between mb-1">
                    <span className="text-[#183247] font-semibold">
                      {loc.place}
                      {loc.hotspot && <span className="ml-1.5 text-[10px] font-semibold px-1.5 rounded bg-[#C94F52]/10 text-[#C94F52]">repeat area</span>}
                    </span>
                    <span className="font-medium text-[#183247]">
                      {loc.incidents} inc
                      <span className="text-[10px] font-semibold px-1.5 py-0.5 rounded ml-1 bg-[#EDF2F5] text-[#21627F]">severity {loc.avg_severity}</span>
                    </span>
                  </div>
                  <div className="w-full h-2 bg-[#F5F7F8] rounded-full overflow-hidden border border-[#DFE6EA]">
                    <div style={{ width: `${(loc.incidents / maxLoc) * 100}%` }} className={`h-full rounded-full ${loc.avg_severity >= 70 ? 'bg-[#C94F52]' : 'bg-[#21627F]'}`} />
                  </div>
                </div>
              ))}
              {sortedLocalities.length === 0 && <p className="text-xs text-[#61758A]">No reported incidents in this period.</p>}
            </div>
          </div>
          <div className="mt-3 pt-2 border-t border-[#DFE6EA] text-xs text-[#61758A] flex items-center justify-between">
            <span>
              Most affected: <strong className="text-[#183247]">{[...localities].sort((a, b) => b.score - a.score)[0]?.place ?? 'none yet'}</strong>
            </span>
            <span>
              Localities: <strong className="text-[#183247]">{localities.length}</strong>
            </span>
          </div>
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
        <div className="p-4 bg-[#FFFFFF] border border-[#DFE6EA] rounded-xl shadow-xs">
          <div className="flex items-center justify-between mb-2">
            <h3 className="text-xs font-bold text-[#183247] flex items-center gap-1.5">
              <PieChart className="w-3.5 h-3.5 text-[#21627F]" />
              Issue categories
            </h3>
            <span className="text-[11px] text-[#61758A]">Active now</span>
          </div>
          <div className="space-y-2">
            {byCategory.map(([cat, n]) => {
              const c = changeByLabel[cat];
              const pct = c && c.previous ? Math.round((100 * (c.recent - c.previous)) / c.previous) : null;
              return (
                <div key={cat} className="text-xs">
                  <div className="flex items-center justify-between mb-1 text-[#183247]">
                    <span className="truncate">{cat}</span>
                    <span className="font-semibold text-[#61758A] text-[11px]">
                      {n}
                      {pct != null && <span className={pct > 0 ? 'text-[#C94F52]' : 'text-[#278B7A]'}> {pct > 0 ? '+' : ''}{pct}%</span>}
                    </span>
                  </div>
                  <div className="w-full h-1.5 bg-[#F5F7F8] rounded-full overflow-hidden border border-[#DFE6EA]">
                    <div style={{ width: `${(n / Math.max(1, incidents.length)) * 100}%`, backgroundColor: CATEGORY_COLORS[cat] ?? '#64748B' }} className="h-full rounded-full" />
                  </div>
                </div>
              );
            })}
            {byCategory.length === 0 && <p className="text-xs text-[#61758A]">No active incidents.</p>}
          </div>
        </div>

        <div className="p-4 bg-[#FFFFFF] border border-[#DFE6EA] rounded-xl shadow-xs">
          <div className="flex items-center justify-between mb-2">
            <h3 className="text-xs font-bold text-[#183247] flex items-center gap-1.5">
              <ShieldCheck className="w-3.5 h-3.5 text-[#21627F]" />
              Verification mix
            </h3>
            <span className="text-[11px] text-[#61758A]">Active now</span>
          </div>
          <div className="space-y-2">
            {byStatus.map(([st, n]) => (
              <div key={st} className="flex items-center justify-between text-xs p-1.5 rounded-md bg-[#F5F7F8] border border-[#DFE6EA]">
                <span className="flex items-center gap-2 text-[#183247]">
                  <span className="w-2.5 h-2.5 rounded-full" style={{ backgroundColor: STATUS_COLORS[st] }} />
                  {VERIFICATION_LABEL[st]}
                </span>
                <strong className="text-[#183247]">{n}</strong>
              </div>
            ))}
            {byStatus.length === 0 && <p className="text-xs text-[#61758A]">No active incidents.</p>}
          </div>
          <p className="text-[11px] text-[#61758A] mt-2 leading-snug">Corroborated means independent sources support the claim. Reports from one author never reach that.</p>
        </div>

        <div className="p-4 bg-[#FFFFFF] border border-[#DFE6EA] rounded-xl shadow-xs">
          <div className="flex items-center justify-between mb-2">
            <h3 className="text-xs font-bold text-[#183247] flex items-center gap-1.5">
              <Languages className="w-3.5 h-3.5 text-[#21627F]" />
              Language and tone of reports
            </h3>
            <span className="text-[11px] text-[#61758A]">{people.length} reported</span>
          </div>
          <div className="space-y-2 text-xs">
            <div>
              <span className="text-[11px] text-[#61758A] block mb-1">Language</span>
              <div className="flex flex-wrap gap-1.5">
                {byLanguage.map(([l, n]) => (
                  <span key={l} className="px-2 py-0.5 rounded bg-[#EDF2F5] text-[#183247]">
                    {l} <strong>{n}</strong>
                  </span>
                ))}
              </div>
            </div>
            <div>
              <span className="text-[11px] text-[#61758A] block mb-1">Sentiment (most common per incident)</span>
              <div className="flex flex-wrap gap-1.5">
                {bySentiment.map(([l, n]) => (
                  <span key={l} className="px-2 py-0.5 rounded bg-[#EDF2F5] text-[#183247]">
                    {l} <strong>{n}</strong>
                  </span>
                ))}
              </div>
            </div>
            {people.length === 0 && <p className="text-xs text-[#61758A]">No reported incidents right now.</p>}
          </div>
        </div>
      </div>
    </div>
  );
};
