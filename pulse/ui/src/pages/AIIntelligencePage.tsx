import React from 'react';
import { AlertTriangle, Flame, History, Repeat, Zap } from 'lucide-react';
import { Incident } from '../types/mobility';
import { useLive } from '../api/LiveData';
import { VERIFICATION_LABEL, VERIFICATION_STYLE, ago, uiCategory } from '../api/adapter';

interface AIIntelligencePageProps {
  incidents: Incident[];
  onNavigateToIncident: (id: string) => void;
}

const statusWord = (s: string) => s.replace(/_/g, ' ');

export const AIIntelligencePage: React.FC<AIIntelligencePageProps> = ({ incidents, onNavigateToIncident }) => {
  const live = useLive();
  const insights = live.insights;
  const people = incidents.filter((i) => !i.feedOnly);
  const top = people.slice(0, 4);
  // TomTom "detected by the feed" status lines are noise here; keep changes that came from reports or reviewers
  const changes = (insights?.status_changes ?? []).filter((c) => !/detected by the TomTom/i.test(c.note)).slice(0, 8);

  return (
    <div className="p-4 lg:p-6 space-y-4 max-w-[1536px] mx-auto w-full">
      <div className="pb-3 border-b border-[#D8D3C7]">
        <h1 className="text-xl lg:text-2xl font-bold tracking-tight text-[#1C1F24]">Chennai Mobility Briefing</h1>
        <p className="text-xs md:text-sm text-[#666257]">
          What the collected evidence shows right now. This page summarises and compares; it does not forecast.
        </p>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-3">
        <section className="lg:col-span-7 p-4 bg-[#FFFFFF] border border-[#D8D3C7] rounded-sm space-y-3">
          <h2 className="text-sm font-bold text-[#1C1F24] flex items-center gap-1.5">
            <AlertTriangle className="w-4 h-4 text-[#BF7A0A]" />
            Needs attention now
          </h2>
          {top.length === 0 && <p className="text-sm text-[#666257]">No incidents reported by people are active right now.</p>}
          {top.map((i) => (
            <div key={i.id} onClick={() => onNavigateToIncident(i.id)} className="p-3 border border-[#D8D3C7] rounded-sm hover:border-[#1C1F24] cursor-pointer transition-colors">
              <div className="flex items-center justify-between gap-2">
                <span className="text-sm font-bold text-[#1C1F24]">{i.title}</span>
                <span className={`text-[11px] font-semibold px-2 py-0.5 rounded-sm ${VERIFICATION_STYLE[i.verificationStatus]}`}>{VERIFICATION_LABEL[i.verificationStatus]}</span>
              </div>
              <p className="text-xs text-[#666257] mt-1">
                {i.severity.toLowerCase()} · {i.relatedReportCount} report{i.relatedReportCount === 1 ? '' : 's'} ({i.independentCount} independent) · last report {ago(i.lastSeenAt)}
              </p>
              <p className="text-xs text-[#1C1F24] mt-1.5">{i.verifyReason}</p>
              {i.impact && i.impact.factors.length > 0 && (
                <p className="text-xs text-[#666257] mt-1">
                  Impact {i.impact.level}: {i.impact.factors.join(', ')}.
                </p>
              )}
            </div>
          ))}
        </section>

        <section className="lg:col-span-5 space-y-3">
          <div className="p-4 bg-[#FFFFFF] border border-[#D8D3C7] rounded-sm">
            <h2 className="text-sm font-bold text-[#1C1F24] flex items-center gap-1.5 mb-2">
              <Zap className="w-4 h-4 text-[#B3261E]" />
              Sudden increases
            </h2>
            <p className="text-[11px] text-[#666257] mb-2">Three or more independent reports in 30 minutes, at least twice the usual rate.</p>
            {(insights?.emerging ?? []).length === 0 ? (
              <p className="text-sm text-[#666257]">None detected right now.</p>
            ) : (
              (insights?.emerging ?? []).map((e) => (
                <div key={e.place} className="text-sm flex items-center justify-between py-1.5 border-b border-[#D8D3C7] last:border-0">
                  <strong className="text-[#1C1F24]">{e.place}</strong>
                  <span className="text-xs text-[#B3261E] font-semibold">{String(e.last30)} reports in 30 min</span>
                </div>
              ))
            )}
          </div>

          <div className="p-4 bg-[#FFFFFF] border border-[#D8D3C7] rounded-sm">
            <h2 className="text-sm font-bold text-[#1C1F24] flex items-center gap-1.5 mb-2">
              <Flame className="w-4 h-4 text-[#BF7A0A]" />
              Problem areas
            </h2>
            {live.hotspots.length === 0 ? (
              <p className="text-sm text-[#666257]">No grouped areas right now.</p>
            ) : (
              live.hotspots.slice(0, 5).map((h) => (
                <div key={h.id} className="text-sm flex items-center justify-between py-1.5 border-b border-[#D8D3C7] last:border-0">
                  <span className="text-[#1C1F24] font-semibold truncate pr-2">{h.name}</span>
                  <span className="text-xs text-[#666257] shrink-0">{h.trend}</span>
                </div>
              ))
            )}
          </div>
        </section>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
        <section className="p-4 bg-[#FFFFFF] border border-[#D8D3C7] rounded-sm">
          <h2 className="text-sm font-bold text-[#1C1F24] flex items-center gap-1.5 mb-1">
            <Repeat className="w-4 h-4 text-[#1C1F24]" />
            Recurring problems
          </h2>
          <p className="text-[11px] text-[#666257] mb-2">The same issue at the same place on two or more different days in the last 30 days.</p>
          {(insights?.recurring ?? []).length === 0 ? (
            <p className="text-sm text-[#666257]">No repeat problems yet. This needs more days of data.</p>
          ) : (
            (insights?.recurring ?? []).map((r) => (
              <div key={r.place + r.category} className="text-sm flex items-center justify-between py-1.5 border-b border-[#D8D3C7] last:border-0">
                <span className="text-[#1C1F24]">
                  <strong>{r.place}</strong> · {uiCategory(r.category)}
                </span>
                <span className="text-xs text-[#666257]">
                  {r.days} days, {r.incidents} incidents
                </span>
              </div>
            ))
          )}
        </section>

        <section className="p-4 bg-[#FFFFFF] border border-[#D8D3C7] rounded-sm">
          <h2 className="text-sm font-bold text-[#1C1F24] flex items-center gap-1.5 mb-1">
            <History className="w-4 h-4 text-[#1C1F24]" />
            Recent status changes
          </h2>
          <p className="text-[11px] text-[#666257] mb-2">Resolution tracking: incidents reported as cleared, or closed by a reviewer.</p>
          {changes.length === 0 ? (
            <p className="text-sm text-[#666257]">No status changes recorded yet.</p>
          ) : (
            changes.map((c, i) => (
              <div
                key={c.at + i}
                onClick={() => onNavigateToIncident(String(c.incident_id))}
                className="text-sm py-1.5 border-b border-[#D8D3C7] last:border-0 cursor-pointer hover:bg-[#F6F3EC]"
              >
                <div className="flex items-center justify-between">
                  <strong className="text-[#1C1F24]">{c.place}</strong>
                  <span className="text-xs text-[#666257]">{ago(c.at)}</span>
                </div>
                <span className="text-xs text-[#666257]">
                  {statusWord(c.old_status)} → <strong className="text-[#1C1F24]">{statusWord(c.new_status)}</strong>
                  {c.note ? ` · ${c.note}` : ''}
                </span>
              </div>
            ))
          )}
        </section>
      </div>
    </div>
  );
};
