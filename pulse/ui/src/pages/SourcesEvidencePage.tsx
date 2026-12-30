import React, { useEffect, useState } from 'react';
import { Database, Info, XCircle } from 'lucide-react';
import { getJSON, useLive } from '../api/LiveData';
import { ago } from '../api/adapter';
import { dmy, useDay } from '../api/Day';
import { SourcesRead } from '../components/incidents/SourcesRead';

const STATUS_STYLE: Record<string, string> = {
  active: 'text-[#0F8F47] bg-[#0F8F47]/10',
  quiet: 'text-[#5A6472] bg-[#E8ECF1]',
  'none yet': 'text-[#C77700] bg-[#C77700]/10',
  'on demand': 'text-[#1D6FE0] bg-[#1D6FE0]/10',
};

const NOT_USED: { name: string; why: string }[] = [
  { name: 'X (Twitter), Instagram, Facebook', why: 'No free official access, and scraping them breaks their terms. Not used.' },
  { name: 'Official agency feeds (traffic police, metro, corporation)', why: 'No live feed is available. Public notice pages of CMRL, MTC and Southern Railway are read instead; typed demo advisories are marked SIMULATED.' },
  { name: 'Citizen messaging apps', why: 'Replies to follow-up messages are simulated. Nothing is sent to real people.' },
];

export const SourcesEvidencePage: React.FC = () => {
  const live = useLive();
  const { date, isToday } = useDay();
  const [bus, setBus] = useState<{ text: string; credit: string; credit_url: string } | null>(null);
  useEffect(() => {
    getJSON<typeof bus>('/api/bus-speeds').then(setBus).catch(() => setBus(null));
  }, []);
  const active = live.sources.filter((s) => s.status === 'active').length;

  return (
    <div className="p-4 lg:p-6 space-y-4 max-w-[1536px] mx-auto w-full">
      <div className="flex flex-wrap items-center justify-between gap-3 pb-3 border-b border-[#DDE2E8]">
        <div>
          <h1 className="text-xl lg:text-2xl font-bold tracking-tight text-[#14181F]">Sources &amp; Evidence</h1>
          <p className="text-xs md:text-sm text-[#5A6472]">What each source delivered, and how much became an incident.</p>
        </div>
      </div>

      <div className="py-2.5 px-3.5 bg-[#FFFFFF] border border-[#DDE2E8] rounded-sm text-[#5A6472]">
        <h2 className="text-xs font-bold text-[#14181F] mb-1">{isToday ? 'Latest fetch' : `Read for ${dmy(date)}`}</h2>
        <SourcesRead />
        {bus && (
          <p className="text-[11px] mt-1">
            {bus.text} <a href={bus.credit_url} target="_blank" rel="noreferrer" className="underline">{bus.credit}</a>
          </p>
        )}
        {!isToday && <p className="text-[11px] mt-1">The figures below are for all dates together, as of now.</p>}
      </div>

      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        {[
          { label: 'Posts collected', value: live.postsTotal.toLocaleString(), note: 'all sources, all time' },
          { label: 'Waiting to be read', value: live.postsPending.toLocaleString(), note: 'not yet processed' },
          { label: 'Sources with new items', value: `${active} of ${live.sources.length}`, note: 'recently' },
          { label: 'Became incident evidence', value: live.sources.reduce((a, s) => a + s.in_incidents, 0).toLocaleString(), note: 'posts and feed records' },
        ].map((c) => (
          <div key={c.label} className="py-2.5 px-3.5 bg-[#FFFFFF] border border-[#DDE2E8] rounded-sm">
            <span className="text-xs text-[#5A6472] font-medium block">{c.label}</span>
            <span className="text-xl lg:text-2xl font-bold text-[#14181F] mt-0.5 block">{c.value}</span>
            <span className="text-[10px] text-[#5A6472]">{c.note}</span>
          </div>
        ))}
      </div>

      <div className="bg-[#FFFFFF] border border-[#DDE2E8] rounded-sm overflow-x-auto">
        <table className="w-full text-sm min-w-[900px]">
          <thead>
            <tr className="text-left text-xs text-[#5A6472] border-b border-[#DDE2E8] bg-[#F3F5F8]">
              <th className="py-2.5 px-4 font-semibold">Source</th>
              <th className="py-2.5 px-4 font-semibold">How it is collected</th>
              <th className="py-2.5 px-4 font-semibold">Status</th>
              <th className="py-2.5 px-4 font-semibold text-right">Collected</th>
              <th className="py-2.5 px-4 font-semibold text-right">Last 24 h</th>
              <th className="py-2.5 px-4 font-semibold text-right">In incidents</th>
              <th className="py-2.5 px-4 font-semibold">Last new item</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#DDE2E8]">
            {live.sources.map((s) => (
              <tr key={s.id} className="hover:bg-[#F3F5F8]">
                <td className="py-3 px-4">
                  <div className="font-semibold text-[#14181F] flex items-center gap-2">
                    {s.name}
                    {s.simulated && <span className="text-[10px] font-semibold px-1.5 py-0.5 rounded-sm bg-[#1D6FE0]/10 text-[#1D6FE0]">SIMULATED</span>}
                  </div>
                  <div className="text-xs text-[#5A6472] ml-5">{s.kind}</div>
                </td>
                <td className="py-3 px-4 text-xs text-[#5A6472] max-w-xs">
                  {s.how}
                  {s.every_min > 0 && <span className="block">{s.every_min >= 1440 ? 'once a day' : `every ~${s.every_min} min`}</span>}
                </td>
                <td className="py-3 px-4">
                  <span className={`text-xs font-semibold px-2 py-0.5 rounded-sm ${STATUS_STYLE[s.status]}`}>{s.status}</span>
                </td>
                <td className="py-3 px-4 text-right font-semibold text-[#14181F]">{s.collected.toLocaleString()}</td>
                <td className="py-3 px-4 text-right text-[#14181F]">{s.last24h.toLocaleString()}</td>
                <td className="py-3 px-4 text-right text-[#14181F]">{s.in_incidents.toLocaleString()}</td>
                <td className="py-3 px-4 text-xs text-[#5A6472] whitespace-nowrap">{s.last_new ? ago(s.last_new) : 'never'}</td>
              </tr>
            ))}
            {live.sources.length === 0 && (
              <tr>
                <td colSpan={7} className="py-8 text-center text-[#5A6472] text-sm">
                  Loading sources…
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
      <p className="text-xs text-[#5A6472] flex items-start gap-1.5">
        “Quiet” means no new item arrived recently (the source may simply have nothing to report), not that it is broken. Most collected posts are not
        about mobility and are filtered out, which is why “In incidents” is much smaller than “Collected”.
      </p>

      <div className="p-4 bg-[#FFFFFF] border border-[#DDE2E8] rounded-sm">
        <h2 className="text-sm font-bold text-[#14181F] mb-2">What we do not use, and why</h2>
        <div className="space-y-2">
          {NOT_USED.map((n) => (
            <div key={n.name} className="flex items-start gap-2 text-sm">
              <XCircle className="w-4 h-4 mt-0.5 shrink-0 text-[#D12B1F]" />
              <span>
                <strong className="text-[#14181F]">{n.name}.</strong> <span className="text-[#5A6472]">{n.why}</span>
              </span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
};
