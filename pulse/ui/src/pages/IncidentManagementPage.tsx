import React, { useMemo, useState } from 'react';
import { Incident } from '../types/mobility';
import { IncidentTable } from '../components/incidents/IncidentTable';
import { ReportProblem } from '../components/incidents/ReportProblem';
import { SourcesRead } from '../components/incidents/SourcesRead';
import { Plus, FileDown } from 'lucide-react';
import { OfficialNotices } from '../components/incidents/OfficialNotices';
import { ListFilter, ListView, MoreReports, useMoreReports } from '../components/incidents/MoreReports';
import { NOWHERE } from '../api/Categories';
import { isSolid, VERIFICATION_LABEL } from '../api/adapter';
import { useDay } from '../api/Day';

interface IncidentManagementPageProps {
  /** before the category filter */
  all: Incident[];
  incidents: Incident[];
  selectedIncident: Incident | null;
  onSelectIncident: (incident: Incident) => void;
  /** opens the incident panel (the address changes to #/incident/<id>) */
  onOpen: (incident: Incident) => void;
  onOpenOther: (id: string, date: string) => void;
  loading?: boolean;
}

export const IncidentManagementPage: React.FC<IncidentManagementPageProps> = ({
  all,
  incidents: listed,
  selectedIncident,
  onSelectIncident,
  onOpen,
  onOpenOther,
  loading = false,
}) => {
  const [showReport, setShowReport] = useState(false);
  const { date, isToday, unknown } = useDay();
  const [view, setView] = useState<ListView>('');
  const more = useMoreReports();
  // a problem that fits no category waits under "More reports" until somebody files it
  const everything = useMemo(() => listed.filter((i) => i.sub !== NOWHERE), [listed]);
  // planned by somebody, or a problem that was reported. Each has its own numbers; "All" is both
  const [nature, setNature] = useState<'' | 'problem' | 'notice'>('');
  const is = (i: Incident, n: string) => !n || (i.notice?.nature === 'notice') === (n === 'notice');
  const incidents = useMemo(() => everything.filter((i) => is(i, nature)), [everything, nature]);
  const many = (n: string) => everything.filter((i) => is(i, n) && !(i.feedOnly && i.longDistance)).length;
  const filter = <ListFilter value={view} onChange={setView} main={incidents.length} items={more.items} states={more.states} />;

  // railway records of long-distance trains can be listed, but are never counted
  const counted = incidents.filter((i) => !(i.feedOnly && i.longDistance));
  const total = counted.length;
  const complaints = counted.filter((i) => i.kind === 'service_issue').length;
  const critical = counted.filter((i) => i.severity === 'CRITICAL').length;
  const unverified = counted.filter((i) => i.verificationStatus === 'UNVERIFIED').length;
  const solid = counted.filter((i) => isSolid(i.verificationStatus)).length;

  // nothing was read for this date, so nothing can be counted
  const shown = (n: number) => (!total && unknown() ? '–' : n);

  const handleRowClick = (incident: Incident) => {
    onSelectIncident(incident);
    onOpen(incident);
  };

  const save = (name: string, headers: string[], rows: unknown[][]) => {
    const q = (v: unknown) => `"${String(v ?? '').replace(/^(?=[=+\-@\t\r])/, "'").replace(/"/g, '""')}"`;       // a spreadsheet must not run a post as a formula
    const blob = new Blob(['\ufeff' + [headers.join(','), ...rows.map((r) => r.map(q).join(','))].join('\n')], { type: 'text/csv;charset=utf-8' });
    const link = document.createElement('a');
    link.href = URL.createObjectURL(blob);
    link.download = name;
    link.click();
    URL.revokeObjectURL(link.href);
  };

  const exportMore = () =>
    save(`chennai_more_reports_${date}.csv`, ['Label', 'Why', 'SubcategoryID', 'PlaceInPost', 'Text', 'Source', 'Link', 'Posted', 'Collected', 'Language', 'Hashtags', 'TaggedAgencies', 'PhotoOrVideo', 'PlaceTag', 'Shares', 'Replies', 'SameWords'],
      more.items.filter((x) => view === 'ALL' || x.state === view).map((x) => [x.state, x.why, x.sub_category, x.place_said, x.text, x.platform, x.url, x.posted_at, x.collected_at, x.language,
        x.meta.hashtags.join(' '), x.meta.agencies.join('; '), x.meta.media, x.meta.place_tag, x.meta.reposts, x.meta.replies, x.copies]));

  const exportCsv = () => {
    if (view) return exportMore();
    const headers = ['ID', 'Title', 'Category', 'MainCategoryID', 'SubcategoryID', 'Severity', 'Place', 'FirstDetected', 'Priority', 'ConfidencePercent', 'Verification', 'Reports', 'Status', 'DataOrigin', 'Kind', 'Scope', 'Route', 'From', 'To', 'StartDate', 'EndDate', 'RailwayRecordOnly', 'LongDistance', 'RecordDate', 'DayState', 'DayNumber', 'Nature', 'OrderedBy'];
    const rows = incidents.map((inc) => [
      inc.id, inc.title, inc.category, inc.main, inc.sub, inc.severity, inc.locality, inc.firstDetectedAt, inc.priorityScore, inc.confidenceScore,
      VERIFICATION_LABEL[inc.verificationStatus], inc.relatedReportCount, inc.statusLabel, inc.dataOrigin,
      inc.kind === 'service_issue' ? 'Service complaint' : 'Incident', inc.scope, inc.routeNo, inc.fromStop, inc.toStop, inc.startDate, inc.endDate, inc.feedOnly ? 'yes' : 'no', inc.longDistance ? 'yes' : 'no', date, inc.dayState, inc.dayNo, inc.notice?.label, inc.notice?.ordered_by,
    ]);
    save(`chennai_incidents_${date}.csv`, headers, rows);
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

      {!view && (
        <div className="flex flex-wrap gap-2" role="group" aria-label="Problems or notices">
          {([['', 'All'], ['problem', 'Reported problems'], ['notice', 'Official notices']] as const).map(([n, label]) => (
            <button key={n} onClick={() => setNature(n)} aria-pressed={nature === n}
              className={`px-3 py-1.5 rounded-sm border text-xs font-semibold text-[#14181F] ${nature === n ? 'bg-[#FFC20E] border-[#FFC20E]' : 'bg-[#FFFFFF] border-[#DDE2E8] hover:bg-[#F3F5F8]'}`}>
              {label} ({many(n)})
            </button>
          ))}
        </div>
      )}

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
            <span className="text-xs text-[#C77700] font-medium block">One report</span>
            <span className="text-xl lg:text-2xl font-bold text-[#C77700] mt-0.5 block">{shown(unverified)}</span>
          </div>
          <span className="text-[10px] text-[#C77700] text-right font-medium">No other source<br />yet</span>
        </div>
        <div className="py-2.5 px-3.5 bg-[#FFFFFF] border border-[#DDE2E8] rounded-sm flex items-center justify-between">
          <div>
            <span className="text-xs text-[#0F8F47] font-medium block">Likely, strong or confirmed</span>
            <span className="text-xl lg:text-2xl font-bold text-[#0F8F47] mt-0.5 block">{shown(solid)}</span>
          </div>
          <span className="text-[10px] text-[#0F8F47] text-right font-medium">Backed by<br />other sources</span>
        </div>
      </div>

      
      {!view && <IncidentTable
        listFilter={filter}
        incidents={incidents}
        onSelectIncident={handleRowClick}
        selectedIncidentId={selectedIncident?.id}
        loading={loading}
        nothingToday={!incidents.length}
        emptyHint={<SourcesRead />}
      />}
      {!view && nature !== 'problem' && <OfficialNotices onOpen={onOpenOther} />}
      <MoreReports view={view} items={more.items} loading={more.loading} failed={more.failed} filter={view ? filter : undefined} onOpen={(id) => { window.location.hash = `#/incident/${id}`; }} />

    </div>
  );
};
