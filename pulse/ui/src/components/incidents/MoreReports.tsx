import React, { useEffect, useMemo, useState } from 'react';
import { ExternalLink } from 'lucide-react';
import { CategoryMark } from '../layout/CategoryBar';
import { getJSON, useLive } from '../../api/LiveData';
import { useDay } from '../../api/Day';
import { shortLabel, useCategories } from '../../api/Categories';
import { fmtTime, sourceName } from '../../api/adapter';

/** Complaints that are kept but are not on the main list, each with the reason. */
export interface MoreReport {
  key: string;
  incident_id?: number;
  state: string;
  why: string;
  main_category: string | null;
  sub_category: string | null;
  place_said: string | null;
  summary: string | null;
  text: string;
  platform: string;
  url: string | null;
  posted_at: string | null;
  collected_at: string | null;
  language: string;
  copies: number;
  meta: { hashtags: string[]; agencies: string[]; media: string | null; place_tag: string | null; coordinates: [number, number] | null; reposts: number | null; replies: number | null };
}
interface Answer {
  counts: Record<string, number>;
  total: number;
  items: MoreReport[];
}

/** what the list filter shows: '' = the main list, 'ALL' = every other report, or one of the labels */
export type ListView = string;

/** Real problems whose only fault is a missing place or category. They stay in plain view under the main list; the owner asked that CUMTA sees them. */
export const IN_VIEW = ['No location', 'Uncategorised'];

export const useMoreReports = () => {
  const { date, query } = useDay();
  const { match, picked } = useCategories();
  const { lastFetch } = useLive();
  const [data, setData] = useState<Answer | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let off = false;
    setData(null);
    setFailed(false);
    getJSON<Answer>(`/api/more${query.replace('&', '?')}`)
      .then((j) => !off && setData(j))
      .catch(() => !off && setFailed(true));
    return () => {
      off = true;
    };
  }, [date, query, lastFetch]);
  // a report with no category cannot match a chosen one
  const items = useMemo(() => (data?.items ?? []).filter((x) => !picked.length || match({ main: x.main_category, sub: x.sub_category })), [data, match, picked]);
  const states = Object.keys(data?.counts ?? {});
  return { items, states, loading: !data && !failed, failed };
};

export const ListFilter: React.FC<{ value: ListView; onChange: (v: ListView) => void; main: number; items: MoreReport[]; states: string[] }> = ({ value, onChange, main, items, states }) => (
  <select
    value={value}
    onChange={(e) => onChange(e.target.value)}
    aria-label="Which reports to show"
    className="px-2.5 py-1.5 bg-[#F3F5F8] border border-[#DDE2E8] rounded-sm text-xs text-[#14181F] focus:outline-none focus:border-[#FFC20E]"
  >
    <option value="">Main list ({main})</option>
    <option value="ALL">More reports ({items.length})</option>
    {states.map((s) => (
      <option key={s} value={s}>
        {`\u00a0\u00a0${s} (${items.filter((x) => x.state === s).length})`}
      </option>
    ))}
  </select>
);

/** only what the platform or the post itself says; anything missing is left out */
const details = (x: MoreReport) => {
  const m = x.meta;
  return [
    m.agencies.length > 0 && `Tags ${m.agencies.join(', ')}`,
    m.hashtags.length > 0 && m.hashtags.slice(0, 4).map((t) => `#${t}`).join(' '),
    m.place_tag && `Place tag: ${m.place_tag} (a hint, not proof)`,
    m.reposts ? `${m.reposts} share${m.reposts === 1 ? '' : 's'}` : null,
    m.replies ? `${m.replies} repl${m.replies === 1 ? 'y' : 'ies'}` : null,
    x.copies > 1 && `${x.copies} posts with the same words`,
  ].filter(Boolean);
};
const headline = (x: MoreReport) => x.text.replace(/^\[Comment on video ".*?"\]\s*/s, '').split('\n')[0];

