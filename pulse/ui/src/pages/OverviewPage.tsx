import React, { useState } from 'react';
import { Incident, Hotspot } from '../types/mobility';
import { ChennaiLeafletMap } from '../components/maps/ChennaiLeafletMap';
import { DataLabelBadge } from '../components/ui/DataLabelBadge';
import { CopyButton, listMessage, RepeatedProblems } from '../components/incidents/Facts';
import { useBoundary } from '../api/boundary';
import { useLive } from '../api/LiveData';
import { dmy, useDay } from '../api/Day';
import { ReportProblem } from '../components/incidents/ReportProblem';
import { OfficialNotices } from '../components/incidents/OfficialNotices';
import { SourcesRead } from '../components/incidents/SourcesRead';
import { Skeleton } from '../components/ui/Skeleton';
import { ago, isSolid, VERIFICATION_LABEL, VERIFICATION_STYLE } from '../api/adapter';
import {
  Clock,
  ArrowRight,
  ChevronRight,
  TrendingUp,
  FileText,
  Flame,
  FileClock,
} from 'lucide-react';

interface OverviewPageProps {
  /** before the category filter */
  all: Incident[];
  incidents: Incident[];
  hotspots: Hotspot[];
  onSelectIncident: (incident: Incident) => void;
  /** an incident that may belong to another date */
  onOpenOther: (id: string, date: string) => void;
  onNavigateToMap: () => void;
  onNavigateToIncidents: () => void;
  onNavigateToCommitments?: () => void;
}

