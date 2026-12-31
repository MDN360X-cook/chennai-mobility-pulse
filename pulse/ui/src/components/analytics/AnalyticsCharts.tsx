import React, { useEffect, useMemo, useState } from 'react';
import { TrendingUp, BarChart2, PieChart, ShieldCheck, Languages, Info } from 'lucide-react';
import { Incident, VerificationStatus } from '../../types/mobility';
import { mainColour, mainOf, pairLabel, useCategories } from '../../api/Categories';
import { useDay } from '../../api/Day';
import { LocalityStat, TrendsResponse, getJSON } from '../../api/LiveData';
import { VERIFICATION_LABEL } from '../../api/adapter';

export type Range = 7 | 14 | 30 | 90;

interface AnalyticsChartsProps {
  days: Range;
  incidents: Incident[];
}

const STATUS_COLORS: Record<VerificationStatus, string> = {
  AGENCY_CONFIRMED: '#1D6FE0',
  CORROBORATED: '#0F8F47',
  LIKELY: '#7CC49A',
  UNVERIFIED: '#9AA4B2',
  OLD_NEWS: '#5A6472',
  PENDING: '#C9D0D9',
  CONFLICTING: '#C77700',
  REJECTED: '#D12B1F',
};

const tally = <T,>(items: T[], key: (x: T) => string) =>
  Object.entries(items.reduce<Record<string, number>>((a, x) => ({ ...a, [key(x)]: (a[key(x)] ?? 0) + 1 }), {})).sort((a, b) => b[1] - a[1]);

