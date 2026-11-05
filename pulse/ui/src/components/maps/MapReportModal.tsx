import React, { useState } from 'react';
import { Incident } from '../../types/mobility';
import { DataLabelBadge } from '../ui/DataLabelBadge';
import {
  X,
  FileDown,
  Printer,
  FileText,
  Calendar,
  MapPin,
  Check,
  ShieldCheck,
  AlertTriangle,
  Download,
} from 'lucide-react';

interface MapReportModalProps {
  isOpen: boolean;
  onClose: () => void;
  incidents: Incident[];
  selectedIncident?: Incident | null;
}

export const MapReportModal: React.FC<MapReportModalProps> = ({
  isOpen,
  onClose,
  incidents,
  selectedIncident,
}) => {
  const [reportScope, setReportScope] = useState<'all' | 'selected' | 'locality' | 'critical'>('all');
  const [selectedLocality, setSelectedLocality] = useState<string>('All');
  const [selectedCategory, setSelectedCategory] = useState<string>('All');
  const [reportGenerated, setReportGenerated] = useState(false);

  if (!isOpen) return null;

  // Filter incidents for report
  const reportIncidents = incidents.filter((inc) => {
    if (reportScope === 'selected' && selectedIncident) {
      return inc.id === selectedIncident.id;
    }
    if (reportScope === 'critical') {
      return inc.severity === 'CRITICAL';
    }
    if (reportScope === 'locality' && selectedLocality !== 'All') {
      return inc.locality === selectedLocality;
    }
    if (selectedCategory !== 'All') {
      return inc.category === selectedCategory;
    }
    return true;
  });

  const localities = Array.from(new Set(incidents.map((i) => i.locality)));
  const categories = Array.from(new Set(incidents.map((i) => i.category)));

  // Generate CSV download
  const handleDownloadCSV = () => {
    const headers = [
      'Incident ID',
      'Title',
      'Category',
      'Locality',
      'Zone',
      'Severity',
      'Priority Score',
      'Confidence Score',
      'First Detected',
      'Latest Report',
      'Unique Reports',
      'Verification Status',
      'Data Origin',
      'Latitude',
      'Longitude',
    ];

    const rows = reportIncidents.map((i) => [
      i.id,
      `"${i.title.replace(/"/g, '""')}"`,
      `"${i.category}"`,
      `"${i.locality}"`,
      `"${i.zone}"`,
      i.severity,
      i.priorityScore,
      `${i.confidenceScore}%`,
      `"${i.firstDetected}"`,
      `"${i.latestReport}"`,
      i.relatedReportCount,
      i.verificationStatus,
      i.dataOrigin,
      i.coordinates[0],
      i.coordinates[1],
    ]);

    const csvContent = [headers.join(','), ...rows.map((e) => e.join(','))].join('\n');
    const blob = new Blob([csvContent], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.setAttribute('href', url);
    link.setAttribute('download', `Chennai_Mobility_Report_${new Date().toISOString().slice(0, 10)}.csv`);
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
  };

  // Trigger print for PDF export
  const handlePrintPDF = () => {
    window.print();
  };

  return (
    <div className="fixed inset-0 z-[600] flex items-center justify-center bg-black/40 backdrop-blur-xs p-4 overflow-y-auto animate-in fade-in duration-150">
      <div className="bg-[#FFFFFF] border border-[#D8D3C7] rounded-sm shadow-2xl w-full max-w-4xl max-h-[90vh] flex flex-col overflow-hidden">
        {/* Header */}
        <div className="p-5 border-b border-[#D8D3C7] flex items-center justify-between bg-[#F6F3EC]">
          <div className="flex items-center gap-2.5">
            <div className="p-2 rounded-sm bg-[#1C1F24] text-white">
              <FileDown className="w-5 h-5" />
            </div>
            <div>
              <h3 className="text-lg font-bold text-[#1C1F24]">Generate Mobility Incident Report</h3>
              <p className="text-xs text-[#666257]">
                Official PDF brief & structured CSV data export for Greater Chennai Corporation
              </p>
            </div>
          </div>

          <button
            onClick={onClose}
            aria-label="Close modal"
            className="p-1.5 rounded-sm text-[#666257] hover:text-[#1C1F24] hover:bg-[#ECE8DE] transition-colors"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Configuration Controls */}
        <div className="p-5 border-b border-[#D8D3C7] bg-[#FFFFFF] space-y-4 text-xs">
          <div>
            <label className="text-xs font-semibold text-[#1C1F24] block mb-1.5">
              Select Report Scope
            </label>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
              <button
                onClick={() => setReportScope('all')}
                className={`p-2.5 rounded-sm border text-left font-medium transition-colors ${
                  reportScope === 'all'
                    ? 'border-[#1C1F24] bg-[#ECE8DE] text-[#1C1F24]'
                    : 'border-[#D8D3C7] text-[#666257] hover:bg-[#F6F3EC]'
                }`}
              >
                <span className="block font-bold text-sm text-[#1C1F24]">All Incidents</span>
                <span className="text-[11px] text-[#666257]">Entire Chennai Map ({incidents.length})</span>
              </button>

              <button
                onClick={() => setReportScope('critical')}
                className={`p-2.5 rounded-sm border text-left font-medium transition-colors ${
                  reportScope === 'critical'
                    ? 'border-[#1C1F24] bg-[#ECE8DE] text-[#1C1F24]'
                    : 'border-[#D8D3C7] text-[#666257] hover:bg-[#F6F3EC]'
                }`}
              >
                <span className="block font-bold text-sm text-[#B3261E]">Critical Issues Only</span>
                <span className="text-[11px] text-[#666257]">P1 Priority ({incidents.filter((i) => i.severity === 'CRITICAL').length})</span>
              </button>

              <button
                onClick={() => setReportScope('locality')}
                className={`p-2.5 rounded-sm border text-left font-medium transition-colors ${
                  reportScope === 'locality'
                    ? 'border-[#1C1F24] bg-[#ECE8DE] text-[#1C1F24]'
                    : 'border-[#D8D3C7] text-[#666257] hover:bg-[#F6F3EC]'
                }`}
              >
                <span className="block font-bold text-sm text-[#1C1F24]">By Locality / Zone</span>
                <span className="text-[11px] text-[#666257]">Filter specific corridor</span>
              </button>

              {selectedIncident && (
                <button
                  onClick={() => setReportScope('selected')}
                  className={`p-2.5 rounded-sm border text-left font-medium transition-colors ${
                    reportScope === 'selected'
                      ? 'border-[#1C1F24] bg-[#ECE8DE] text-[#1C1F24]'
                      : 'border-[#D8D3C7] text-[#666257] hover:bg-[#F6F3EC]'
                  }`}
                >
                  <span className="block font-bold text-sm text-[#2E7D4F]">Selected Incident</span>
                  <span className="text-[11px] text-[#666257] truncate">{selectedIncident.id}</span>
                </button>
              )}
            </div>
          </div>

          {/* Secondary Selectors */}
          <div className="flex flex-wrap items-center gap-4 pt-1">
            {reportScope === 'locality' && (
              <div className="flex items-center gap-2">
                <span className="text-xs text-[#666257]">Locality:</span>
                <select
                  value={selectedLocality}
                  onChange={(e) => setSelectedLocality(e.target.value)}
                  className="px-2.5 py-1.5 bg-[#F6F3EC] border border-[#D8D3C7] rounded-sm text-xs text-[#1C1F24] focus:outline-none focus:border-[#1C1F24]"
                >
                  <option value="All">All Localities</option>
                  {localities.map((loc) => (
                    <option key={loc} value={loc}>{loc}</option>
                  ))}
                </select>
              </div>
            )}

            <div className="flex items-center gap-2">
              <span className="text-xs text-[#666257]">Category:</span>
              <select
                value={selectedCategory}
                onChange={(e) => setSelectedCategory(e.target.value)}
                className="px-2.5 py-1.5 bg-[#F6F3EC] border border-[#D8D3C7] rounded-sm text-xs text-[#1C1F24] focus:outline-none focus:border-[#1C1F24]"
              >
                <option value="All">All Categories</option>
                {categories.map((c) => (
                  <option key={c} value={c}>{c}</option>
                ))}
              </select>
            </div>

            <span className="text-xs text-[#666257] ml-auto">
              Selected: <strong className="text-[#1C1F24]">{reportIncidents.length}</strong> incidents
            </span>
          </div>
        </div>

        {/* Report Preview Body (Scrollable & Printable) */}
        <div id="printable-report" className="flex-1 overflow-y-auto p-6 space-y-6 text-xs bg-[#FFFFFF]">
          {/* Official Document Masthead */}
          <div className="border-b-2 border-[#1C1F24] pb-4">
            <div className="flex items-start justify-between">
              <div>
                <span className="text-[11px] font-mono text-[#666257] uppercase tracking-wider block">
                  GREATER CHENNAI CORPORATION · MOBILITY COMMAND
                </span>
                <h2 className="text-xl font-bold text-[#1C1F24] mt-0.5">
                  Urban Mobility Incident Intelligence Report
                </h2>
                <p className="text-xs text-[#666257] mt-1">
                  Generated on {new Date().toLocaleDateString('en-IN', { day: 'numeric', month: 'long', year: 'numeric' })} at {new Date().toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' })}
                </p>
              </div>

              <div className="text-right">
                <span className="inline-block px-2.5 py-1 rounded-sm bg-[#ECE8DE] text-xs font-semibold text-[#1C1F24] border border-[#D8D3C7]">
                  OFFICIAL CIVIC BRIEF
                </span>
                <span className="text-[11px] text-[#666257] block mt-1">
                  Scope: {reportScope === 'all' ? 'All GCC Zones' : reportScope === 'critical' ? 'Critical Issues' : selectedLocality}
                </span>
              </div>
            </div>
          </div>

          {/* List of Incidents in Report */}
          <div className="space-y-6">
            {reportIncidents.map((inc, idx) => (
              <div key={inc.id} className="p-4 rounded-sm border border-[#D8D3C7] bg-[#F6F3EC]/40 space-y-3">
                {/* Header */}
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span className="text-xs font-mono font-bold text-[#1C1F24] bg-[#FFFFFF] px-2 py-0.5 rounded-sm border border-[#D8D3C7]">
                      #{idx + 1} · {inc.id}
                    </span>
                    <span className="font-semibold text-sm text-[#1C1F24]">{inc.title}</span>
                  </div>
                  <div className="flex items-center gap-2">
                    <span
                      className={`text-xs px-2 py-0.5 rounded-sm font-bold ${
                        inc.severity === 'CRITICAL'
                          ? 'text-[#B3261E] bg-[#B3261E]/10'
                          : 'text-[#BF7A0A] bg-[#BF7A0A]/10'
                      }`}
                    >
                      {inc.severity} (Priority {inc.priorityScore}/100)
                    </span>
                    <DataLabelBadge label={inc.dataOrigin} size="sm" />
                  </div>
                </div>

                {/* Geography & Time */}
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs py-1.5 border-y border-[#D8D3C7] text-[#666257]">
                  <div>
                    <span className="text-[10px] uppercase block font-medium">Locality & Zone</span>
                    <strong className="text-[#1C1F24]">{inc.locality} ({inc.zone})</strong>
                  </div>
                  <div>
                    <span className="text-[10px] uppercase block font-medium">First Detected</span>
                    <span className="text-[#1C1F24]">{inc.firstDetected}</span>
                  </div>
                  <div>
                    <span className="text-[10px] uppercase block font-medium">Corroborated Reports</span>
                    <strong className="text-[#1C1F24]">{inc.relatedReportCount} unique reports</strong>
                  </div>
                  <div>
                    <span className="text-[10px] uppercase block font-medium">Confidence Score</span>
                    <strong className="text-[#2E7D4F]">{inc.confidenceScore}%</strong>
                  </div>
                </div>

                {/* AI Summary */}
                <div className="text-xs">
                  <span className="text-xs font-semibold text-[#1C1F24] block mb-0.5">
                    Incident Summary & Ground Finding
                  </span>
                  <p className="text-[#666257] leading-relaxed bg-[#FFFFFF] p-2.5 rounded-sm border border-[#D8D3C7]">
                    {inc.aiInterpretation.extractedComplaint}
                  </p>
                </div>

                {/* Supporting Evidence List */}
                <div className="text-xs space-y-1.5">
                  <span className="text-xs font-semibold text-[#1C1F24] block">
                    Supporting Evidence Sources ({inc.evidence.length})
                  </span>
                  <div className="space-y-1.5">
                    {inc.evidence.map((ev) => (
                      <div key={ev.id} className="p-2 rounded-sm bg-[#FFFFFF] border border-[#D8D3C7] flex items-start justify-between gap-3">
                        <div className="space-y-0.5">
                          <div className="flex items-center gap-2">
                            <strong className="text-[#1C1F24]">{ev.sourcePlatform || ev.sourceName}</strong>
                            <span className="text-[#666257] text-[11px]">· {ev.publishedAt}</span>
                          </div>
                          <p className="text-xs text-[#666257] italic">"{ev.sourceText}"</p>
                        </div>
                        <a
                          href={ev.sourceUrl}
                          target="_blank"
                          rel="noreferrer"
                          className="text-[#1C1F24] hover:underline font-mono text-[11px] shrink-0"
                        >
                          Source Link
                        </a>
                      </div>
                    ))}
                  </div>
                </div>

                {/* Linked Commitment if any */}
                {inc.officialCommitmentId && (
                  <div className="p-2.5 rounded-sm bg-[#ECE8DE] border border-[#D8D3C7] text-xs">
                    <span className="font-semibold text-[#1C1F24]">Linked Civic Project: </span>
                    <span className="text-[#1C1F24]">Official Commitment {inc.officialCommitmentId}</span>
                  </div>
                )}
              </div>
            ))}
          </div>
        </div>

        {/* Modal Actions Footer */}
        <div className="p-4 bg-[#F6F3EC] border-t border-[#D8D3C7] flex items-center justify-between">
          <span className="text-xs text-[#666257]">
            Formats supported: Official Printable PDF & Structured CSV Data
          </span>

          <div className="flex items-center gap-2">
            <button
              onClick={handleDownloadCSV}
              className="px-3.5 py-2 rounded-sm border border-[#D8D3C7] bg-[#FFFFFF] hover:bg-[#F6F3EC] text-xs font-semibold text-[#1C1F24] flex items-center gap-1.5 transition-colors"
            >
              <Download className="w-3.5 h-3.5 text-[#1C1F24]" />
              <span>Download CSV</span>
            </button>

            <button
              onClick={handlePrintPDF}
              className="px-4 py-2 rounded-sm bg-[#1C1F24] hover:bg-[#000000] text-xs font-semibold text-white flex items-center gap-1.5 transition-colors"
            >
              <Printer className="w-3.5 h-3.5" />
              <span>Print / Export PDF</span>
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