export const OverviewPage: React.FC<OverviewPageProps> = ({
  all,
  incidents,
  hotspots,
  onSelectIncident,
  onOpenOther,
  onNavigateToMap,
  onNavigateToIncidents,
  onNavigateToCommitments,
}) => {
  const live = useLive();
  const boundary = useBoundary();
  const { date, isToday, unknown } = useDay();
  const [selectedIncident, setSelectedIncident] = useState<Incident | null>(null);
  const [showReport, setShowReport] = useState(false);
  // railway records of long-distance trains can be shown on request, but are never counted
  const counted = incidents.filter((i) => !(i.feedOnly && i.longDistance));
  const complaints = counted.filter((i) => i.kind === 'service_issue').length;
  const records = counted.filter((i) => i.feedOnly).length;

  // nothing was read for this date, so nothing can be counted
  const shown = (n: number) => (!counted.length && unknown() ? '–' : n);

  const [activeLayers] = useState({
    incidents: true,
    hotspots: true,
  });

  // Top 4 critical / high priority incidents for "Needs attention"
  const needsAttentionIncidents = [...incidents]
    .sort((a, b) => b.priorityScore - a.priorityScore)
    .slice(0, 4);

  const notices = counted.filter((i) => i.notice?.nature === 'notice').length;
  const top = needsAttentionIncidents[0];
  const week = live.trends?.days.slice(-7) ?? [];

  const handleItemClick = (inc: Incident) => {
    setSelectedIncident(inc);
    onSelectIncident(inc);
  };

  return (
    <div className="p-4 lg:p-6 space-y-4 max-w-[1536px] mx-auto w-full">
      {/* 1. Heading */}
      <div className="pb-3 border-b border-[#DDE2E8] flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-xl lg:text-2xl font-bold tracking-tight text-[#14181F]">Chennai at a glance</h1>
          <p className="text-xs md:text-sm text-[#5A6472]">{isToday ? 'Problems reported today, closures still in force, and service complaints of the last 7 days.' : `The record of ${dmy(date)}: problems reported that day and those that continued from earlier days.`}</p>
        </div>
        <div className="no-print flex flex-wrap gap-2">
        <button onClick={() => setShowReport((v) => !v)} className="px-3 py-1.5 rounded-sm bg-[#FFC20E] hover:bg-[#E5AC00] text-xs font-semibold text-[#14181F]">
          Report a problem
        </button>
        <CopyButton label={isToday ? "Copy today's list" : 'Copy this list'} disabled={!counted.length}
          text={() => listMessage([...counted].sort((a, b) => b.priorityScore - a.priorityScore), `Chennai mobility problems, ${dmy(date)}`)} />
        <button onClick={() => window.print()} className="px-3 py-1.5 border border-[#DDE2E8] bg-[#FFFFFF] hover:bg-[#F3F5F8] text-xs font-semibold" title="Print or save this page as a PDF">
          Print summary
        </button>
        </div>
      </div>

      {showReport && <ReportProblem onClose={() => setShowReport(false)} />}

      {/* 2. Key numbers as one ledger row (counted from the live data) */}
      {!live.loaded ? (
        <div className="grid grid-cols-2 lg:grid-cols-4 bg-[#FFFFFF] border border-[#DDE2E8] divide-x divide-[#DDE2E8]" aria-busy="true">
          {[0, 1, 2, 3].map((i) => (
            <div key={i} className="px-4 py-3 space-y-2">
              <Skeleton className="h-3 w-24" />
              <Skeleton className="h-8 w-12" />
              <Skeleton className="h-3 w-32" />
            </div>
          ))}
        </div>
      ) : (
      <div className="grid grid-cols-2 lg:grid-cols-4 bg-[#FFFFFF] border border-[#DDE2E8] divide-x divide-[#DDE2E8]">
        <div className="px-4 py-3">
          <span className="text-xs text-[#5A6472] block">{isToday ? 'Active incidents' : 'Incidents on this date'}</span>
          <span className={`${!counted.length && unknown() ? 'text-lg' : 'text-3xl'} font-bold text-[#14181F] leading-tight block`}>{counted.length || unknown() || 0}</span>
          <span className="text-[11px] text-[#5A6472]">
            {counted.length > 0 && `${counted.length - notices} reported problem${counted.length - notices === 1 ? '' : 's'}, ${notices} official notice${notices === 1 ? '' : 's'} · `}{counted.length - complaints} {isToday ? 'happening now' : 'incidents'}, {complaints} service complaint{complaints === 1 ? '' : 's'}{records > 0 && ` · ${records} from railway records only`}{counted.length !== all.length && ` · of ${all.length} in all categories`}
          </span>
        </div>
        <div className="px-4 py-3">
          <span className="text-xs text-[#5A6472] block">Critical</span>
          <span className="text-3xl font-bold text-[#D12B1F] leading-tight block">{shown(counted.filter((i) => i.severity === 'CRITICAL').length)}</span>
          <span className="text-[11px] text-[#5A6472]">{counted.filter((i) => i.severity === 'HIGH').length} more at high</span>
        </div>
        <div className="px-4 py-3">
          <span className="text-xs text-[#5A6472] block">Likely, strong or confirmed</span>
          <span className="text-3xl font-bold text-[#14181F] leading-tight block">
            {shown(counted.filter((i) => isSolid(i.verificationStatus)).length)}
          </span>
          <span className="text-[11px] text-[#5A6472]">{counted.filter((i) => i.verificationStatus === 'UNVERIFIED').length} with one report</span>
        </div>
        <div className="px-4 py-3">
          <span className="text-xs text-[#5A6472] block">Waiting for a reviewer</span>
          <span className="text-3xl font-bold text-[#14181F] leading-tight block">
            {shown(incidents.filter((i) => !i.feedOnly && i.reviewStatus === 'pending').length)}
          </span>
          <a href="/review" target="_blank" rel="noreferrer" className="text-[11px] text-[#14181F] underline">Open review queue</a>
        </div>
      </div>
      )}

      <RepeatedProblems onOpen={onOpenOther} />

      {/* 3. Main Section: Chennai Map (~65%) + Needs Attention (~35%) */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-3 items-stretch">
        {/* Left Column: Chennai Map (~65%) */}
        <div className="lg:col-span-8 min-w-0 bg-[#FFFFFF] border border-[#DDE2E8] rounded-sm p-3.5 lg:p-4 flex flex-col">
          <div>
            <div className="flex flex-wrap items-center justify-between gap-2 mb-2.5">
              <div className="flex items-center gap-2">
                <h2 className="text-sm font-bold text-[#14181F]">Map</h2>
                <span className="text-xs text-[#5A6472]">{boundary?.label || 'Chennai Metropolitan Area'}</span>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <button
                  onClick={onNavigateToMap}
                  className="text-xs font-semibold text-[#14181F] hover:underline flex items-center gap-1 pl-1"
                >
                  Expand <ArrowRight className="w-3 h-3" />
                </button>
              </div>
            </div>
          </div>

          {/* Leaflet map with the metropolitan boundary - Prominent & Large */}
          <div className="relative flex-1 min-h-[430px] lg:min-h-[460px] w-full rounded-sm overflow-hidden border border-[#DDE2E8]">
            <div className="absolute inset-0">
            <ChennaiLeafletMap
              incidents={incidents}
              hotspots={hotspots}
              selectedIncident={selectedIncident}
              onSelectIncident={handleItemClick}
              activeLayers={activeLayers}
              height="100%"
              compactLegend
            />
            </div>
          </div>

          <div className="mt-2 flex items-center justify-between text-xs text-[#5A6472]">
            <span>Rest the mouse on a marker, or click it, for details</span>
            <span className="font-medium text-[#14181F]">OpenStreetMap</span>
          </div>
        </div>

        {/* Right Column: Needs Attention (~35%) */}
        <div className="lg:col-span-4 bg-[#FFFFFF] border border-[#DDE2E8] rounded-sm p-3.5 lg:p-4 flex flex-col justify-between">
          <div className="flex flex-col h-full justify-between">
            <div>
              <div className="flex items-center justify-between pb-2 mb-2.5 border-b border-[#DDE2E8]">
                <div>
                  <h2 className="text-sm font-bold text-[#14181F]">Needs attention</h2>
                </div>
                <button
                  onClick={onNavigateToIncidents}
                  className="text-xs font-semibold text-[#14181F] hover:underline"
                >
                  All ({counted.length})
                </button>
              </div>

              <div className="space-y-2">
                {live.loaded && needsAttentionIncidents.length === 0 && (
                  <div className="p-4 border border-dashed border-[#DDE2E8] text-sm text-[#5A6472]">
                    <p className="font-semibold text-[#14181F]">{unknown() ? `${unknown()}.` : isToday ? 'No reports found today.' : 'No reports found on this date.'}</p>
                    <div className="mt-1"><SourcesRead /></div>
                  </div>
                )}
                {!live.loaded && [0, 1, 2].map((i) => <Skeleton key={i} className="h-20 w-full" />)}
                {needsAttentionIncidents.map((inc) => {
                  const isSelected = selectedIncident?.id === inc.id;
                  const isCritical = inc.severity === 'CRITICAL';

                  return (
                    <div
                      key={inc.id}
                      onClick={() => handleItemClick(inc)}
                      className={`p-2.5 rounded-sm border cursor-pointer transition-all ${
                        isSelected
                          ? 'border-[#FFC20E] bg-[#E8ECF1]/70 ring-1 ring-[#14181F]/20'
                          : 'border-[#DDE2E8] hover:bg-[#F3F5F8] hover:border-[#C9D0D9]'
                      }`}
                    >
                      <div className="flex items-center justify-between gap-1.5 mb-1">
                        <span className="text-xs font-semibold text-[#14181F] truncate">
                          {inc.locality}
                        </span>
                        <div className="flex items-center gap-1 shrink-0">
                          <span
                            className={`text-[10px] px-1.5 py-0.5 rounded-sm font-semibold ${
                              isCritical
                                ? 'bg-[#D12B1F]/10 text-[#D12B1F]'
                                : 'bg-[#C77700]/10 text-[#C77700]'
                            }`}
                          >
                            {inc.severity}
                          </span>
                          <DataLabelBadge label={inc.dataOrigin} size="sm" />
                        </div>
                      </div>

                      <h3 className="text-xs md:text-sm font-bold text-[#14181F] leading-snug line-clamp-1">
                        {inc.title}
                      </h3>

                      <p className="text-xs text-[#5A6472] line-clamp-1 mt-0.5">
                        {inc.aiInterpretation.extractedComplaint}
                      </p>
                      <p className="text-[11px] text-[#5A6472] mt-0.5">{inc.dayNote && `${inc.dayNote} · `}First reported {inc.firstDetected} · latest {inc.latestReport}</p>

                      <div className="mt-1.5 pt-1.5 border-t border-[#DDE2E8] flex items-center justify-between text-[11px] text-[#5A6472]">
                        <span className="font-medium text-[#14181F] min-w-0 mr-2">{inc.category}{inc.kind === 'service_issue' && ' · Service complaint'}{inc.feedOnly && ' · Railway record via RailRadar'}</span>
                        <span className={`shrink-0 font-semibold px-1.5 rounded-sm ${VERIFICATION_STYLE[inc.verificationStatus]}`}>
                          {VERIFICATION_LABEL[inc.verificationStatus]}
                        </span>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>

            <div className="pt-2 border-t border-[#DDE2E8] text-center mt-2">
              <button
                onClick={onNavigateToIncidents}
                className="text-xs text-[#14181F] hover:underline font-semibold inline-flex items-center gap-1"
              >
                Open Incident Management <ChevronRight className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>
        </div>
      </div>

      <OfficialNotices onOpen={onOpenOther} />

      {/* 4. What is changing */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
        <div className="p-3.5 bg-[#FFFFFF] border border-[#DDE2E8] rounded-sm flex flex-col justify-between">
          <div>
            <div className="flex items-center justify-between mb-1">
              <span className="text-xs font-bold text-[#14181F] flex items-center gap-1.5">
                {isToday ? 'Last 7 days' : `7 days up to ${dmy(date)}`}
              </span>
            </div>
            <p className="text-[11px] text-[#5A6472] mb-2">Incidents that people reported, per day (railway records excluded)</p>
            <div className="h-24 flex items-end gap-1.5 pt-1 border-b border-[#DDE2E8]">
              {week.map((d, i, arr) => {
                const max = Math.max(1, ...arr.map((x) => x.incidents));
                return (
                  <div key={d.date} className="flex-1 flex flex-col items-center" title={d.recorded === false ? `${dmy(d.date)}: not recorded` : `${dmy(d.date)}: ${d.incidents} incidents, ${d.reports} reports`}>
                    <div
                      style={{ height: `${Math.max(2, (d.incidents / max) * 70)}px` }}
                      className={`w-full rounded-t-xs ${i === arr.length - 1 ? 'bg-[#FFC20E]' : 'bg-[#C9D0D9]'}`}
                    />
                    <span className="text-[10px] font-medium text-[#5A6472] mt-1">
                      {d.recorded === false ? '–' : new Date(d.date + 'T00:00:00').toLocaleDateString('en-IN', { weekday: 'short' })}
                    </span>
                  </div>
                );
              })}
              {week.length === 0 && <span className="text-[11px] text-[#5A6472] pb-2">No history yet.</span>}
            </div>
          </div>
          <div className="mt-2 text-xs text-[#5A6472] flex items-center justify-between">
            <span>
              Incidents: <strong className="text-[#14181F]">{week.reduce((a, d) => a + d.incidents, 0)}</strong>
            </span>
            <span>
              Reports: <strong className="text-[#14181F]">{week.reduce((a, d) => a + d.reports, 0)}</strong>
            </span>
          </div>
        </div>

        <div className="p-3.5 bg-[#FFFFFF] border border-[#DDE2E8] rounded-sm flex flex-col justify-between">
          <div>
            <div className="flex items-center justify-between mb-1">
              <span className="text-xs font-bold text-[#14181F] flex items-center gap-1.5">
                Problem areas
              </span>
              <span className="text-[11px] text-[#5A6472]">{isToday ? 'Today' : 'On this date'}</span>
            </div>
            <p className="text-[11px] text-[#5A6472] mb-2">Nearby incidents grouped within 1.5 km</p>
            <div className="space-y-1.5">
              {hotspots.slice(0, 3).map((spot) => (
                <div key={spot.id} className="p-2 rounded-sm bg-[#F3F5F8] border border-[#DDE2E8] flex items-center justify-between">
                  <div className="truncate pr-2">
                    <span className="text-xs font-semibold text-[#14181F] truncate block">{spot.name}</span>
                    <span className="text-[10px] text-[#5A6472] truncate block">{spot.primaryCategory}</span>
                  </div>
                  <span className="text-[10px] font-semibold text-[#D12B1F] bg-[#D12B1F]/10 px-1.5 py-0.5 rounded-sm shrink-0">{spot.trend}</span>
                </div>
              ))}
              {hotspots.length === 0 && <p className="text-[11px] text-[#5A6472]">{isToday ? 'No grouped areas right now.' : 'No grouped areas on this date.'}</p>}
            </div>
          </div>
          <div className="mt-2 pt-2 border-t border-[#DDE2E8] text-[11px] text-[#5A6472] flex items-center justify-between">
            <span>Areas with problems</span>
            <span className="font-semibold text-[#14181F]">{hotspots.length}</span>
          </div>
        </div>

        <div className="p-3.5 bg-[#FFFFFF] border border-[#DDE2E8] rounded-sm flex flex-col justify-between">
          <div>
            <div className="flex items-center justify-between mb-1">
              <span className="text-xs font-bold text-[#14181F] flex items-center gap-1.5">
                Summary
              </span>
            </div>
            {top ? (
              <>
                <p className="text-xs text-[#14181F] leading-relaxed">
                  {counted.length} {isToday ? 'active ' : ''}incident{counted.length === 1 ? '' : 's'}{isToday ? '' : ` on ${dmy(date)}`}. Highest priority: <strong>{top.title}</strong> (
                  {top.severity.toLowerCase()}, {top.relatedReportCount} report{top.relatedReportCount === 1 ? '' : 's'},{' '}
                  {VERIFICATION_LABEL[top.verificationStatus].toLowerCase()}).
                </p>
                <p className="text-xs text-[#5A6472] mt-1.5 leading-relaxed">
                  {counted.filter((i) => i.severity === 'CRITICAL' || i.severity === 'HIGH').length} are high or critical.{' '}
                  {incidents.filter((i) => i.statusLabel === 'resolved').length} reported as cleared.
                </p>
              </>
            ) : (
              <p className="text-xs text-[#5A6472] leading-relaxed">{unknown() ? `${unknown()}.` : isToday ? 'No active incidents are being shown right now.' : 'No incidents in the record of this date.'}</p>
            )}
          </div>
          <div className="pt-2 border-t border-[#DDE2E8] text-xs text-[#5A6472] flex items-center justify-between">
            <span>Posts collected so far</span>
            <span className="text-[#14181F] font-semibold">{live.postsTotal.toLocaleString()}</span>
          </div>
        </div>
      </div>
    </div>
  );
};