export const AnalyticsCharts: React.FC<AnalyticsChartsProps> = ({ days, incidents }) => {
  const { query: cats } = useCategories();
  const { isToday, query: dayQuery } = useDay();
  const query = cats + dayQuery;
  const when = isToday ? 'Active now' : 'On this date';
  const [areaSort, setAreaSort] = useState<'count' | 'severity'>('count');
  const [trends, setTrends] = useState<TrendsResponse | null>(null);
  const [localities, setLocalities] = useState<LocalityStat[]>([]);
  const [wards, setWards] = useState<{ wards: { ward: string; incidents: number }[]; without_ward: number } | null>(null);
  const [error, setError] = useState('');

  useEffect(() => {
    let cancelled = false;
    setError('');
    Promise.all([getJSON<TrendsResponse>(`/api/analytics/trends?days=${days}${query}`), getJSON<{ localities: LocalityStat[] }>(`/api/analytics/localities?days=${days}${query}`)])
      .then(([t, l]) => {
        if (cancelled) return;
        setTrends(t);
        setLocalities(l.localities);
      })
      .catch((e) => !cancelled && setError(String(e)));
    getJSON<typeof wards>(`/api/analytics/wards?days=${days}${query}`).then((w) => !cancelled && setWards(w)).catch(() => !cancelled && setWards(null));
    return () => {
      cancelled = true;
    };
  }, [days, query]);

  const series = trends?.days ?? [];
  // incidents and reports share one scale, so that their bars can be compared
  const maxDay = Math.max(1, ...series.map((d) => Math.max(d.incidents, d.reports)));
  const step = [1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000, 2500, 5000].find((x) => maxDay / x <= 4) ?? Math.ceil(maxDay / 4);
  const top = Math.ceil(maxDay / step) * step;
  const ticks = Array.from({ length: top / step + 1 }, (_, i) => i * step);
  const sortedLocalities = useMemo(
    () => [...localities].sort((a, b) => (areaSort === 'count' ? b.incidents - a.incidents : b.avg_severity - a.avg_severity)),
    [localities, areaSort],
  );
  const maxLoc = Math.max(1, ...localities.map((l) => l.incidents));

  const byCategory = tally(incidents, (i) => i.sub ?? i.categoryRaw);
  const byStatus = tally(incidents, (i) => i.verificationStatus) as [VerificationStatus, number][];
  // change per subcategory between the two halves of the window
  const change = Object.fromEntries((trends?.sub_change ?? []).map((c) => [c.category, c]));

  const people = incidents.filter((i) => !i.feedOnly);
  const byLanguage = tally(people, (i) => i.aiInterpretation.detectedLanguage);
  const bySentiment = tally(people, (i) => i.aiInterpretation.infrastructureSentiment);

  return (
    <div className="space-y-4">
      <div className="py-2.5 px-3.5 card flex items-center gap-2.5 text-xs text-[#5A6472]">
        <span className="leading-snug">
          <strong className="text-[#14181F]">What these numbers are:</strong> counts of reports and incidents from the sources we collect, not measured traffic.
          Copied posts are merged, so many posts about one flooded subway count as one incident. Incidents known only from a railway record are excluded from history.
        </span>
      </div>
      {error && <div className="p-3 bg-[#D12B1F]/10 border border-[#D12B1F]/30 rounded-sm text-xs text-[#D12B1F]">Could not load analytics: {error}</div>}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-3 items-stretch">
        <div className="lg:col-span-7 p-4 card flex flex-col justify-between">
          <div>
            <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
              <div>
                <h3 className="text-sm font-bold text-[#14181F] flex items-center gap-1.5">
                  Incident volume over time
                </h3>
                <p className="text-xs text-[#5A6472]">Unique incidents compared with public reports (Chennai dates)</p>
              </div>
              <div className="flex items-center gap-3 text-xs text-[#5A6472]">
                <span className="flex items-center gap-1.5">
                  <span className="w-2.5 h-2.5 bg-[#14181F] rounded-xs !text-white" />
                  <strong className="text-[#14181F]">Incidents</strong>
                </span>
                <span className="flex items-center gap-1.5">
                  <span className="w-2.5 h-2.5 bg-[#C9D0D9] rounded-xs" />
                  Reports
                </span>
              </div>
            </div>
            <div className="relative pl-7 pt-2">
              {series.length > 0 && (
                <div className="absolute inset-x-0 top-2 h-[270px]" aria-hidden="true">
                  {ticks.map((t) => (
                    <div key={t} className="absolute inset-x-0 flex items-center" style={{ bottom: `${(t / top) * 100}%`, height: 0 }}>
                      <span className="w-6 pr-1.5 text-right text-xs text-[#5A6472]">{t}</span>
                      <span className={`flex-1 border-t ${t ? 'border-[#EBEBF0]' : 'border-[#C9D0D9]'}`} />
                    </div>
                  ))}
                </div>
              )}
            <div className={`relative flex items-end ${days > 30 ? 'gap-px' : 'gap-0.5 sm:gap-1.5'}`}>
              {series.map((d, i) => (
                <div key={d.date} className="flex-1 flex flex-col items-center justify-end group min-w-0" title={d.recorded === false ? `${d.date}: not recorded` : `${d.date}: ${d.incidents} incidents, ${d.reports} reports`}>
                  <div className={`w-full flex items-end justify-center h-[270px] ${days > 30 ? '' : 'gap-0.5'}`}>
                    <div style={{ height: `${(d.reports / top) * 100}%` }} className="flex-1 max-w-5 bg-[#C9D0D9] group-hover:bg-[#9AA4B2] rounded-t-xs" />
                    <div style={{ height: `${(d.incidents / top) * 100}%` }} className="flex-1 max-w-5 bg-[#14181F] group-hover:opacity-90 rounded-t-xs !text-white" />
                  </div>
                  <span className="relative h-9 w-full mt-1.5 text-xs text-[#5A6472]">
                    {(series.length - 1 - i) % (days <= 7 ? 1 : days <= 14 ? 2 : days <= 30 ? 5 : 15) === 0 && (
                      <span className="absolute left-1/2 -translate-x-1/2 text-center leading-tight whitespace-nowrap">
                        {new Date(d.date + 'T00:00:00').getDate()}<br />{new Date(d.date + 'T00:00:00').toLocaleDateString('en-IN', { month: 'short' })}
                      </span>
                    )}
                    {d.recorded === false && <span className="sr-only">{d.date}, not recorded</span>}
                  </span>
                </div>
              ))}
              {series.length === 0 && !error && <span className="text-xs text-[#5A6472] pb-4">Loading…</span>}
            </div>
            </div>
          </div>
          <div className="mt-3 flex items-center justify-between text-xs text-[#5A6472]">
            <span>
              Total incidents: <strong className="text-[#14181F]">{series.reduce((a, d) => a + d.incidents, 0)}</strong>
            </span>
            <span>
              Total reports: <strong className="text-[#14181F]">{series.reduce((a, d) => a + d.reports, 0)}</strong>
            </span>
          </div>
        </div>

        <div className="lg:col-span-5 p-4 card flex flex-col justify-between">
          <div>
            <div className="flex items-center justify-between gap-2 mb-3">
              <div>
                <h3 className="text-sm font-bold text-[#14181F] flex items-center gap-1.5">
                  Area comparison
                </h3>
                <p className="text-xs text-[#5A6472]">Localities with reported incidents</p>
              </div>
              <div className="flex items-center gap-1 bg-[#EFEFF3] p-0.5 rounded-sm text-xs font-medium text-[#5A6472]">
                {(['count', 'severity'] as const).map((k) => (
                  <button
                    key={k}
                    onClick={() => setAreaSort(k)}
                    className={`px-2 py-0.5 rounded-sm transition-colors ${areaSort === k ? 'bg-[#FFFFFF] text-[#14181F] font-bold' : 'hover:text-[#14181F]'}`}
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
                    <span className="text-[#14181F] font-semibold">
                      {loc.place}
                      {loc.hotspot && <span className="ml-1.5 text-[11px] font-semibold px-1.5 rounded-sm bg-[#D12B1F]/10 text-[#D12B1F]">repeat area</span>}
                    </span>
                    <span className="font-medium text-[#14181F]">
                      {loc.incidents} incident{loc.incidents === 1 ? '' : 's'}
                      <span className="text-[11px] font-semibold px-1.5 py-0.5 rounded-sm ml-1 bg-[#EFEFF3] text-[#14181F]">severity {loc.avg_severity}</span>
                    </span>
                  </div>
                  <div className="w-full h-2 bg-[#F5F5F7] rounded-full overflow-hidden border border-[#EBEBF0]">
                    <div style={{ width: `${(loc.incidents / maxLoc) * 100}%` }} className={`h-full rounded-full ${loc.avg_severity >= 70 ? 'bg-[#D12B1F]' : 'bg-[#14181F] !text-white'}`} />
                  </div>
                </div>
              ))}
              {sortedLocalities.length === 0 && <p className="text-xs text-[#5A6472]">No reported incidents in this period.</p>}
            </div>
          </div>
          {wards && (
            <p className="mt-3 pt-2 border-t border-[#EBEBF0] text-xs text-[#5A6472]">
              By ward: {wards.wards.length ? <strong className="text-[#14181F]">{wards.wards.slice(0, 5).map((w) => `${w.ward} (${w.incidents})`).join('; ')}</strong> : 'none yet'}.
              {wards.without_ward > 0 && ` ${wards.without_ward} more have only an area or a road, so their ward is not known.`}
            </p>
          )}
          <div className="mt-3 pt-2 border-t border-[#EBEBF0] text-xs text-[#5A6472] flex items-center justify-between">
            <span>
              Most affected: <strong className="text-[#14181F]">{[...localities].sort((a, b) => b.score - a.score)[0]?.place ?? 'none yet'}</strong>
            </span>
            <span>
              Localities: <strong className="text-[#14181F]">{localities.length}</strong>
            </span>
          </div>
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <div className="p-4 card">
          <div className="flex items-center justify-between mb-2">
            <h3 className="text-xs font-bold text-[#14181F] flex items-center gap-1.5">
              Issue categories
            </h3>
            <span className="text-xs text-[#5A6472]">{when}</span>
          </div>
          <div className="space-y-2">
            {byCategory.map(([cat, n]) => {
              const c = change[cat];
              const pct = c && c.previous ? Math.round((100 * (c.recent - c.previous)) / c.previous) : null;
              return (
                <div key={cat} className="text-xs">
                  <div className="flex items-center justify-between mb-1 text-[#14181F]">
                    <span className="truncate" title={pairLabel(cat)}>{pairLabel(cat)}</span>
                    <span className="font-semibold text-[#5A6472] text-xs">
                      {n}
                      {pct != null && <span className={pct > 0 ? 'text-[#D12B1F]' : 'text-[#0F8F47]'}> {pct > 0 ? '+' : ''}{pct}%</span>}
                    </span>
                  </div>
                  <div className="w-full h-1.5 bg-[#F5F5F7] rounded-full overflow-hidden border border-[#EBEBF0]">
                    <div style={{ width: `${(n / Math.max(1, incidents.length)) * 100}%`, backgroundColor: mainColour(mainOf(cat)) }} className="h-full rounded-full" />
                  </div>
                </div>
              );
            })}
            {byCategory.length === 0 && <p className="text-xs text-[#5A6472]">No active incidents.</p>}
          </div>
        </div>

        <div className="p-4 card">
          <div className="flex items-center justify-between mb-2">
            <h3 className="text-xs font-bold text-[#14181F] flex items-center gap-1.5">
              Verification mix
            </h3>
            <span className="text-xs text-[#5A6472]">{when}</span>
          </div>
          <div className="space-y-2">
            {byStatus.map(([st, n]) => (
              <div key={st} className="flex items-center justify-between text-xs p-1.5 rounded-sm bg-[#F5F5F7] border border-[#EBEBF0]">
                <span className="flex items-center gap-2 text-[#14181F]">
                  <span className="w-2.5 h-2.5 rounded-full" style={{ backgroundColor: STATUS_COLORS[st] }} />
                  {VERIFICATION_LABEL[st]}
                </span>
                <strong className="text-[#14181F]">{n}</strong>
              </div>
            ))}
            {byStatus.length === 0 && <p className="text-xs text-[#5A6472]">No active incidents.</p>}
          </div>
          <p className="text-[11px] text-[#5A6472] mt-2 leading-snug">Strong: 3 or more sources agree, or 2 and measured data. Likely: 2 sources, or several people on different days.</p>
        </div>

        <div className="p-4 card">
          <div className="flex items-center justify-between mb-2">
            <h3 className="text-xs font-bold text-[#14181F] flex items-center gap-1.5">
              Language and tone of reports
            </h3>
            <span className="text-[11px] text-[#5A6472]">{people.length} reported</span>
          </div>
          <div className="space-y-2 text-xs">
            <div>
              <span className="text-[11px] text-[#5A6472] block mb-1">Language</span>
              <div className="flex flex-wrap gap-1.5">
                {byLanguage.map(([l, n]) => (
                  <span key={l} className="px-2 py-0.5 rounded-sm bg-[#EFEFF3] text-[#14181F]">
                    {l} <strong>{n}</strong>
                  </span>
                ))}
              </div>
            </div>
            <div>
              <span className="text-[11px] text-[#5A6472] block mb-1">Sentiment (most common per incident)</span>
              <div className="flex flex-wrap gap-1.5">
                {bySentiment.map(([l, n]) => (
                  <span key={l} className="px-2 py-0.5 rounded-sm bg-[#EFEFF3] text-[#14181F]">
                    {l} <strong>{n}</strong>
                  </span>
                ))}
              </div>
            </div>
            {people.length === 0 && <p className="text-xs text-[#5A6472]">{isToday ? 'No reported incidents right now.' : 'No reported incidents on this date.'}</p>}
          </div>
        </div>
      </div>
    </div>
  );
};
