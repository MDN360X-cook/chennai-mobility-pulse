import React, { useState } from 'react';
import { Incident } from '../types/mobility';
import { IncidentTable } from '../components/incidents/IncidentTable';
import { Plus, FileDown, Send } from 'lucide-react';
import { sendTestReport } from '../api/LiveData';
import { useToast } from '../components/ui/Toast';
import { VERIFICATION_LABEL } from '../api/adapter';

interface IncidentManagementPageProps {
  incidents: Incident[];
  selectedIncident: Incident | null;
  onSelectIncident: (incident: Incident) => void;
  /** opens the incident panel (the address changes to #/incident/<id>) */
  onOpen: (incident: Incident) => void;
  loading?: boolean;
  feedCount?: number;
  onShowFeed?: () => void;
}

export const IncidentManagementPage: React.FC<IncidentManagementPageProps> = ({
  incidents,
  selectedIncident,
  onSelectIncident,
  onOpen,
  loading = false,
  feedCount = 0,
  onShowFeed,
}) => {
  const toast = useToast();
  const [showReport, setShowReport] = useState(false);
  const [reportText, setReportText] = useState('');
  const [simulatedAgency, setSimulatedAgency] = useState(false);
  const [reportMsg, setReportMsg] = useState('');

  const total = incidents.length;
  const critical = incidents.filter((i) => i.severity === 'CRITICAL').length;
  const unverified = incidents.filter((i) => i.verificationStatus === 'UNVERIFIED').length;
  const solid = incidents.filter((i) => i.verificationStatus === 'CORROBORATED' || i.verificationStatus === 'AGENCY_CONFIRMED').length;

  const handleRowClick = (incident: Incident) => {
    onSelectIncident(incident);
    onOpen(incident);
  };

  const submitReport = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!reportText.trim()) return;
    setReportMsg('Sending…');
    const ok = await sendTestReport(reportText.trim(), simulatedAgency);
    setReportMsg(ok ? 'Sent. It goes through the same pipeline as every other post and appears within a minute if it passes the checks.' : 'Could not send the report.');
    toast(ok ? 'Report sent. It appears within a minute if it passes the checks.' : 'Could not send the report. Is the server running?', ok ? 'ok' : 'error');
    if (ok) setReportText('');
  };

  const exportCsv = () => {
    const headers = ['ID', 'Title', 'Category', 'Severity', 'Place', 'FirstDetected', 'Priority', 'ConfidencePercent', 'Verification', 'Reports', 'IndependentReports', 'Status', 'DataOrigin'];
    const q = (v: unknown) => `"${String(v ?? '').replace(/"/g, '""')}"`;
    const rows = incidents.map((inc) => [
      inc.id, inc.title, inc.category, inc.severity, inc.locality, inc.firstDetectedAt, inc.priorityScore, inc.confidenceScore,
      VERIFICATION_LABEL[inc.verificationStatus], inc.relatedReportCount, inc.independentCount, inc.statusLabel, inc.dataOrigin,
    ].map(q).join(','));
    const blob = new Blob([[headers.join(','), ...rows].join('\n')], { type: 'text/csv;charset=utf-8' });
    const link = document.createElement('a');
    link.href = URL.createObjectURL(blob);
    link.download = `chennai_incidents_${new Date().toISOString().split('T')[0]}.csv`;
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
            <span>Add test report</span>
          </button>
        </div>
      </div>

      {showReport && (
        <form onSubmit={submitReport} className="p-3.5 bg-[#FFFFFF] border border-[#DDE2E8] rounded-sm space-y-2">
          <label className="text-xs font-semibold text-[#14181F] block">
            Type a report as a citizen would (English, Tamil or Tanglish)
          </label>
          <div className="flex flex-wrap items-center gap-2">
            <input
              value={reportText}
              onChange={(e) => setReportText(e.target.value)}
              placeholder='e.g. "Guindy la semma traffic, accident near Kathipara"'
              className="flex-1 min-w-[260px] px-3 py-2 border border-[#DDE2E8] rounded-sm text-sm outline-none focus:border-[#FFC20E]"
            />
            <label
              className="flex items-center gap-1.5 text-xs text-[#5A6472]"
              title="Demo only: sends the text as an agency advisory tagged [SIMULATED]. Real agency feeds need authorised access."
            >
              <input type="checkbox" checked={simulatedAgency} onChange={(e) => setSimulatedAgency(e.target.checked)} />
              agency (simulated)
            </label>
            <button className="px-3.5 py-2 rounded-sm bg-[#FFC20E] text-[#14181F] text-xs font-semibold flex items-center gap-1.5">
              <Send className="w-3.5 h-3.5" /> Send
            </button>
          </div>
          {reportMsg && <p className="text-xs text-[#5A6472]">{reportMsg}</p>}
        </form>
      )}

      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <div className="py-2.5 px-3.5 bg-[#FFFFFF] border border-[#DDE2E8] rounded-sm flex items-center justify-between">
          <div>
            <span className="text-xs text-[#5A6472] font-medium block">Incidents shown</span>
            <span className="text-xl lg:text-2xl font-bold text-[#14181F] mt-0.5 block">{total}</span>
          </div>
          <span className="text-[10px] text-[#5A6472] text-right">Duplicate posts<br />merged into one</span>
        </div>
        <div className="py-2.5 px-3.5 bg-[#FFFFFF] border border-[#DDE2E8] rounded-sm flex items-center justify-between">
          <div>
            <span className="text-xs text-[#D12B1F] font-medium block">Critical</span>
            <span className="text-xl lg:text-2xl font-bold text-[#D12B1F] mt-0.5 block">{critical}</span>
          </div>
          <span className="text-[10px] text-[#D12B1F] text-right font-medium">Highest<br />severity band</span>
        </div>
        <div className="py-2.5 px-3.5 bg-[#FFFFFF] border border-[#DDE2E8] rounded-sm flex items-center justify-between">
          <div>
            <span className="text-xs text-[#C77700] font-medium block">Unverified</span>
            <span className="text-xl lg:text-2xl font-bold text-[#C77700] mt-0.5 block">{unverified}</span>
          </div>
          <span className="text-[10px] text-[#C77700] text-right font-medium">No independent<br />support yet</span>
        </div>
        <div className="py-2.5 px-3.5 bg-[#FFFFFF] border border-[#DDE2E8] rounded-sm flex items-center justify-between">
          <div>
            <span className="text-xs text-[#0F8F47] font-medium block">Corroborated or confirmed</span>
            <span className="text-xl lg:text-2xl font-bold text-[#0F8F47] mt-0.5 block">{solid}</span>
          </div>
          <span className="text-[10px] text-[#0F8F47] text-right font-medium">Backed by independent<br />sources</span>
        </div>
      </div>

      <IncidentTable
        incidents={incidents}
        onSelectIncident={handleRowClick}
        selectedIncidentId={selectedIncident?.id}
        loading={loading}
        emptyHint={
          feedCount > 0 && onShowFeed ? (
            <button onClick={onShowFeed} className="px-3 py-1.5 border border-[#DDE2E8] bg-[#FFFFFF] hover:bg-[#F3F5F8] text-xs font-semibold">
              Show {feedCount} incident{feedCount === 1 ? '' : 's'} detected only by the TomTom feed
            </button>
          ) : null
        }
      />

    </div>
  );
};
