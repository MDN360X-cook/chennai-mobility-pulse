import React, { useState } from 'react';
import { Incident, Hotspot } from '../types/mobility';
import { ChennaiLeafletMap } from '../components/maps/ChennaiLeafletMap';
import { DataLabelBadge } from '../components/ui/DataLabelBadge';
import { useLive } from '../api/LiveData';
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
}

export const OverviewPage: React.FC<OverviewPageProps> = ({
  incidents,
  hotspots,
  onSelectIncident,
  onNavigateToMap,
  onNavigateToIncidents,
  onNavigateToCommitments,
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
      {/* 1. Header */}
      <div className="flex flex-wrap items-center justify-between gap-3 pb-3 border-b border-[#D8D3C7]">
        <div>
          <h1 className="text-xl lg:text-2xl font-bold tracking-tight text-[#1C1F24]">Chennai at a glance</h1>
          <p className="text-xs md:text-sm text-[#666257]">
            Incidents active in the last 3 hours, built from public posts and live traffic feeds.
          </p>
        </div>
        <span className="text-xs text-[#666257] hidden sm:flex items-center gap-1.5">
          <Clock className="w-3.5 h-3.5 text-[#2E7D4F]" />
          {live.lastUpdate ? `Updated ${ago(live.lastUpdate.toISOString())}` : 'Loading…'}
        </span>
      </div>

      {/* 2. Key numbers, all counted from the live data */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-3 items-center">
        <div className="lg:col-span-8 grid grid-cols-3 gap-3">
          <div className="py-2.5 px-3.5 bg-[#FFFFFF] border border-[#D8D3C7] rounded-sm flex items-center justify-between">
            <div>
              <span className="text-xs font-medium text-[#666257] block">Active incidents</span>
              <span className="text-xl lg:text-2xl font-bold text-[#1C1F24] leading-none mt-0.5 block">{incidents.length}</span>
            </div>
            <span className="text-[11px] text-[#666257] hidden md:block text-right">
              {live.incidents.filter((i) => !i.feedOnly).length} reported by people<br />
              {live.incidents.filter((i) => i.feedOnly).length} TomTom feed only
            </span>
          </div>

          <div className="py-2.5 px-3.5 bg-[#FFFFFF] border border-[#D8D3C7] rounded-sm flex items-center justify-between">
            <div>
              <span className="text-xs font-medium text-[#B3261E] block">Critical</span>
              <span className="text-xl lg:text-2xl font-bold text-[#B3261E] leading-none mt-0.5 block">
                {incidents.filter((i) => i.severity === 'CRITICAL').length}
              </span>
            </div>
            <span className="text-[11px] text-[#666257] hidden md:block text-right">
              {incidents.filter((i) => i.severity === 'HIGH').length} more at high severity
            </span>
          </div>

          <div className="py-2.5 px-3.5 bg-[#FFFFFF] border border-[#D8D3C7] rounded-sm flex items-center justify-between">
            <div>
              <span className="text-xs font-medium text-[#2E7D4F] block">Corroborated or confirmed</span>
              <span className="text-xl lg:text-2xl font-bold text-[#1C1F24] leading-none mt-0.5 block">
                {incidents.filter((i) => i.verificationStatus === 'CORROBORATED' || i.verificationStatus === 'AGENCY_CONFIRMED').length}
              </span>
            </div>
            <span className="text-[11px] text-[#666257] hidden md:block text-right">
              {incidents.filter((i) => i.verificationStatus === 'UNVERIFIED').length} still unverified
            </span>
          </div>
        </div>

        <div className="lg:col-span-4 py-2.5 px-3.5 bg-[#FFFFFF] border border-[#D8D3C7] rounded-sm flex items-center justify-between text-xs">
          <div className="flex items-center gap-2 truncate pr-2">
            <FileClock className="w-4 h-4 text-[#BF7A0A] shrink-0" />
            <span className="truncate text-[#666257]">
              <strong className="text-[#1C1F24]">Review queue:</strong>{' '}
              {live.incidents.filter((i) => !i.feedOnly && i.reviewStatus === 'pending').length} reported incidents await a reviewer.
            </span>
          </div>
          <a href="/review" target="_blank" rel="noreferrer" className="text-[#1C1F24] hover:underline font-semibold shrink-0 flex items-center gap-1">
            <span>Open</span>
            <ArrowRight className="w-3 h-3" />
          </a>
        </div>
      </div>

      {/* 3. Main Section: Chennai Map (~65%) + Needs Attention (~35%) */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-3 items-stretch">
        {/* Left Column: Chennai Map (~65%) */}
        <div className="lg:col-span-8 bg-[#FFFFFF] border border-[#D8D3C7] rounded-sm p-3.5 lg:p-4 flex flex-col justify-between">
          <div>
            <div className="flex flex-wrap items-center justify-between gap-2 mb-2.5">
              <div className="flex items-center gap-2">
                <h2 className="text-sm font-bold text-[#1C1F24]">Chennai Mobility Map</h2>
                <span className="text-xs text-[#666257]">· incidents on the map, GCC boundary approximate</span>
              </div>

              <div className="flex items-center gap-2">
                {/* Category Filter Pills */}
                <div className="flex items-center gap-1">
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
                          ? 'bg-[#1C1F24] text-white'
                          : 'bg-[#ECE8DE] text-[#666257] hover:text-[#1C1F24]'
                      }`}
                    >
                      {cat.label}
                    </button>
                  ))}
                </div>

                <button
                  onClick={onNavigateToMap}
                  className="text-xs font-semibold text-[#1C1F24] hover:underline flex items-center gap-1 pl-1"
                >
                  Expand <ArrowRight className="w-3 h-3" />
                </button>
              </div>
            </div>
          </div>

          {/* Leaflet Map Box with GCC Boundary Mask - Prominent & Large */}
          <div className="h-[430px] lg:h-[460px] w-full rounded-sm overflow-hidden border border-[#D8D3C7]">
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

          <div className="mt-2 flex items-center justify-between text-xs text-[#666257]">
            <span>Click any marker to highlight incident details</span>
            <span className="font-medium text-[#1C1F24]">OpenStreetMap · boundary is approximate</span>
          </div>
        </div>

        {/* Right Column: Needs Attention (~35%) */}
        <div className="lg:col-span-4 bg-[#FFFFFF] border border-[#D8D3C7] rounded-sm p-3.5 lg:p-4 flex flex-col justify-between">
          <div className="flex flex-col h-full justify-between">
            <div>
              <div className="flex items-center justify-between pb-2 mb-2.5 border-b border-[#D8D3C7]">
                <div>
                  <h2 className="text-sm font-bold text-[#1C1F24]">Needs attention</h2>
                  <p className="text-[11px] text-[#666257]">High-impact issues requiring action</p>
                </div>
                <button
                  onClick={onNavigateToIncidents}
                  className="text-xs font-semibold text-[#1C1F24] hover:underline"
                >
                  All ({incidents.length})
                </button>
              </div>

              <div className="space-y-2">
                {needsAttentionIncidents.map((inc) => {
                  const isSelected = selectedIncident?.id === inc.id;
                  const isCritical = inc.severity === 'CRITICAL';

                  return (
                    <div
                      key={inc.id}
                      onClick={() => handleItemClick(inc)}
                      className={`p-2.5 rounded-sm border cursor-pointer transition-all ${
                        isSelected
                          ? 'border-[#1C1F24] bg-[#ECE8DE]/70 ring-1 ring-[#1C1F24]/20'
                          : 'border-[#D8D3C7] hover:bg-[#F6F3EC] hover:border-[#CDC7B9]'
                      }`}
                    >
                      <div className="flex items-center justify-between gap-1.5 mb-1">
                        <span className="text-xs font-semibold text-[#1C1F24] truncate">
                          {inc.locality}
                        </span>
                        <div className="flex items-center gap-1 shrink-0">
                          <span
                            className={`text-[10px] px-1.5 py-0.5 rounded-sm font-semibold ${
                              isCritical
                                ? 'bg-[#B3261E]/10 text-[#B3261E]'
                                : 'bg-[#BF7A0A]/10 text-[#BF7A0A]'
                            }`}
                          >
                            {inc.severity}
                          </span>
                          <DataLabelBadge label={inc.dataOrigin} size="sm" />
                        </div>
                      </div>

                      <h3 className="text-xs md:text-sm font-bold text-[#1C1F24] leading-snug line-clamp-1">
                        {inc.title}
                      </h3>

                      <p className="text-xs text-[#666257] line-clamp-1 mt-0.5">
                        {inc.aiInterpretation.extractedComplaint}
                      </p>

                      <div className="mt-1.5 pt-1.5 border-t border-[#D8D3C7] flex items-center justify-between text-[11px] text-[#666257]">
                        <span className="font-medium text-[#1C1F24]">{inc.category}</span>
                        <span className={`font-semibold px-1.5 rounded-sm ${VERIFICATION_STYLE[inc.verificationStatus]}`}>
                          {VERIFICATION_LABEL[inc.verificationStatus]}
                        </span>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>

            <div className="pt-2 border-t border-[#D8D3C7] text-center mt-2">
              <button
                onClick={onNavigateToIncidents}
                className="text-xs text-[#1C1F24] hover:underline font-semibold inline-flex items-center gap-1"
              >
                Open Incident Management <ChevronRight className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>
        </div>
      </div>

      {/* 4. What is changing */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
        <div className="p-3.5 bg-[#FFFFFF] border border-[#D8D3C7] rounded-sm flex flex-col justify-between">
          <div>
            <div className="flex items-center justify-between mb-1">
              <span className="text-xs font-bold text-[#1C1F24] flex items-center gap-1.5">
                <TrendingUp className="w-3.5 h-3.5 text-[#1C1F24]" />
                Last 7 days
              </span>
            </div>
            <p className="text-[11px] text-[#666257] mb-2">Incidents that people reported, per day (TomTom-only excluded)</p>
            <div className="h-24 flex items-end gap-1.5 pt-1 border-b border-[#D8D3C7]">
              {week.map((d, i, arr) => {
                const max = Math.max(1, ...arr.map((x) => x.incidents));
                return (
                  <div key={d.date} className="flex-1 flex flex-col items-center" title={`${d.date}: ${d.incidents} incidents, ${d.reports} reports`}>
                    <div
                      style={{ height: `${Math.max(2, (d.incidents / max) * 70)}px` }}
                      className={`w-full rounded-t-xs ${i === arr.length - 1 ? 'bg-[#1C1F24]' : 'bg-[#CDC7B9]'}`}
                    />
                    <span className="text-[10px] font-medium text-[#666257] mt-1">
                      {new Date(d.date + 'T00:00:00').toLocaleDateString('en-IN', { weekday: 'short' })}
                    </span>
                  </div>
                );
              })}
              {week.length === 0 && <span className="text-[11px] text-[#666257] pb-2">No history yet.</span>}
            </div>
          </div>
          <div className="mt-2 text-xs text-[#666257] flex items-center justify-between">
            <span>
              Incidents: <strong className="text-[#1C1F24]">{week.reduce((a, d) => a + d.incidents, 0)}</strong>
            </span>
            <span>
              Reports: <strong className="text-[#1C1F24]">{week.reduce((a, d) => a + d.reports, 0)}</strong>
            </span>
          </div>
        </div>

        <div className="p-3.5 bg-[#FFFFFF] border border-[#D8D3C7] rounded-sm flex flex-col justify-between">
          <div>
            <div className="flex items-center justify-between mb-1">
              <span className="text-xs font-bold text-[#1C1F24] flex items-center gap-1.5">
                <Flame className="w-3.5 h-3.5 text-[#B3261E]" />
                Problem areas
              </span>
              <span className="text-[11px] text-[#666257]">Last 24 h</span>
            </div>
            <p className="text-[11px] text-[#666257] mb-2">Nearby incidents grouped within 1.5 km</p>
            <div className="space-y-1.5">
              {hotspots.slice(0, 3).map((spot) => (
                <div key={spot.id} className="p-2 rounded-sm bg-[#F6F3EC] border border-[#D8D3C7] flex items-center justify-between">
                  <div className="truncate pr-2">
                    <span className="text-xs font-semibold text-[#1C1F24] truncate block">{spot.name}</span>
                    <span className="text-[10px] text-[#666257] truncate block">{spot.primaryCategory}</span>
                  </div>
                  <span className="text-[10px] font-semibold text-[#B3261E] bg-[#B3261E]/10 px-1.5 py-0.5 rounded-sm shrink-0">{spot.trend}</span>
                </div>
              ))}
              {hotspots.length === 0 && <p className="text-[11px] text-[#666257]">No grouped areas right now.</p>}
            </div>
          </div>
          <div className="mt-2 pt-2 border-t border-[#D8D3C7] text-[11px] text-[#666257] flex items-center justify-between">
            <span>Areas with problems</span>
            <span className="font-semibold text-[#1C1F24]">{hotspots.length}</span>
          </div>
        </div>

        <div className="p-3.5 bg-[#FFFFFF] border border-[#D8D3C7] rounded-sm flex flex-col justify-between">
          <div>
            <div className="flex items-center justify-between mb-1">
              <span className="text-xs font-bold text-[#1C1F24] flex items-center gap-1.5">
                <FileText className="w-3.5 h-3.5 text-[#1C1F24]" />
                Situation summary
              </span>
              <span className="text-[11px] text-[#666257]">written from the data</span>
            </div>
            {top ? (
              <>
                <p className="text-xs text-[#1C1F24] leading-relaxed">
                  {incidents.length} active incident{incidents.length === 1 ? '' : 's'}. Highest priority: <strong>{top.title}</strong> (
                  {top.severity.toLowerCase()}, {top.relatedReportCount} report{top.relatedReportCount === 1 ? '' : 's'},{' '}
                  {VERIFICATION_LABEL[top.verificationStatus].toLowerCase()}).
                </p>
                <p className="text-xs text-[#666257] mt-1.5 leading-relaxed">
                  {incidents.filter((i) => i.severity === 'CRITICAL' || i.severity === 'HIGH').length} are high or critical.{' '}
                  {incidents.filter((i) => i.statusLabel === 'resolved').length} reported as cleared.
                </p>
              </>
            ) : (
              <p className="text-xs text-[#666257] leading-relaxed">No active incidents are being shown right now.</p>
            )}
          </div>
          <div className="pt-2 border-t border-[#D8D3C7] text-xs text-[#666257] flex items-center justify-between">
            <span>Posts collected so far</span>
            <span className="text-[#1C1F24] font-semibold">{live.postsTotal.toLocaleString()}</span>
          </div>
        </div>
      </div>
    </div>
  );
};
