import React, { useState } from 'react';
import { Incident, Hotspot } from '../types/mobility';
import { ChennaiLeafletMap } from '../components/maps/ChennaiLeafletMap';
import { DataLabelBadge } from '../components/ui/DataLabelBadge';
import { useLive } from '../api/LiveData';
import { Skeleton } from '../components/ui/Skeleton';
import { ago, VERIFICATION_LABEL, VERIFICATION_STYLE } from '../api/adapter';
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
  incidents: Incident[];
  hotspots: Hotspot[];
  onSelectIncident: (incident: Incident) => void;
  onNavigateToMap: () => void;
  onNavigateToIncidents: () => void;
  onNavigateToCommitments?: () => void;
  /** how many incidents come only from the TomTom feed, and a way to show them */
  feedCount?: number;
  onShowFeed?: () => void;
}

export const OverviewPage: React.FC<OverviewPageProps> = ({
  incidents,
  hotspots,
  onSelectIncident,
  onNavigateToMap,
  onNavigateToIncidents,
  onNavigateToCommitments,
  feedCount = 0,
  onShowFeed,
}) => {
  const live = useLive();
  const [selectedIncident, setSelectedIncident] = useState<Incident | null>(null);
  const [selectedCategory, setSelectedCategory] = useState<string>('ALL');

  const [activeLayers] = useState({
    incidents: true,
    hotspots: true,
    trafficCongestion: true,
    roadClosures: true,
    waterlogging: true,
  });

  // Top 4 critical / high priority incidents for "Needs attention"
  const needsAttentionIncidents = [...incidents]
    .sort((a, b) => b.priorityScore - a.priorityScore)
    .slice(0, 4);

  const top = needsAttentionIncidents[0];
  const week = live.trends?.days.slice(-7) ?? [];

  // Filter map incidents based on category filter
  const mapIncidents = incidents.filter((inc) => {
    if (selectedCategory === 'ALL') return true;
    return inc.category === selectedCategory;
  });

  const handleItemClick = (inc: Incident) => {
    setSelectedIncident(inc);
    onSelectIncident(inc);
  };

  return (
    <div className="p-4 lg:p-6 space-y-4 max-w-[1536px] mx-auto w-full">
      {/* 1. Heading */}
      <div className="pb-3 border-b border-[#DDE2E8] flex items-end justify-between gap-3">
        <div>
          <h1 className="text-xl lg:text-2xl font-bold tracking-tight text-[#14181F]">Chennai at a glance</h1>
          <p className="text-xs md:text-sm text-[#5A6472]">Incidents active in the last 24 hours, and closures still in force.</p>
        </div>
        <button onClick={() => window.print()} className="no-print px-3 py-1.5 border border-[#DDE2E8] bg-[#FFFFFF] hover:bg-[#F3F5F8] text-xs font-semibold" title="Print or save this page as a PDF">
          Print summary
        </button>
      </div>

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
          <span className="text-xs text-[#5A6472] block">Active incidents</span>
          <span className="text-3xl font-bold text-[#14181F] leading-tight block">{incidents.length}</span>
          <span className="text-[11px] text-[#5A6472]">
            {live.incidents.filter((i) => !i.feedOnly).length} reported, {live.incidents.filter((i) => i.feedOnly).length} TomTom only
          </span>
        </div>
        <div className="px-4 py-3">
          <span className="text-xs text-[#5A6472] block">Critical</span>
          <span className="text-3xl font-bold text-[#D12B1F] leading-tight block">{incidents.filter((i) => i.severity === 'CRITICAL').length}</span>
          <span className="text-[11px] text-[#5A6472]">{incidents.filter((i) => i.severity === 'HIGH').length} more at high</span>
        </div>
        <div className="px-4 py-3">
          <span className="text-xs text-[#5A6472] block">Corroborated or confirmed</span>
          <span className="text-3xl font-bold text-[#14181F] leading-tight block">
            {incidents.filter((i) => i.verificationStatus === 'CORROBORATED' || i.verificationStatus === 'AGENCY_CONFIRMED').length}
          </span>
          <span className="text-[11px] text-[#5A6472]">{incidents.filter((i) => i.verificationStatus === 'UNVERIFIED').length} unverified</span>
        </div>
        <div className="px-4 py-3">
          <span className="text-xs text-[#5A6472] block">Waiting for a reviewer</span>
          <span className="text-3xl font-bold text-[#14181F] leading-tight block">
            {live.incidents.filter((i) => !i.feedOnly && i.reviewStatus === 'pending').length}
          </span>
          <a href="/review" target="_blank" rel="noreferrer" className="text-[11px] text-[#14181F] underline">Open review queue</a>
        </div>
      </div>
      )}

      {/* 3. Main Section: Chennai Map (~65%) + Needs Attention (~35%) */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-3 items-stretch">
        {/* Left Column: Chennai Map (~65%) */}
        <div className="lg:col-span-8 min-w-0 bg-[#FFFFFF] border border-[#DDE2E8] rounded-sm p-3.5 lg:p-4 flex flex-col">
          <div>
            <div className="flex flex-wrap items-center justify-between gap-2 mb-2.5">
              <div className="flex items-center gap-2">
                <h2 className="text-sm font-bold text-[#14181F]">Map</h2>
                <span className="text-xs text-[#5A6472]">city boundary from OpenStreetMap</span>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                {/* Category Filter Pills */}
                <div className="flex flex-wrap items-center gap-1">
                  {[
                    { id: 'ALL', label: 'All' },
                    { id: 'Traffic Congestion', label: 'Traffic' },
                    { id: 'Waterlogging & Drainage', label: 'Waterlogging' },
                    { id: 'Potholes & Road Damage', label: 'Road damage' },
                    { id: 'Road Closures & Diversions', label: 'Closures' },
                  ].map((cat) => (
                    <button
                      key={cat.id}
                      onClick={() => setSelectedCategory(cat.id)}
                      className={`px-2 py-0.5 text-xs rounded-sm font-medium transition-colors ${
                        selectedCategory === cat.id
                          ? 'bg-[#FFC20E] text-[#14181F]'
                          : 'bg-[#E8ECF1] text-[#5A6472] hover:text-[#14181F]'
                      }`}
                    >
                      {cat.label}
                    </button>
                  ))}
                </div>

                <button
                  onClick={onNavigateToMap}
                  className="text-xs font-semibold text-[#14181F] hover:underline flex items-center gap-1 pl-1"
                >
                  Expand <ArrowRight className="w-3 h-3" />
                </button>
              </div>
            </div>
          </div>

          {/* Leaflet Map Box with GCC Boundary Mask - Prominent & Large */}
          <div className="relative flex-1 min-h-[430px] lg:min-h-[460px] w-full rounded-sm overflow-hidden border border-[#DDE2E8]">
            <div className="absolute inset-0">
            <ChennaiLeafletMap
              incidents={mapIncidents}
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
            <span>Click a marker for details</span>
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
                  All ({incidents.length})
                </button>
              </div>

              <div className="space-y-2">
                {live.loaded && needsAttentionIncidents.length === 0 && (
                  <div className="p-4 border border-dashed border-[#DDE2E8] text-sm text-[#5A6472]">
                    <p className="font-semibold text-[#14181F]">Nothing reported by people right now.</p>
                    <p className="mt-1">Incidents appear here within a minute of a report that passes the checks.</p>
                    {feedCount > 0 && onShowFeed && (
                      <button onClick={onShowFeed} className="mt-3 px-3 py-1.5 border border-[#DDE2E8] bg-[#FFFFFF] hover:bg-[#F3F5F8] text-xs font-semibold text-[#14181F]">
                        Show {feedCount} detected by the TomTom feed
                      </button>
                    )}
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
                      <p className="text-[11px] text-[#5A6472] mt-0.5">First reported {inc.firstDetected} · latest {inc.latestReport}</p>

                      <div className="mt-1.5 pt-1.5 border-t border-[#DDE2E8] flex items-center justify-between text-[11px] text-[#5A6472]">
                        <span className="font-medium text-[#14181F]">{inc.category}</span>
                        <span className={`font-semibold px-1.5 rounded-sm ${VERIFICATION_STYLE[inc.verificationStatus]}`}>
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

      {/* 4. What is changing */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
        <div className="p-3.5 bg-[#FFFFFF] border border-[#DDE2E8] rounded-sm flex flex-col justify-between">
          <div>
            <div className="flex items-center justify-between mb-1">
              <span className="text-xs font-bold text-[#14181F] flex items-center gap-1.5">
                Last 7 days
              </span>
            </div>
            <p className="text-[11px] text-[#5A6472] mb-2">Incidents that people reported, per day (TomTom-only excluded)</p>
            <div className="h-24 flex items-end gap-1.5 pt-1 border-b border-[#DDE2E8]">
              {week.map((d, i, arr) => {
                const max = Math.max(1, ...arr.map((x) => x.incidents));
                return (
                  <div key={d.date} className="flex-1 flex flex-col items-center" title={`${d.date}: ${d.incidents} incidents, ${d.reports} reports`}>
                    <div
                      style={{ height: `${Math.max(2, (d.incidents / max) * 70)}px` }}
                      className={`w-full rounded-t-xs ${i === arr.length - 1 ? 'bg-[#FFC20E]' : 'bg-[#C9D0D9]'}`}
                    />
                    <span className="text-[10px] font-medium text-[#5A6472] mt-1">
                      {new Date(d.date + 'T00:00:00').toLocaleDateString('en-IN', { weekday: 'short' })}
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
              <span className="text-[11px] text-[#5A6472]">Last 24 h</span>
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
              {hotspots.length === 0 && <p className="text-[11px] text-[#5A6472]">No grouped areas right now.</p>}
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
                  {incidents.length} active incident{incidents.length === 1 ? '' : 's'}. Highest priority: <strong>{top.title}</strong> (
                  {top.severity.toLowerCase()}, {top.relatedReportCount} report{top.relatedReportCount === 1 ? '' : 's'},{' '}
                  {VERIFICATION_LABEL[top.verificationStatus].toLowerCase()}).
                </p>
                <p className="text-xs text-[#5A6472] mt-1.5 leading-relaxed">
                  {incidents.filter((i) => i.severity === 'CRITICAL' || i.severity === 'HIGH').length} are high or critical.{' '}
                  {incidents.filter((i) => i.statusLabel === 'resolved').length} reported as cleared.
                </p>
              </>
            ) : (
              <p className="text-xs text-[#5A6472] leading-relaxed">No active incidents are being shown right now.</p>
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
