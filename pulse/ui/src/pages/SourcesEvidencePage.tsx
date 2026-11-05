import React from 'react';
import { Database, Info, XCircle } from 'lucide-react';
import { useLive } from '../api/LiveData';
import { ago } from '../api/adapter';

const STATUS_STYLE: Record<string, string> = {
  active: 'text-[#278B7A] bg-[#278B7A]/10',
  quiet: 'text-[#61758A] bg-[#EDF2F5]',
  'none yet': 'text-[#D99535] bg-[#D99535]/10',
  'on demand': 'text-[#21627F] bg-[#21627F]/10',
};

const NOT_USED: { name: string; why: string }[] = [
  { name: 'X (Twitter), Instagram, Facebook', why: 'No free official access, and scraping them breaks their terms. Not used.' },
  { name: 'Official agency feeds (traffic police, metro, corporation)', why: 'No authorised real-time feed is available. Only clearly marked simulated advisories exist, for demonstration.' },
  { name: 'Citizen messaging apps', why: 'Replies to follow-up messages are simulated. Nothing is sent to real people.' },
];

export const SourcesEvidencePage: React.FC = () => {
  const live = useLive();
  const active = live.sources.filter((s) => s.status === 'active').length;

  return (
    <div className="p-4 lg:p-6 space-y-4 max-w-[1536px] mx-auto w-full">
      <div className="flex flex-wrap items-center justify-between gap-3 pb-3 border-b border-[#DFE6EA]">
        <div>
          <h1 className="text-xl lg:text-2xl font-bold tracking-tight text-[#183247]">Sources &amp; Evidence</h1>
          <p className="text-xs md:text-sm text-[#61758A]">What each source has actually delivered, and how much of it became an incident.</p>
        </div>
      </div>

      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        {[
          { label: 'Posts collected', value: live.postsTotal.toLocaleString(), note: 'all sources, all time' },
          { label: 'Waiting to be read', value: live.postsPending.toLocaleString(), note: 'not yet processed' },
          { label: 'Sources with new items', value: `${active} of ${live.sources.length}`, note: 'recently' },
          { label: 'Became incident evidence', value: live.sources.reduce((a, s) => a + s.in_incidents, 0).toLocaleString(), note: 'posts and feed records' },
        ].map((c) => (
          <div key={c.label} className="py-2.5 px-3.5 bg-[#FFFFFF] border border-[#DFE6EA] rounded-lg shadow-xs">
            <span className="text-xs text-[#61758A] font-medium block">{c.label}</span>
            <span className="text-xl lg:text-2xl font-bold text-[#183247] mt-0.5 block">{c.value}</span>
            <span className="text-[10px] text-[#61758A]">{c.note}</span>
          </div>
        ))}
      </div>

      <div className="bg-[#FFFFFF] border border-[#DFE6EA] rounded-xl shadow-xs overflow-x-auto">
        <table className="w-full text-sm min-w-[900px]">
          <thead>
            <tr className="text-left text-xs text-[#61758A] border-b border-[#DFE6EA] bg-[#F5F7F8]">
              <th className="py-2.5 px-4 font-semibold">Source</th>
              <th className="py-2.5 px-4 font-semibold">How it is collected</th>
              <th className="py-2.5 px-4 font-semibold">Status</th>
              <th className="py-2.5 px-4 font-semibold text-right">Collected</th>
              <th className="py-2.5 px-4 font-semibold text-right">Last 24 h</th>
              <th className="py-2.5 px-4 font-semibold text-right">In incidents</th>
              <th className="py-2.5 px-4 font-semibold">Last new item</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#DFE6EA]">
            {live.sources.map((s) => (
              <tr key={s.id} className="hover:bg-[#F5F7F8]">
                <td className="py-3 px-4">
                  <div className="font-semibold text-[#183247] flex items-center gap-2">
                    <Database className="w-3.5 h-3.5 text-[#21627F]" />
                    {s.name}
                    {s.simulated && <span className="text-[10px] font-semibold px-1.5 py-0.5 rounded bg-[#21627F]/10 text-[#21627F]">SIMULATED</span>}
                  </div>
                  <div className="text-xs text-[#61758A] ml-5">{s.kind}</div>
                </td>
                <td className="py-3 px-4 text-xs text-[#61758A] max-w-xs">
                  {s.how}
                  {s.every_min > 0 && <span className="block">every ~{s.every_min} min</span>}
                </td>
                <td className="py-3 px-4">
                  <span className={`text-xs font-semibold px-2 py-0.5 rounded ${STATUS_STYLE[s.status]}`}>{s.status}</span>
                </td>
                <td className="py-3 px-4 text-right font-semibold text-[#183247]">{s.collected.toLocaleString()}</td>
                <td className="py-3 px-4 text-right text-[#183247]">{s.last24h.toLocaleString()}</td>
                <td className="py-3 px-4 text-right text-[#183247]">{s.in_incidents.toLocaleString()}</td>
                <td className="py-3 px-4 text-xs text-[#61758A] whitespace-nowrap">{s.last_new ? ago(s.last_new) : 'never'}</td>
              </tr>
            ))}
            {live.sources.length === 0 && (
              <tr>
                <td colSpan={7} className="py-8 text-center text-[#61758A] text-sm">
                  Loading sources…
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
      <p className="text-xs text-[#61758A] flex items-start gap-1.5">
        <Info className="w-3.5 h-3.5 mt-0.5 shrink-0 text-[#21627F]" />
        “Quiet” means no new item arrived recently (the source may simply have nothing to report), not that it is broken. Most collected posts are not
        about mobility and are filtered out, which is why “In incidents” is much smaller than “Collected”.
      </p>

      <div className="p-4 bg-[#FFFFFF] border border-[#DFE6EA] rounded-xl shadow-xs">
        <h2 className="text-sm font-bold text-[#183247] mb-2">What we do not use, and why</h2>
        <div className="space-y-2">
          {NOT_USED.map((n) => (
            <div key={n.name} className="flex items-start gap-2 text-sm">
              <XCircle className="w-4 h-4 mt-0.5 shrink-0 text-[#C94F52]" />
              <span>
                <strong className="text-[#183247]">{n.name}.</strong> <span className="text-[#61758A]">{n.why}</span>
              </span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
};
