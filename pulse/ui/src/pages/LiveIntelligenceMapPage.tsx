import React, { useState, useMemo } from 'react';
import { Incident, Hotspot } from '../types/mobility';
import { ChennaiLeafletMap } from '../components/maps/ChennaiLeafletMap';
import { DataLabelBadge } from '../components/ui/DataLabelBadge';
import { MapReportModal } from '../components/maps/MapReportModal';
import {
  Search,
  X,
  SlidersHorizontal,
  Maximize2,
  Minimize2,
  ChevronRight,
  ShieldCheck,
  MapPin,
  Clock,
  FileDown,
  TrendingDown,
  ExternalLink,
} from 'lucide-react';
import { VERIFICATION_LABEL } from '../api/adapter';

interface LiveIntelligenceMapPageProps {
  incidents: Incident[];
  hotspots: Hotspot[];
  selectedIncident: Incident | null;
  onSelectIncident: (incident: Incident | null) => void;
  onOpenFullDetail?: (incident: Incident) => void;
}

export type IncidentPanelMode = 'closed' | 'compact' | 'expanded';

export const LiveIntelligenceMapPage: React.FC<LiveIntelligenceMapPageProps> = ({
  incidents,
  hotspots,
  selectedIncident,
  onSelectIncident,
  onOpenFullDetail,
}) => {
  const [searchTerm, setSearchTerm] = useState('');
  const [selectedCategory, setSelectedCategory] = useState<string>('ALL');
  const [selectedSeverity, setSelectedSeverity] = useState<string>('ALL');
  const [selectedVerification, setSelectedVerification] = useState<string>('ALL');
  const [selectedDateRange, setSelectedDateRange] = useState<string>('today');
  const [showFilterDrawer, setShowFilterDrawer] = useState(false);
  const [isExportModalOpen, setIsExportModalOpen] = useState(false);

  // Three clear panel states: 'closed' | 'compact' | 'expanded'
  const [panelState, setPanelState] = useState<IncidentPanelMode>(
    selectedIncident ? 'compact' : 'closed'
  );
  const [expandedTab, setExpandedTab] = useState<'overview' | 'ai' | 'evidence' | 'timeline'>('overview');

  const [activeLayers] = useState({
    incidents: true,
    hotspots: true,
    trafficCongestion: true,
    roadClosures: true,
    waterlogging: true,
  });

  // Whenever a marker is selected from the map, ensure panel is at least compact
  const handleMarkerSelect = (inc: Incident) => {
    onSelectIncident(inc);
    if (panelState === 'closed') {
      setPanelState('compact');
    }
  };

  // Filtered incidents
  const filteredIncidents = useMemo(() => {
    return incidents.filter((inc) => {
      const matchSearch =
        inc.title.toLowerCase().includes(searchTerm.toLowerCase()) ||
        inc.location.toLowerCase().includes(searchTerm.toLowerCase()) ||
        inc.locality.toLowerCase().includes(searchTerm.toLowerCase()) ||
        inc.id.toLowerCase().includes(searchTerm.toLowerCase());

      const matchCategory = selectedCategory === 'ALL' || inc.category === selectedCategory;
      const matchSeverity = selectedSeverity === 'ALL' || inc.severity === selectedSeverity;
      const matchVerification = selectedVerification === 'ALL' || inc.verificationStatus === selectedVerification;

      return matchSearch && matchCategory && matchSeverity && matchVerification;
    });
  }, [incidents, searchTerm, selectedCategory, selectedSeverity, selectedVerification]);

  const activeFiltersCount =
    (selectedCategory !== 'ALL' ? 1 : 0) +
    (selectedSeverity !== 'ALL' ? 1 : 0) +
    (selectedVerification !== 'ALL' ? 1 : 0);

  return (
    <div className="relative w-full h-[calc(100vh-4rem)] overflow-hidden bg-[#E2E8F0]">
      {/* 1. MAP VIEWPORT: Dominant Full-Screen Element */}
      <div className="absolute inset-0 z-0">
        <ChennaiLeafletMap
          incidents={filteredIncidents}
          hotspots={hotspots}
          selectedIncident={selectedIncident}
          onSelectIncident={handleMarkerSelect}
          activeLayers={activeLayers}
          height="100%"
        />
      </div>

      {/* 2. TOP FLOATING CONTROLS: Compact and Accessible */}
      <div className="absolute top-3.5 left-3.5 z-[400] flex flex-wrap items-center gap-2">
        {/* Compact Search */}
        <div className="flex items-center bg-[#FFFFFF] border border-[#DFE6EA] rounded-lg shadow-sm px-3 py-1.5 w-64 md:w-72">
          <Search className="w-4 h-4 text-[#61758A] mr-2 shrink-0" />
          <input
            type="text"
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
            placeholder="Search road or area..."
            className="w-full text-xs md:text-sm text-[#183247] placeholder-[#61758A] bg-transparent focus:outline-none"
          />
          {searchTerm && (
            <button
              onClick={() => setSearchTerm('')}
              className="text-[#61758A] hover:text-[#183247] p-0.5"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          )}
        </div>

        {/* Filter Toggle */}
        <button
          onClick={() => setShowFilterDrawer(!showFilterDrawer)}
          className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg border text-xs md:text-sm font-semibold shadow-xs transition-colors ${
            showFilterDrawer || activeFiltersCount > 0
              ? 'bg-[#21627F] text-white border-[#21627F]'
              : 'bg-[#FFFFFF] text-[#183247] border-[#DFE6EA] hover:bg-[#F5F7F8]'
          }`}
        >
          <SlidersHorizontal className="w-3.5 h-3.5" />
          <span>Filters</span>
          {activeFiltersCount > 0 && (
            <span className="w-4 h-4 rounded-full bg-white text-[#21627F] text-[10px] font-bold flex items-center justify-center ml-0.5">
              {activeFiltersCount}
            </span>
          )}
        </button>

        {/* Export Report Trigger */}
        <button
          onClick={() => setIsExportModalOpen(true)}
          className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-[#DFE6EA] bg-[#FFFFFF] hover:bg-[#F5F7F8] text-[#183247] text-xs md:text-sm font-semibold shadow-xs transition-colors"
        >
          <FileDown className="w-3.5 h-3.5 text-[#21627F]" />
          <span>Export Report</span>
        </button>
      </div>

      {/* 3. COLLAPSIBLE FILTER PANEL */}
      {showFilterDrawer && (
        <div className="absolute top-14 left-3.5 z-[450] w-76 bg-[#FFFFFF] border border-[#DFE6EA] rounded-xl shadow-xl p-3.5 text-xs space-y-3 animate-in fade-in zoom-in-95 duration-150">
          <div className="flex items-center justify-between pb-1.5 border-b border-[#DFE6EA]">
            <h4 className="font-bold text-xs text-[#183247]">Filter incidents</h4>
            <button
              onClick={() => setShowFilterDrawer(false)}
              className="text-[#61758A] hover:text-[#183247] p-1"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          </div>

          <div>
            <label className="text-[11px] font-semibold text-[#61758A] block mb-1">Category</label>
            <select
              value={selectedCategory}
              onChange={(e) => setSelectedCategory(e.target.value)}
              className="w-full px-2.5 py-1 bg-[#F5F7F8] border border-[#DFE6EA] rounded-md text-xs text-[#183247] focus:outline-none focus:border-[#21627F]"
            >
              <option value="ALL">All categories</option>
              <option value="Traffic Congestion">Traffic congestion</option>
              <option value="Waterlogging & Drainage">Waterlogging & drainage</option>
              <option value="Potholes & Road Damage">Road damage</option>
              <option value="Road Closures & Diversions">Road closures</option>
              <option value="Accidents & Hazards">Accidents & hazards</option>
              <option value="Public Transport Disruptions">Public transport</option>
            </select>
          </div>

          <div>
            <label className="text-[11px] font-semibold text-[#61758A] block mb-1">Severity</label>
            <select
              value={selectedSeverity}
              onChange={(e) => setSelectedSeverity(e.target.value)}
              className="w-full px-2.5 py-1 bg-[#F5F7F8] border border-[#DFE6EA] rounded-md text-xs text-[#183247] focus:outline-none focus:border-[#21627F]"
            >
              <option value="ALL">All severities</option>
              <option value="CRITICAL">Critical</option>
              <option value="HIGH">High</option>
              <option value="MEDIUM">Medium</option>
              <option value="LOW">Low</option>
            </select>
          </div>

          <div>
            <label className="text-[11px] font-semibold text-[#61758A] block mb-1">Verification status</label>
            <select
              value={selectedVerification}
              onChange={(e) => setSelectedVerification(e.target.value)}
              className="w-full px-2.5 py-1 bg-[#F5F7F8] border border-[#DFE6EA] rounded-md text-xs text-[#183247] focus:outline-none focus:border-[#21627F]"
            >
              <option value="ALL">All verification states</option>
              <option value="AGENCY_CONFIRMED">Agency confirmed</option>
              <option value="CORROBORATED">Corroborated</option>
              <option value="UNVERIFIED">Unverified</option>
              <option value="CONFLICTING">Conflicting</option>
            </select>
          </div>

          <p className="text-[11px] text-[#61758A] leading-snug">
            Shows incidents active in the last 3 hours. Older ones leave the map automatically.
          </p>

          <div className="pt-2 border-t border-[#DFE6EA] flex items-center justify-between text-[11px]">
            <span className="text-[#61758A]">{filteredIncidents.length} matching</span>
            {activeFiltersCount > 0 && (
              <button
                onClick={() => {
                  setSelectedCategory('ALL');
                  setSelectedSeverity('ALL');
                  setSelectedVerification('ALL');
                  setSelectedDateRange('today');
                }}
                className="text-[#21627F] hover:underline font-semibold"
              >
                Reset all
              </button>
            )}
          </div>
        </div>
      )}

      {/* 4. THREE-STATE INCIDENT PANEL (Closed, Compact, Expanded) */}

      {/* STATE 2: COMPACT INCIDENT PANEL (Clear, concise card) */}
      {selectedIncident && panelState === 'compact' && (
        <div className="absolute bottom-5 right-5 z-[450] w-88 bg-[#FFFFFF] border border-[#DFE6EA] rounded-xl shadow-xl p-3.5 text-xs space-y-2.5 animate-in slide-in-from-bottom-2 duration-150">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-1.5 truncate pr-2">
              <span className="font-bold text-xs text-[#21627F] truncate">{selectedIncident.locality}</span>
              <span className="text-[#CBD5E1]">·</span>
              <span className="text-[#61758A] text-[11px] truncate">{selectedIncident.category}</span>
            </div>

            <div className="flex items-center gap-1 shrink-0">
              {/* Expand Button */}
              <button
                onClick={() => setPanelState('expanded')}
                title="Expand full incident details"
                aria-label="Expand details"
                className="p-1 rounded text-[#61758A] hover:text-[#183247] hover:bg-[#EDF2F5] transition-colors"
              >
                <Maximize2 className="w-3.5 h-3.5" />
              </button>
              {/* Close Button */}
              <button
                onClick={() => setPanelState('closed')}
                title="Close panel"
                aria-label="Close panel"
                className="p-1 rounded text-[#61758A] hover:text-[#183247] hover:bg-[#EDF2F5] transition-colors"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>

          <h3 className="text-xs md:text-sm font-bold text-[#183247] leading-snug line-clamp-1">
            {selectedIncident.title}
          </h3>

          <p className="text-[11px] text-[#61758A] leading-relaxed line-clamp-2">
            {selectedIncident.aiInterpretation.extractedComplaint}
          </p>

          <div className="p-2 bg-[#F5F7F8] rounded-lg flex items-center justify-between text-[11px] text-[#61758A]">
            <div>
              <span>Severity: </span>
              <strong
                className={
                  selectedIncident.severity === 'CRITICAL' ? 'text-[#C94F52]' : 'text-[#D99535]'
                }
              >
                {selectedIncident.severity}
              </strong>
            </div>
            <div>
              <span>Reports: </span>
              <strong className="text-[#183247]">{selectedIncident.relatedReportCount}</strong>
            </div>
            <div>
              <span>Status: </span>
              <strong className="text-[#183247]">{VERIFICATION_LABEL[selectedIncident.verificationStatus]}</strong>
            </div>
          </div>

          <div className="pt-0.5 flex items-center justify-between">
            <DataLabelBadge label={selectedIncident.dataOrigin} size="sm" />
            <button
              onClick={() => setPanelState('expanded')}
              className="text-xs font-semibold text-[#21627F] hover:underline flex items-center gap-1"
            >
              <span>View full details</span>
              <ChevronRight className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>
      )}

      {/* STATE 3: EXPANDED INCIDENT PANEL (Detailed investigation workspace) */}
      {selectedIncident && panelState === 'expanded' && (
        <div className="absolute inset-y-0 right-0 z-[500] w-full max-w-xl bg-[#FFFFFF] border-l border-[#DFE6EA] shadow-2xl flex flex-col overflow-hidden animate-in slide-in-from-right duration-200">
          {/* Header */}
          <div className="p-3.5 bg-[#FFFFFF] border-b border-[#DFE6EA] flex items-center justify-between shrink-0">
            <div className="flex items-center gap-2">
              <span className="font-mono text-xs font-bold text-[#21627F] bg-[#EDF2F5] px-2 py-0.5 rounded">
                {selectedIncident.id}
              </span>
              <DataLabelBadge label={selectedIncident.dataOrigin} size="sm" />
              <span
                className={`text-xs font-semibold px-2 py-0.5 rounded ${
                  selectedIncident.severity === 'CRITICAL'
                    ? 'text-[#C94F52] bg-[#C94F52]/10'
                    : 'text-[#D99535] bg-[#D99535]/10'
                }`}
              >
                {selectedIncident.severity}
              </span>
            </div>

            <div className="flex items-center gap-1">
              {/* Collapse to compact button */}
              <button
                onClick={() => setPanelState('compact')}
                title="Collapse to compact view"
                aria-label="Collapse to compact"
                className="p-1.5 rounded-md text-[#61758A] hover:text-[#183247] hover:bg-[#EDF2F5] transition-colors"
              >
                <Minimize2 className="w-4 h-4" />
              </button>
              {/* Close completely button */}
              <button
                onClick={() => setPanelState('closed')}
                title="Close panel"
                aria-label="Close panel"
                className="p-1.5 rounded-md text-[#61758A] hover:text-[#183247] hover:bg-[#EDF2F5] transition-colors"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
          </div>

          {/* Title Area */}
          <div className="p-4 border-b border-[#DFE6EA] bg-[#FFFFFF] shrink-0">
            <span className="text-xs font-semibold text-[#21627F] block mb-1">
              {selectedIncident.category}
            </span>
            <h2 className="text-base font-bold text-[#183247] leading-snug">
              {selectedIncident.title}
            </h2>
            <div className="flex items-center gap-2 mt-1.5 text-xs text-[#61758A]">
              <MapPin className="w-3.5 h-3.5 text-[#21627F]" />
              <span className="font-medium text-[#183247]">{selectedIncident.location}</span>
              <span>·</span>
              <span>{selectedIncident.locality}</span>
            </div>
          </div>

          {/* Tabs */}
          <div className="flex items-center px-4 bg-[#F5F7F8] border-b border-[#DFE6EA] gap-2 overflow-x-auto shrink-0 select-none">
            {[
              { id: 'overview', label: 'Overview' },
              { id: 'ai', label: 'AI Interpretation' },
              { id: 'evidence', label: `Evidence (${selectedIncident.evidence.length})` },
              { id: 'timeline', label: 'Timeline' },
            ].map((tab) => (
              <button
                key={tab.id}
                onClick={() => setExpandedTab(tab.id as any)}
                className={`py-2 px-3 text-xs font-semibold whitespace-nowrap border-b-2 transition-colors ${
                  expandedTab === tab.id
                    ? 'text-[#21627F] border-[#21627F]'
                    : 'text-[#61758A] border-transparent hover:text-[#183247]'
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>

          {/* Body Content */}
          <div className="flex-1 overflow-y-auto p-4 space-y-3.5 text-xs">
            {expandedTab === 'overview' && (
              <div className="space-y-3">
                <div className="grid grid-cols-3 gap-2.5">
                  <div className="p-2.5 bg-[#F5F7F8] border border-[#DFE6EA] rounded-lg">
                    <span className="text-[10px] text-[#61758A] block">Priority score</span>
                    <span className="text-base font-bold text-[#183247] mt-0.5 block">
                      {selectedIncident.priorityScore}/100
                    </span>
                  </div>
                  <div className="p-2.5 bg-[#F5F7F8] border border-[#DFE6EA] rounded-lg">
                    <span className="text-[10px] text-[#61758A] block">Confidence</span>
                    <span className="text-base font-bold text-[#278B7A] mt-0.5 block">
                      {selectedIncident.confidenceScore}%
                    </span>
                  </div>
                  <div className="p-2.5 bg-[#F5F7F8] border border-[#DFE6EA] rounded-lg">
                    <span className="text-[10px] text-[#61758A] block">Unique reports</span>
                    <span className="text-base font-bold text-[#21627F] mt-0.5 block">
                      {selectedIncident.relatedReportCount}
                    </span>
                  </div>
                </div>

                <div className="p-3 bg-[#FFFFFF] border border-[#DFE6EA] rounded-lg">
                  <span className="font-bold text-xs text-[#183247] block mb-1">
                    Synthesized ground reality
                  </span>
                  <p className="text-xs text-[#61758A] leading-relaxed">
                    {selectedIncident.aiInterpretation.extractedComplaint}
                  </p>
                </div>

                {selectedIncident.impactMetrics && (
                  <div className="p-3 bg-[#F5F7F8] border border-[#DFE6EA] rounded-lg space-y-1">
                    <span className="font-bold text-xs text-[#183247] flex items-center gap-1.5">
                      <TrendingDown className="w-3.5 h-3.5 text-[#D99535]" />
                      Corridor impact metrics
                    </span>
                    <div className="grid grid-cols-3 gap-2 pt-1 text-[#61758A]">
                      <div>
                        <span className="text-[10px] block">Delay</span>
                        <strong className="text-xs text-[#183247]">+{selectedIncident.impactMetrics.avgDelayMinutes} mins</strong>
                      </div>
                      <div>
                        <span className="text-[10px] block">Commuters affected</span>
                        <strong className="text-xs text-[#183247]">~{selectedIncident.impactMetrics.affectedCommutersEstimate?.toLocaleString()}</strong>
                      </div>
                      <div>
                        <span className="text-[10px] block">Road restriction</span>
                        <strong className="text-xs text-[#C94F52]">{selectedIncident.impactMetrics.roadWidthRestrictedPercent}%</strong>
                      </div>
                    </div>
                  </div>
                )}
              </div>
            )}

            {expandedTab === 'ai' && (
              <div className="space-y-3">
                <div className="p-3.5 bg-[#FFFFFF] border border-[#DFE6EA] rounded-lg space-y-2">
                  <span className="font-bold text-xs text-[#183247] block">Natural language synthesis</span>
                  <p className="text-xs text-[#61758A] leading-relaxed bg-[#F5F7F8] p-2.5 rounded-md">
                    "{selectedIncident.aiInterpretation.extractedComplaint}"
                  </p>
                  <div className="grid grid-cols-2 gap-2 pt-1 text-[#61758A]">
                    <div>
                      <span className="text-[10px] block">Detected language</span>
                      <strong className="text-[#183247]">{selectedIncident.aiInterpretation.detectedLanguage}</strong>
                    </div>
                    <div>
                      <span className="text-[10px] block">Deduplicated posts</span>
                      <strong className="text-[#21627F]">{selectedIncident.aiInterpretation.duplicateDetectionCount} duplicate posts merged</strong>
                    </div>
                  </div>
                </div>
              </div>
            )}

            {expandedTab === 'evidence' && (
              <div className="space-y-2.5">
                {selectedIncident.evidence.map((ev) => (
                  <div key={ev.id} className="p-3 bg-[#FFFFFF] border border-[#DFE6EA] rounded-lg space-y-1.5">
                    <div className="flex items-center justify-between">
                      <strong className="text-xs text-[#183247]">{ev.sourcePlatform || ev.sourceName}</strong>
                      <span className="text-[10px] text-[#61758A]">{ev.publishedAt}</span>
                    </div>
                    <p className="text-xs text-[#61758A] italic bg-[#F5F7F8] p-2 rounded">
                      "{ev.sourceText}"
                    </p>
                    <div className="flex items-center justify-between text-[11px] pt-0.5">
                      <span className="text-[#278B7A] font-semibold flex items-center gap-1">
                        <ShieldCheck className="w-3 h-3" />
                        {ev.verificationStatus}
                      </span>
                      <a
                        href={ev.sourceUrl}
                        target="_blank"
                        rel="noreferrer"
                        className="text-[#21627F] hover:underline flex items-center gap-1 font-medium"
                      >
                        Open source <ExternalLink className="w-3 h-3" />
                      </a>
                    </div>
                  </div>
                ))}
              </div>
            )}

            {expandedTab === 'timeline' && (
              <div className="space-y-3">
                <div className="relative pl-5 space-y-3 before:absolute before:left-2 before:top-2 before:bottom-2 before:w-0.5 before:bg-[#DFE6EA]">
                  {selectedIncident.timeline.map((item, idx) => (
                    <div key={idx} className="relative">
                      <div className="absolute -left-5 top-1 w-2.5 h-2.5 rounded-full bg-[#21627F] ring-4 ring-[#FFFFFF]" />
                      <div className="flex items-center gap-2">
                        <span className="font-semibold text-[#183247]">{item.timestamp}</span>
                        <span className="text-[#61758A]">· {item.actor}</span>
                      </div>
                      <p className="text-xs text-[#61758A] mt-0.5">{item.event}</p>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>

          {/* Footer Actions */}
          <div className="p-3.5 bg-[#FFFFFF] border-t border-[#DFE6EA] flex items-center justify-between shrink-0">
            <span className="text-xs text-[#61758A]">
              <strong className="text-[#183247]">{selectedIncident.zone}</strong>
            </span>
            <div className="flex items-center gap-2">
              <button
                onClick={() => setPanelState('compact')}
                className="px-3 py-1.5 rounded-lg border border-[#DFE6EA] text-xs font-semibold text-[#183247] hover:bg-[#F5F7F8]"
              >
                Collapse
              </button>
              <button
                onClick={() => onOpenFullDetail?.(selectedIncident)}
                className="px-3.5 py-1.5 rounded-lg bg-[#21627F] hover:bg-[#1a4f66] text-xs font-semibold text-white"
              >
                Full details and review
              </button>
            </div>
          </div>
        </div>
      )}

      {/* 5. MAP REPORT & EXPORT MODAL */}
      <MapReportModal
        isOpen={isExportModalOpen}
        onClose={() => setIsExportModalOpen(false)}
        incidents={filteredIncidents}
        selectedIncident={selectedIncident}
      />
    </div>
  );
};
