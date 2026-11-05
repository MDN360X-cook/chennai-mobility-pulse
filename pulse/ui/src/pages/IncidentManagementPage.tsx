import React, { useState } from 'react';
import { Incident } from '../types/mobility';
import { IncidentTable } from '../components/incidents/IncidentTable';
import { IncidentDetailDrawer } from '../components/incidents/IncidentDetailDrawer';
import { Plus, FileDown, Send } from 'lucide-react';
import { sendTestReport, useLive } from '../api/LiveData';
import { VERIFICATION_LABEL } from '../api/adapter';

interface IncidentManagementPageProps {
  incidents: Incident[];
  selectedIncident: Incident | null;
  onSelectIncident: (incident: Incident) => void;
  onSelectRelatedIncident?: (id: string) => void;
}

export const IncidentManagementPage: React.FC<IncidentManagementPageProps> = ({
  incidents,
  selectedIncident,
  onSelectIncident,
  onSelectRelatedIncident,
}) => {
  const live = useLive();
  const [drawerOpen, setDrawerOpen] = useState(false);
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
    setDrawerOpen(true);
  };

  const submitReport = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!reportText.trim()) return;
    setReportMsg('Sending…');
    const ok = await sendTestReport(reportText.trim(), simulatedAgency);
    setReportMsg(ok ? 'Sent. It goes through the same pipeline as every other post and appears within a minute if it passes the checks.' : 'Could not send the report.');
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
      <div className="flex flex-wrap items-center justify-between gap-3 pb-3 border-b border-[#D8D3C7]">
        <div>
          <h1 className="text-xl lg:text-2xl font-bold tracking-tight text-[#1C1F24]">Incident Management</h1>
          <p className="text-xs md:text-sm text-[#666257]">
            Investigate each incident, see which claims are verified and by whom, and record a reviewer decision.
          </p>
        </div>

        <div className="flex items-center gap-2">
          <button
            onClick={exportCsv}
            className="px-3 py-1.5 rounded-sm border border-[#D8D3C7] bg-[#FFFFFF] hover:bg-[#F6F3EC] text-xs font-semibold text-[#1C1F24] flex items-center gap-1.5 transition-colors"
          >
            <FileDown className="w-3.5 h-3.5 text-[#666257]" />
            <span>Export CSV</span>
          </button>
          <button
            onClick={() => setShowReport((v) => !v)}
            className="px-3.5 py-1.5 rounded-sm bg-[#1C1F24] hover:bg-[#000000] text-xs font-semibold text-white flex items-center gap-1.5 transition-colors"
          >
            <Plus className="w-3.5 h-3.5" />
            <span>Add test report</span>
          </button>
        </div>
      </div>

      {showReport && (
        <form onSubmit={submitReport} className="p-3.5 bg-[#FFFFFF] border border-[#D8D3C7] rounded-sm space-y-2">
          <label className="text-xs font-semibold text-[#1C1F24] block">
            Type a report as a citizen would (English, Tamil or Tanglish)
          </label>
          <div className="flex flex-wrap items-center gap-2">
            <input
              value={reportText}
              onChange={(e) => setReportText(e.target.value)}
              placeholder='e.g. "Guindy la semma traffic, accident near Kathipara"'
              className="flex-1 min-w-[260px] px-3 py-2 border border-[#D8D3C7] rounded-sm text-sm outline-none focus:border-[#1C1F24]"
            />
            <label
              className="flex items-center gap-1.5 text-xs text-[#666257]"
              title="Demo only: sends the text as an agency advisory tagged [SIMULATED]. Real agency feeds need authorised access."
            >
              <input type="checkbox" checked={simulatedAgency} onChange={(e) => setSimulatedAgency(e.target.checked)} />
              agency (simulated)
            </label>
            <button className="px-3.5 py-2 rounded-sm bg-[#1C1F24] text-white text-xs font-semibold flex items-center gap-1.5">
              <Send className="w-3.5 h-3.5" /> Send
            </button>
          </div>
          {reportMsg && <p className="text-xs text-[#666257]">{reportMsg}</p>}
        </form>
      )}

      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <div className="py-2.5 px-3.5 bg-[#FFFFFF] border border-[#D8D3C7] rounded-sm flex items-center justify-between">
          <div>
            <span className="text-xs text-[#666257] font-medium block">Incidents shown</span>
            <span className="text-xl lg:text-2xl font-bold text-[#1C1F24] mt-0.5 block">{total}</span>
          </div>
          <span className="text-[10px] text-[#666257] text-right">Duplicate posts<br />merged into one</span>
        </div>
        <div className="py-2.5 px-3.5 bg-[#FFFFFF] border border-[#D8D3C7] rounded-sm flex items-center justify-between">
          <div>
            <span className="text-xs text-[#B3261E] font-medium block">Critical</span>
            <span className="text-xl lg:text-2xl font-bold text-[#B3261E] mt-0.5 block">{critical}</span>
          </div>
          <span className="text-[10px] text-[#B3261E] text-right font-medium">Highest<br />severity band</span>
        </div>
        <div className="py-2.5 px-3.5 bg-[#FFFFFF] border border-[#D8D3C7] rounded-sm flex items-center justify-between">
          <div>
            <span className="text-xs text-[#BF7A0A] font-medium block">Unverified</span>
            <span className="text-xl lg:text-2xl font-bold text-[#BF7A0A] mt-0.5 block">{unverified}</span>
          </div>
          <span className="text-[10px] text-[#BF7A0A] text-right font-medium">No independent<br />support yet</span>
        </div>
        <div className="py-2.5 px-3.5 bg-[#FFFFFF] border border-[#D8D3C7] rounded-sm flex items-center justify-between">
          <div>
            <span className="text-xs text-[#2E7D4F] font-medium block">Corroborated or confirmed</span>
            <span className="text-xl lg:text-2xl font-bold text-[#2E7D4F] mt-0.5 block">{solid}</span>
          </div>
          <span className="text-[10px] text-[#2E7D4F] text-right font-medium">Backed by independent<br />sources</span>
        </div>
      </div>

      <IncidentTable incidents={incidents} onSelectIncident={handleRowClick} selectedIncidentId={selectedIncident?.id} />

      {drawerOpen && selectedIncident && (
        <IncidentDetailDrawer
          incident={selectedIncident}
          onClose={() => setDrawerOpen(false)}
          onSelectRelatedIncident={(id) => {
            const rel = incidents.find((i) => i.id === id);
            if (rel) onSelectIncident(rel);
            onSelectRelatedIncident?.(id);
          }}
          onChanged={live.refresh}
        />
      )}
    </div>
  );
};
