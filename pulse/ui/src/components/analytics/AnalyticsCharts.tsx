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
  'Traffic Congestion': '#1C1F24',
  'Waterlogging & Drainage': '#2E7D4F',
  'Potholes & Road Damage': '#BF7A0A',
  'Road Closures & Diversions': '#5F5B52',
  'Accidents & Hazards': '#B3261E',
  'Public Transport Disruptions': '#2E7D4F',
};

const STATUS_COLORS: Record<VerificationStatus, string> = {
  AGENCY_CONFIRMED: '#1C1F24',
  CORROBORATED: '#2E7D4F',
  UNVERIFIED: '#A29C8F',
  CONFLICTING: '#BF7A0A',
  REJECTED: '#B3261E',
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
      <div className="py-2.5 px-3.5 bg-[#FFFFFF] border border-[#D8D3C7] rounded-sm flex items-center gap-2.5 text-xs text-[#666257]">
        <Info className="w-4 h-4 text-[#1C1F24] shrink-0" />
        <span className="leading-snug">
          <strong className="text-[#1C1F24]">What these numbers are:</strong> counts of reports and incidents from the sources we collect, not measured traffic.
          Copied posts are merged, so many posts about one flooded subway count as one incident. TomTom-only incidents are excluded from history.
        </span>
      </div>
      {error && <div className="p-3 bg-[#B3261E]/10 border border-[#B3261E]/30 rounded-sm text-xs text-[#B3261E]">Could not load analytics: {error}</div>}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-3 items-stretch">
        <div className="lg:col-span-7 p-4 bg-[#FFFFFF] border border-[#D8D3C7] rounded-sm flex flex-col justify-between">
          <div>
            <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
              <div>
                <h3 className="text-sm font-bold text-[#1C1F24] flex items-center gap-1.5">
                  <TrendingUp className="w-4 h-4 text-[#1C1F24]" />
                  Incident volume over time
                </h3>
                <p className="text-xs text-[#666257]">Unique incidents compared with independent public reports (UTC days)</p>
              </div>
              <div className="flex items-center gap-3 text-xs text-[#666257]">
                <span className="flex items-center gap-1.5">
                  <span className="w-2.5 h-2.5 bg-[#1C1F24] rounded-xs" />
                  <strong className="text-[#1C1F24]">Incidents</strong>
                </span>
                <span className="flex items-center gap-1.5">
                  <span className="w-2.5 h-2.5 bg-[#CDC7B9] rounded-xs" />
                  Reports
                </span>
              </div>
            </div>
            <div className="h-56 flex items-end gap-1.5 pt-4 border-b border-[#D8D3C7]">
              {series.map((d) => (
                <div key={d.date} className="flex-1 flex flex-col items-center h-full justify-end group min-w-0">
                  <div className="w-full flex items-end justify-center gap-0.5 h-[170px]">
                    <div style={{ height: `${(d.reports / maxReports) * 160}px` }} className="w-1/3 bg-[#E3DED2] group-hover:bg-[#CDC7B9] rounded-t-xs" title={`${d.reports} reports`} />
                    <div style={{ height: `${(d.incidents / maxIncidents) * 160}px` }} className="w-1/2 bg-[#1C1F24] group-hover:bg-[#000000] rounded-t-xs" title={`${d.incidents} incidents`} />
                  </div>
                  <span className="text-[10px] font-medium text-[#666257] mt-1.5 block truncate">
                    {days <= 14 ? new Date(d.date + 'T00:00:00').toLocaleDateString('en-IN', { day: 'numeric', month: 'short' }) : d.date.slice(5)}
                  </span>
                </div>
              ))}
              {series.length === 0 && !error && <span className="text-xs text-[#666257] pb-4">Loading…</span>}
            </div>
          </div>
          <div className="mt-3 flex items-center justify-between text-xs text-[#666257]">
            <span>
              Total incidents: <strong className="text-[#1C1F24]">{series.reduce((a, d) => a + d.incidents, 0)}</strong>
            </span>
            <span>
              Total reports: <strong className="text-[#1C1F24]">{series.reduce((a, d) => a + d.reports, 0)}</strong>
            </span>
          </div>
        </div>

        <div className="lg:col-span-5 p-4 bg-[#FFFFFF] border border-[#D8D3C7] rounded-sm flex flex-col justify-between">
          <div>
            <div className="flex items-center justify-between gap-2 mb-3">
              <div>
                <h3 className="text-sm font-bold text-[#1C1F24] flex items-center gap-1.5">
                  <BarChart2 className="w-4 h-4 text-[#1C1F24]" />
                  Area comparison
                </h3>
                <p className="text-xs text-[#666257]">Localities with reported incidents</p>
              </div>
              <div className="flex items-center gap-1 bg-[#ECE8DE] p-0.5 rounded-sm text-[11px] font-medium text-[#666257]">
                {(['count', 'severity'] as const).map((k) => (
                  <button
                    key={k}
                    onClick={() => setAreaSort(k)}
                    className={`px-2 py-0.5 rounded-sm transition-colors ${areaSort === k ? 'bg-[#FFFFFF] text-[#1C1F24] font-bold' : 'hover:text-[#1C1F24]'}`}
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
                    <span className="text-[#1C1F24] font-semibold">
                      {loc.place}
                      {loc.hotspot && <span className="ml-1.5 text-[10px] font-semibold px-1.5 rounded-sm bg-[#B3261E]/10 text-[#B3261E]">repeat area</span>}
                    </span>
                    <span className="font-medium text-[#1C1F24]">
                      {loc.incidents} inc
                      <span className="text-[10px] font-semibold px-1.5 py-0.5 rounded-sm ml-1 bg-[#ECE8DE] text-[#1C1F24]">severity {loc.avg_severity}</span>
                    </span>
                  </div>
                  <div className="w-full h-2 bg-[#F6F3EC] rounded-full overflow-hidden border border-[#D8D3C7]">
                    <div style={{ width: `${(loc.incidents / maxLoc) * 100}%` }} className={`h-full rounded-full ${loc.avg_severity >= 70 ? 'bg-[#B3261E]' : 'bg-[#1C1F24]'}`} />
                  </div>
                </div>
              ))}
              {sortedLocalities.length === 0 && <p className="text-xs text-[#666257]">No reported incidents in this period.</p>}
            </div>
          </div>
          <div className="mt-3 pt-2 border-t border-[#D8D3C7] text-xs text-[#666257] flex items-center justify-between">
            <span>
              Most affected: <strong className="text-[#1C1F24]">{[...localities].sort((a, b) => b.score - a.score)[0]?.place ?? 'none yet'}</strong>
            </span>
            <span>
              Localities: <strong className="text-[#1C1F24]">{localities.length}</strong>
            </span>
          </div>
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
        <div className="p-4 bg-[#FFFFFF] border border-[#D8D3C7] rounded-sm">
          <div className="flex items-center justify-between mb-2">
            <h3 className="text-xs font-bold text-[#1C1F24] flex items-center gap-1.5">
              <PieChart className="w-3.5 h-3.5 text-[#1C1F24]" />
              Issue categories
            </h3>
            <span className="text-[11px] text-[#666257]">Active now</span>
          </div>
          <div className="space-y-2">
            {byCategory.map(([cat, n]) => {
              const c = changeByLabel[cat];
              const pct = c && c.previous ? Math.round((100 * (c.recent - c.previous)) / c.previous) : null;
              return (
                <div key={cat} className="text-xs">
                  <div className="flex items-center justify-between mb-1 text-[#1C1F24]">
                    <span className="truncate">{cat}</span>
                    <span className="font-semibold text-[#666257] text-[11px]">
                      {n}
                      {pct != null && <span className={pct > 0 ? 'text-[#B3261E]' : 'text-[#2E7D4F]'}> {pct > 0 ? '+' : ''}{pct}%</span>}
                    </span>
                  </div>
                  <div className="w-full h-1.5 bg-[#F6F3EC] rounded-full overflow-hidden border border-[#D8D3C7]">
                    <div style={{ width: `${(n / Math.max(1, incidents.length)) * 100}%`, backgroundColor: CATEGORY_COLORS[cat] ?? '#5F5B52' }} className="h-full rounded-full" />
                  </div>
                </div>
              );
            })}
            {byCategory.length === 0 && <p className="text-xs text-[#666257]">No active incidents.</p>}
          </div>
        </div>

        <div className="p-4 bg-[#FFFFFF] border border-[#D8D3C7] rounded-sm">
          <div className="flex items-center justify-between mb-2">
            <h3 className="text-xs font-bold text-[#1C1F24] flex items-center gap-1.5">
              <ShieldCheck className="w-3.5 h-3.5 text-[#1C1F24]" />
              Verification mix
            </h3>
            <span className="text-[11px] text-[#666257]">Active now</span>
          </div>
          <div className="space-y-2">
            {byStatus.map(([st, n]) => (
              <div key={st} className="flex items-center justify-between text-xs p-1.5 rounded-sm bg-[#F6F3EC] border border-[#D8D3C7]">
                <span className="flex items-center gap-2 text-[#1C1F24]">
                  <span className="w-2.5 h-2.5 rounded-full" style={{ backgroundColor: STATUS_COLORS[st] }} />
                  {VERIFICATION_LABEL[st]}
                </span>
                <strong className="text-[#1C1F24]">{n}</strong>
              </div>
            ))}
            {byStatus.length === 0 && <p className="text-xs text-[#666257]">No active incidents.</p>}
          </div>
          <p className="text-[11px] text-[#666257] mt-2 leading-snug">Corroborated means independent sources support the claim. Reports from one author never reach that.</p>
        </div>

        <div className="p-4 bg-[#FFFFFF] border border-[#D8D3C7] rounded-sm">
          <div className="flex items-center justify-between mb-2">
            <h3 className="text-xs font-bold text-[#1C1F24] flex items-center gap-1.5">
              <Languages className="w-3.5 h-3.5 text-[#1C1F24]" />
              Language and tone of reports
            </h3>
            <span className="text-[11px] text-[#666257]">{people.length} reported</span>
          </div>
          <div className="space-y-2 text-xs">
            <div>
              <span className="text-[11px] text-[#666257] block mb-1">Language</span>
              <div className="flex flex-wrap gap-1.5">
                {byLanguage.map(([l, n]) => (
                  <span key={l} className="px-2 py-0.5 rounded-sm bg-[#ECE8DE] text-[#1C1F24]">
                    {l} <strong>{n}</strong>
                  </span>
                ))}
              </div>
            </div>
            <div>
              <span className="text-[11px] text-[#666257] block mb-1">Sentiment (most common per incident)</span>
              <div className="flex flex-wrap gap-1.5">
                {bySentiment.map(([l, n]) => (
                  <span key={l} className="px-2 py-0.5 rounded-sm bg-[#ECE8DE] text-[#1C1F24]">
                    {l} <strong>{n}</strong>
                  </span>
                ))}
              </div>
            </div>
            {people.length === 0 && <p className="text-xs text-[#666257]">No reported incidents right now.</p>}
          </div>
        </div>
      </div>
    </div>
  );
};
