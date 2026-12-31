import React from 'react';
import { pairLabel } from '../api/Categories';
import { OfficialNotices } from '../components/incidents/OfficialNotices';
import { useLive } from '../api/LiveData';
import { dmy, useDay } from '../api/Day';
import { ago } from '../api/adapter';

interface AIIntelligencePageProps {
  onNavigateToIncident: (id: string) => void;
  onOpenOther: (id: string, date: string) => void;
}

const statusWord = (s: string) => s.replace(/_/g, ' ');

export const AIIntelligencePage: React.FC<AIIntelligencePageProps> = ({ onNavigateToIncident, onOpenOther }) => {
  const live = useLive();
  const { date, isToday } = useDay();
  const insights = live.insights;
  // "Detected by a feed" status lines are noise here; keep changes that came from reports or reviewers
  const changes = (insights?.status_changes ?? []).filter((c) => !/detected by a data feed/i.test(c.note)).slice(0, 8);

  return (
    <div className="p-4 lg:p-6 space-y-4 max-w-[1536px] mx-auto w-full">
      <div className="pb-3 border-b border-[#EBEBF0]">
        <h1 className="text-xl lg:text-2xl font-bold tracking-tight text-[#14181F]">Briefing</h1>
        <p className="text-xs md:text-sm text-[#5A6472]">
          {isToday ? 'A summary of the current evidence.' : `A summary of the record of ${dmy(date)}.`} No forecasting.
        </p>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
          <div className="p-4 card">
            <h2 className="text-sm font-bold text-[#14181F] flex items-center gap-1.5 mb-2">
              Sudden increases
            </h2>
            <p className="text-xs text-[#5A6472] mb-2">Three or more reports in 30 minutes, at least twice the usual rate.</p>
            {(insights?.emerging ?? []).length === 0 ? (
              <p className="text-sm text-[#5A6472]">{isToday ? 'None detected right now.' : 'Not recorded. Sudden increases are only watched live.'}</p>
            ) : (
              (insights?.emerging ?? []).map((e) => (
                <div key={e.place} className="text-sm flex items-center justify-between py-1.5 border-b border-[#EBEBF0] last:border-0">
                  <strong className="text-[#14181F]">{e.place}</strong>
                  <span className="text-xs text-[#D12B1F] font-semibold">{String(e.last30)} reports in 30 min</span>
                </div>
              ))
            )}
          </div>

          <div className="p-4 card">
            <h2 className="text-sm font-bold text-[#14181F] flex items-center gap-1.5 mb-2">
              Problem areas
            </h2>
            {live.hotspots.length === 0 ? (
              <p className="text-sm text-[#5A6472]">{isToday ? 'No grouped areas right now.' : 'No grouped areas on this date.'}</p>
            ) : (
              live.hotspots.slice(0, 5).map((h) => (
                <div key={h.id} className="text-sm flex items-center justify-between py-1.5 border-b border-[#EBEBF0] last:border-0">
                  <span className="text-[#14181F] font-semibold truncate pr-2">{h.name}</span>
                  <span className="text-xs text-[#5A6472] shrink-0">{h.trend}</span>
                </div>
              ))
            )}
          </div>
      </div>

      <OfficialNotices onOpen={onOpenOther} />

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
        <section className="p-4 card">
          <h2 className="text-sm font-bold text-[#14181F] flex items-center gap-1.5 mb-1">
            Recurring problems
          </h2>
          <p className="text-xs text-[#5A6472] mb-2">The same issue at the same place on two or more different days in the last 30 days. One event that goes on counts once.</p>
          {(insights?.recurring ?? []).length === 0 ? (
            <p className="text-sm text-[#5A6472]">No problem has come back on another day at the same place yet.</p>
          ) : (
            (insights?.recurring ?? []).map((r) => (
              <div key={r.place + r.sub_category} className="text-sm flex items-center justify-between py-1.5 border-b border-[#EBEBF0] last:border-0">
                <span className="text-[#14181F]">
                  <strong>{r.place}</strong> · {pairLabel(r.sub_category)}
                </span>
                <span className="text-xs text-[#5A6472]">
                  {r.days} days, {r.incidents} incidents
                </span>
              </div>
            ))
          )}
        </section>

        <section className="p-4 card">
          <h2 className="text-sm font-bold text-[#14181F] flex items-center gap-1.5 mb-1">
            Recent status changes
          </h2>
          <p className="text-xs text-[#5A6472] mb-2">Resolution tracking: incidents reported as cleared, or closed by a reviewer.</p>
          {changes.length === 0 ? (
            <p className="text-sm text-[#5A6472]">No status changes recorded yet.</p>
          ) : (
            changes.map((c, i) => (
              <div
                key={c.at + i}
                onClick={() => onNavigateToIncident(String(c.incident_id))}
                className="text-sm py-1.5 border-b border-[#EBEBF0] last:border-0 cursor-pointer hover:bg-[#F5F5F7]"
              >
                <div className="flex items-center justify-between">
                  <strong className="text-[#14181F]">{c.place}</strong>
                  <span className="text-xs text-[#5A6472]">{ago(c.at)}</span>
                </div>
                <span className="text-xs text-[#5A6472]">
                  {statusWord(c.old_status)} → <strong className="text-[#14181F]">{statusWord(c.new_status)}</strong>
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
