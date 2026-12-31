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
  initialSearch?: string;
  onlyYouTube: boolean;
  onToggleYouTube: () => void;
}

export const IncidentManagementPage: React.FC<IncidentManagementPageProps> = ({
  all,
  incidents: listed,
  selectedIncident,
  onSelectIncident,
  onOpen,
  onOpenOther,
  loading = false,
  initialSearch,
  onlyYouTube,
  onToggleYouTube,
}) => {
  const [showReport, setShowReport] = useState(false);
  const { date } = useDay();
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
      <div className="flex flex-wrap items-center justify-between gap-3 pb-3 border-b border-[#EBEBF0]">
        <div>
          <h1 className="text-xl lg:text-2xl font-bold tracking-tight text-[#14181F]">Incidents</h1>
          <p className="text-xs md:text-sm text-[#5A6472]">
            Select a row to see the evidence and record a decision.
          </p>
        </div>

        <div className="flex items-center gap-2">
          <button
            onClick={exportCsv}
            className="px-3 py-1.5 rounded-sm border border-[#EBEBF0] bg-[#FFFFFF] hover:bg-[#F5F5F7] text-xs font-semibold text-[#14181F] flex items-center gap-1.5 transition-colors"
          >
            <FileDown className="w-3.5 h-3.5 text-[#5A6472]" />
            <span>Export CSV</span>
          </button>
          <button
            onClick={() => setShowReport((v) => !v)}
            className="px-3.5 py-1.5 rounded-sm brand hover:opacity-90 text-xs font-semibold text-white flex items-center gap-1.5 transition-colors"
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
              className={`px-3 py-1.5 rounded-sm border text-xs font-semibold text-[#14181F] ${nature === n ? 'bg-[#14181F] border-[#14181F] !text-white' : 'bg-[#FFFFFF] border-[#EBEBF0] hover:bg-[#F5F5F7]'}`}>
              {label} ({many(n)})
            </button>
          ))}
        </div>
      )}

      {!view && <IncidentTable
        listFilter={
          <>
            <button onClick={onToggleYouTube} aria-pressed={onlyYouTube} title="Show only incidents that have a YouTube report"
              className={`px-2.5 py-1.5 border rounded-sm text-xs font-medium ${onlyYouTube ? 'bg-[#14181F] border-[#14181F] !text-white' : 'bg-[#F5F5F7] border-[#EBEBF0]'} text-[#14181F]`}>
              YouTube only
            </button>
            {filter}
          </>
        }
        incidents={incidents}
        onSelectIncident={handleRowClick}
        selectedIncidentId={selectedIncident?.id}
        loading={loading}
        initialSearch={initialSearch}
        nothingToday={!incidents.length && !onlyYouTube}
        emptyHint={<SourcesRead />}
      />}
      {!view && nature !== 'problem' && <OfficialNotices onOpen={onOpenOther} />}
      <MoreReports view={view} items={more.items} loading={more.loading} failed={more.failed} filter={view ? filter : undefined} onOpen={(id) => { window.location.hash = `#/incident/${id}`; }} />

    </div>
  );
};
