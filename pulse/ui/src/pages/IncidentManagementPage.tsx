import React, { useState } from 'react';
import { Incident } from '../types/mobility';
import { IncidentTable } from '../components/incidents/IncidentTable';
import { ReportProblem } from '../components/incidents/ReportProblem';
import { SourcesRead } from '../components/incidents/SourcesRead';
import { Plus, FileDown } from 'lucide-react';
import { CategoryFilter } from '../api/Categories';
import { VERIFICATION_LABEL } from '../api/adapter';
import { useDay } from '../api/Day';

interface IncidentManagementPageProps {
  /** before the category filter */
  all: Incident[];
  incidents: Incident[];
  selectedIncident: Incident | null;
  onSelectIncident: (incident: Incident) => void;
  /** opens the incident panel (the address changes to #/incident/<id>) */
  onOpen: (incident: Incident) => void;
  loading?: boolean;
}

export const IncidentManagementPage: React.FC<IncidentManagementPageProps> = ({
  all,
  incidents,
  selectedIncident,
  onSelectIncident,
  onOpen,
  loading = false,
}) => {
  const [showReport, setShowReport] = useState(false);
  const { date, isToday, unknown } = useDay();

  // railway records of long-distance trains can be listed, but are never counted
  const counted = incidents.filter((i) => !(i.feedOnly && i.longDistance));
  const total = counted.length;
  const complaints = counted.filter((i) => i.kind === 'service_issue').length;
  const critical = counted.filter((i) => i.severity === 'CRITICAL').length;
  const unverified = counted.filter((i) => i.verificationStatus === 'UNVERIFIED').length;
  const solid = counted.filter((i) => i.verificationStatus === 'CORROBORATED' || i.verificationStatus === 'AGENCY_CONFIRMED').length;

  // nothing was read for this date, so nothing can be counted
  const shown = (n: number) => (!total && unknown() ? '–' : n);

  const handleRowClick = (incident: Incident) => {
    onSelectIncident(incident);
    onOpen(incident);
  };

  const exportCsv = () => {
    const headers = ['ID', 'Title', 'Category', 'MainCategoryID', 'SubcategoryID', 'Severity', 'Place', 'FirstDetected', 'Priority', 'ConfidencePercent', 'Verification', 'Reports', 'Status', 'DataOrigin', 'Kind', 'Scope', 'Route', 'From', 'To', 'StartDate', 'EndDate', 'RailwayRecordOnly', 'LongDistance', 'RecordDate', 'DayState', 'DayNumber'];
    const q = (v: unknown) => `"${String(v ?? '').replace(/"/g, '""')}"`;
    const rows = incidents.map((inc) => [
      inc.id, inc.title, inc.category, inc.main, inc.sub, inc.severity, inc.locality, inc.firstDetectedAt, inc.priorityScore, inc.confidenceScore,
      VERIFICATION_LABEL[inc.verificationStatus], inc.relatedReportCount, inc.statusLabel, inc.dataOrigin,
      inc.kind === 'service_issue' ? 'Service complaint' : 'Incident', inc.scope, inc.routeNo, inc.fromStop, inc.toStop, inc.startDate, inc.endDate, inc.feedOnly ? 'yes' : 'no', inc.longDistance ? 'yes' : 'no', date, inc.dayState, inc.dayNo,
    ].map(q).join(','));
    const blob = new Blob(['\ufeff' + [headers.join(','), ...rows].join('\n')], { type: 'text/csv;charset=utf-8' });
    const link = document.createElement('a');
    link.href = URL.createObjectURL(blob);
    link.download = `chennai_incidents_${date}.csv`;
    link.click();
    URL.revokeObjectURL(link.href);
  };

  return (
    <div className="p-4 lg:p-6 space-y-4 max-w-[1536px] mx-auto w-full">
      <div className="flex flex-wrap items-center justify-between gap-3 pb-3 border-b border-[#DDE2E8]">
        <div>
          <h1 className="text-xl lg:text-2xl font-bold tracking-tight text-[#14181F]">Incidents</h1>
          <p className="text-xs md:text-sm text-[#5A6472]">
            Select a row to see the evidence and record a decision.
          </p>
        </div>

        <div className="flex items-center gap-2">
          <button
            onClick={exportCsv}
            className="px-3 py-1.5 rounded-sm border border-[#DDE2E8] bg-[#FFFFFF] hover:bg-[#F3F5F8] text-xs font-semibold text-[#14181F] flex items-center gap-1.5 transition-colors"
          >
            <FileDown className="w-3.5 h-3.5 text-[#5A6472]" />
            <span>Export CSV</span>
          </button>
          <button
            onClick={() => setShowReport((v) => !v)}
            className="px-3.5 py-1.5 rounded-sm bg-[#FFC20E] hover:bg-[#E5AC00] text-xs font-semibold text-[#14181F] flex items-center gap-1.5 transition-colors"
          >
            <Plus className="w-3.5 h-3.5" />
            <span>Report a problem</span>
          </button>
        </div>
      </div>

      {showReport && <ReportProblem onClose={() => setShowReport(false)} />}

      <CategoryFilter items={all} />

      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <div className="py-2.5 px-3.5 bg-[#FFFFFF] border border-[#DDE2E8] rounded-sm flex items-center justify-between">
          <div>
            <span className="text-xs text-[#5A6472] font-medium block">Incidents shown</span>
            <span className={`${!total && unknown() ? 'text-sm' : 'text-xl lg:text-2xl'} font-bold text-[#14181F] mt-0.5 block`}>{total || unknown() || 0}</span>
          </div>
          {!(!total && unknown()) && <span className="text-[10px] text-[#5A6472] text-right">{total - complaints} {isToday ? 'happening now' : 'incidents'}<br />{complaints} service complaint{complaints === 1 ? '' : 's'}</span>}
        </div>
        <div className="py-2.5 px-3.5 bg-[#FFFFFF] border border-[#DDE2E8] rounded-sm flex items-center justify-between">
          <div>
            <span className="text-xs text-[#D12B1F] font-medium block">Critical</span>
            <span className="text-xl lg:text-2xl font-bold text-[#D12B1F] mt-0.5 block">{shown(critical)}</span>
          </div>
          <span className="text-[10px] text-[#D12B1F] text-right font-medium">Highest<br />severity band</span>
        </div>
        <div className="py-2.5 px-3.5 bg-[#FFFFFF] border border-[#DDE2E8] rounded-sm flex items-center justify-between">
          <div>
            <span className="text-xs text-[#C77700] font-medium block">Unverified</span>
            <span className="text-xl lg:text-2xl font-bold text-[#C77700] mt-0.5 block">{shown(unverified)}</span>
          </div>
          <span className="text-[10px] text-[#C77700] text-right font-medium">No other source<br />yet</span>
        </div>
        <div className="py-2.5 px-3.5 bg-[#FFFFFF] border border-[#DDE2E8] rounded-sm flex items-center justify-between">
          <div>
            <span className="text-xs text-[#0F8F47] font-medium block">Corroborated or confirmed</span>
            <span className="text-xl lg:text-2xl font-bold text-[#0F8F47] mt-0.5 block">{shown(solid)}</span>
          </div>
          <span className="text-[10px] text-[#0F8F47] text-right font-medium">Backed by<br />other sources</span>
        </div>
      </div>

      <IncidentTable
        incidents={incidents}
        onSelectIncident={handleRowClick}
        selectedIncidentId={selectedIncident?.id}
        loading={loading}
        nothingToday={!incidents.length}
        emptyHint={<SourcesRead />}
      />

    </div>
  );
};