export const MoreReports: React.FC<{ view: ListView; items: MoreReport[]; loading: boolean; failed: boolean; filter?: React.ReactNode; onOpen: (incidentId: number) => void }> = ({
  view, items, loading, failed, filter, onOpen,
}) => {
  const under = view === '';                       // shown below the main list
  const rows = under ? items.filter((x) => IN_VIEW.includes(x.state)) : view === 'ALL' ? items : items.filter((x) => x.state === view);
  if (under && !rows.length) return null;
  return (
    <div className="bg-[#FFFFFF] border border-[#DDE2E8] rounded-sm overflow-hidden w-full">
      <div className="p-3 lg:p-3.5 border-b border-[#DDE2E8] flex flex-wrap items-center justify-between gap-2.5">
        <div className="flex-1 min-w-[220px]">
          {under && <h2 className="text-sm font-bold text-[#14181F]">Also reported: place or category not confirmed ({rows.length})</h2>}
          <p className="text-xs text-[#5A6472]">{under ? 'Problems people or papers reported that could not be put on the map. They are not in the counts above.' : 'Complaints we keep but do not count as incidents, and why.'}</p>
        </div>
        {filter}
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-left text-sm border-collapse min-w-[760px]">
          <thead>
            <tr className="bg-[#F3F5F8] text-[#5A6472] border-b border-[#DDE2E8] text-xs font-semibold uppercase tracking-wider">
              <th className="py-2.5 px-4">Label</th>
              <th className="py-2.5 px-4">Report</th>
              <th className="py-2.5 px-4">Place in the post</th>
              <th className="py-2.5 px-4">Posted</th>
              <th className="py-2.5 px-4">Source</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#DDE2E8]">
            {rows.map((x) => (
              <tr key={x.key} className="align-top">
                <td className="py-3 px-4 w-44">
                  <span className="text-xs font-semibold px-2 py-0.5 rounded-sm bg-[#E8ECF1] text-[#14181F] whitespace-nowrap">{x.state}</span>
                  <span className="block mt-1 text-xs text-[#5A6472]">{x.why}</span>
                </td>
                <td className="py-3 px-4 max-w-[26rem]">
                  <p className="text-sm text-[#14181F] break-words line-clamp-3" title={headline(x)}>{headline(x)}</p>
                  <p className="text-xs text-[#5A6472]">
                    {x.sub_category && <CategoryMark sub={x.sub_category} main={x.main_category} />}
                    {[x.sub_category ? shortLabel(x.sub_category) : 'Category not stated', ...details(x)].join(' · ')}
                  </p>
                  {x.incident_id && (
                    <button onClick={() => onOpen(x.incident_id!)} className="text-xs font-semibold underline text-[#14181F]">Open incident {x.incident_id}</button>
                  )}
                </td>
                <td className="py-3 px-4 text-sm text-[#14181F] max-w-[12rem] break-words">{x.place_said || <span className="text-xs text-[#5A6472]">{x.place_said === null ? 'Not recorded' : 'Not stated in the source'}</span>}</td>
                <td className="py-3 px-4 text-xs text-[#5A6472] whitespace-nowrap">{x.posted_at ? fmtTime(x.posted_at) : 'Not recorded'}</td>
                <td className="py-3 px-4 text-xs text-[#14181F] whitespace-nowrap">
                  {x.url ? (
                    <a href={x.url} target="_blank" rel="noreferrer" className="underline inline-flex items-center gap-1">{sourceName(x.platform)}<ExternalLink className="w-3 h-3" /></a>
                  ) : sourceName(x.platform)}
                  {x.meta.media && <a href={x.meta.media} target="_blank" rel="noreferrer" className="underline block mt-1">Photo or video</a>}
                </td>
              </tr>
            ))}
            {!rows.length && (
              <tr>
                <td colSpan={5} className="py-10 text-center text-sm text-[#5A6472]">
                  {failed ? 'The other reports could not be loaded.' : loading ? 'Loading…' : 'No other reports on this date.'}
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
};
