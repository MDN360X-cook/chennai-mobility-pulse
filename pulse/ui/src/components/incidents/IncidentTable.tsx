import React, { useState, useMemo } from 'react';
import { CategoryMark } from '../layout/CategoryBar';
import { Skeleton } from '../ui/Skeleton';
import { Incident } from '../../types/mobility';
import { DataLabelBadge } from '../ui/DataLabelBadge';
import {
  Search,
  ArrowUpDown,
  ChevronLeft,
  ChevronRight,
} from 'lucide-react';
import { useDay } from '../../api/Day';
import { MapsButton } from './Facts';
import { dateRange, VERIFICATION_LABEL, VERIFICATION_STYLE } from '../../api/adapter';

interface IncidentTableProps {
  incidents: Incident[];
  onSelectIncident: (incident: Incident) => void;
  selectedIncidentId?: string;
  /** first load still running: show placeholder rows */
  loading?: boolean;
  /** nothing is active in the chosen categories, before any search */
  nothingToday?: boolean;
  /** shown under "no incidents" when nothing matches, e.g. a button to reveal the feed-only incidents */
  emptyHint?: React.ReactNode;
  /** the filter that switches to the reports outside the main list */
  listFilter?: React.ReactNode;
}

type SortField = 'priorityScore' | 'firstDetected' | 'relatedReportCount';

export const IncidentTable: React.FC<IncidentTableProps> = ({
  incidents,
  onSelectIncident,
  selectedIncidentId,
  loading = false,
  nothingToday = false,
  emptyHint,
  listFilter,
}) => {
  const { isToday, unknown } = useDay();
  const nothingText = unknown() ? `${unknown()}.` : isToday ? 'No reports found today.' : 'No reports found on this date.';
  const [searchTerm, setSearchTerm] = useState('');
  const [severityFilter, setSeverityFilter] = useState<string>('ALL');
  const [statusFilter, setStatusFilter] = useState<string>('ALL');
  const [sortField, setSortField] = useState<SortField>('priorityScore');
  const [sortOrder, setSortOrder] = useState<'asc' | 'desc'>('desc');
  const [currentPage, setCurrentPage] = useState(1);
  const itemsPerPage = 10;

  // Filter
  const filteredData = useMemo(() => {
    return incidents.filter((item) => {
      const matchSearch =
        item.title.toLowerCase().includes(searchTerm.toLowerCase()) ||
        item.location.toLowerCase().includes(searchTerm.toLowerCase()) ||
        item.locality.toLowerCase().includes(searchTerm.toLowerCase()) ||
        item.id.toLowerCase().includes(searchTerm.toLowerCase());

      const matchSeverity = severityFilter === 'ALL' || item.severity === severityFilter;
      const matchStatus = statusFilter === 'ALL' || item.verificationStatus === statusFilter;

      return matchSearch && matchSeverity && matchStatus;
    });
  }, [incidents, searchTerm, severityFilter, statusFilter]);

  // Sort
  const sortedData = useMemo(() => {
    return [...filteredData].sort((a, b) => {
      let valA = a[sortField];
      let valB = b[sortField];

      if (sortField === 'firstDetected') {
        valA = new Date(a.firstDetectedAt).getTime() || 0;
        valB = new Date(b.firstDetectedAt).getTime() || 0;
      }

      if (valA < valB) return sortOrder === 'asc' ? -1 : 1;
      if (valA > valB) return sortOrder === 'asc' ? 1 : -1;
      return 0;
    });
  }, [filteredData, sortField, sortOrder]);

  // Pagination
  const totalPages = Math.ceil(sortedData.length / itemsPerPage) || 1;
  const paginatedData = useMemo(() => {
    const start = (currentPage - 1) * itemsPerPage;
    return sortedData.slice(start, start + itemsPerPage);
  }, [sortedData, currentPage]);

  const handleSort = (field: SortField) => {
    if (sortField === field) {
      setSortOrder(sortOrder === 'asc' ? 'desc' : 'asc');
    } else {
      setSortField(field);
      setSortOrder('desc');
    }
  };

  return (
    <div className="bg-[#FFFFFF] border border-[#DDE2E8] rounded-sm overflow-hidden w-full">
      {/* Compact One-Row Toolbar: Search & Filters */}
      <div className="p-3 lg:p-3.5 border-b border-[#DDE2E8] flex flex-wrap items-center justify-between gap-2.5">
        {/* Search */}
        <div className="relative flex-1 min-w-[220px] max-w-sm">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-3.5 h-3.5 text-[#5A6472]" />
          <input
            type="text"
            value={searchTerm}
            onChange={(e) => {
              setSearchTerm(e.target.value);
              setCurrentPage(1);
            }}
            placeholder="Search by ID, road, or area..."
            className="w-full pl-9 pr-3 py-1.5 bg-[#F3F5F8] border border-[#DDE2E8] rounded-sm text-xs md:text-sm text-[#14181F] placeholder-[#5A6472] focus:outline-none focus:border-[#FFC20E] focus:bg-[#FFFFFF] transition-colors"
          />
        </div>

        {/* Dropdown Filters */}
        <div className="flex items-center gap-2 flex-wrap text-xs md:text-sm">
          {listFilter}
          <select
            value={severityFilter}
            onChange={(e) => {
              setSeverityFilter(e.target.value);
              setCurrentPage(1);
            }}
            className="px-2.5 py-1.5 bg-[#F3F5F8] border border-[#DDE2E8] rounded-sm text-xs text-[#14181F] focus:outline-none focus:border-[#FFC20E]"
          >
            <option value="ALL">All severities</option>
            <option value="CRITICAL">Critical</option>
            <option value="HIGH">High</option>
            <option value="MEDIUM">Medium</option>
            <option value="LOW">Low</option>
          </select>

          <select
            value={statusFilter}
            onChange={(e) => {
              setStatusFilter(e.target.value);
              setCurrentPage(1);
            }}
            className="px-2.5 py-1.5 bg-[#F3F5F8] border border-[#DDE2E8] rounded-sm text-xs text-[#14181F] focus:outline-none focus:border-[#FFC20E]"
          >
            <option value="ALL">All statuses</option>
            <option value="AGENCY_CONFIRMED">Confirmed</option>
            <option value="CORROBORATED">Strong</option>
            <option value="LIKELY">Likely</option>
            <option value="UNVERIFIED">One report</option>
            <option value="PENDING">Not checked yet</option>
            <option value="CONFLICTING">Conflicting</option>
            <option value="OLD_NEWS">Old news</option>
          </select>

          {(searchTerm || severityFilter !== 'ALL' || statusFilter !== 'ALL') && (
            <button
              onClick={() => {
                setSearchTerm('');
                setSeverityFilter('ALL');
                setStatusFilter('ALL');
                setCurrentPage(1);
              }}
              className="text-xs text-[#14181F] hover:underline px-2 py-1 font-semibold"
            >
              Reset
            </button>
          )}
        </div>
      </div>

      {/* Readable Table: 14px font, balanced row height, full horizontal space */}
      <div className="overflow-x-auto">
        <table className="w-full text-left text-sm border-collapse min-w-[850px]">
          <thead>
            <tr className="bg-[#F3F5F8] text-[#5A6472] border-b border-[#DDE2E8] text-xs font-semibold uppercase tracking-wider select-none">
              <th className="py-2.5 px-4">Incident ID</th>
              <th className="py-2.5 px-4">Issue</th>
              <th className="py-2.5 px-4">Location</th>
              <th
                onClick={() => handleSort('firstDetected')}
                className="py-2.5 px-4 cursor-pointer hover:text-[#14181F]"
              >
                <div className="flex items-center gap-1">
                  <span>Detected</span>
                  <ArrowUpDown className="w-3 h-3" />
                </div>
              </th>
              <th
                onClick={() => handleSort('relatedReportCount')}
                className="py-2.5 px-4 cursor-pointer hover:text-[#14181F] text-right"
              >
                <div className="flex items-center justify-end gap-1">
                  <span>Reports</span>
                  <ArrowUpDown className="w-3 h-3" />
                </div>
              </th>
              <th
                onClick={() => handleSort('priorityScore')}
                className="py-2.5 px-4 cursor-pointer hover:text-[#14181F] text-right"
              >
                <div className="flex items-center justify-end gap-1">
                  <span>Priority</span>
                  <ArrowUpDown className="w-3 h-3" />
                </div>
              </th>
              <th className="py-2.5 px-4">Status</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#DDE2E8]">
            {paginatedData.length > 0 ? (
              paginatedData.map((item) => {
                const isSelected = selectedIncidentId === item.id;
                const isCritical = item.severity === 'CRITICAL';

                return (
                  <tr
                    key={item.id}
                    onClick={() => onSelectIncident(item)}
                    onKeyDown={(e) => (e.key === 'Enter' || e.key === ' ') && (e.preventDefault(), onSelectIncident(item))}
                    tabIndex={0}
                    role="button"
                    aria-label={`Open incident ${item.id}: ${item.title}`}
                    className={`cursor-pointer transition-colors group ${
                      isSelected ? 'bg-[#FFF6D1]' : 'hover:bg-[#F3F5F8]'
                    }`}
                  >
                    {/* ID */}
                    <td className="py-3 px-4 font-mono text-xs font-semibold text-[#14181F] whitespace-nowrap">
                      {item.id}
                    </td>

                    {/* Issue */}
                    <td className="py-3 px-4 max-w-[14rem] min-[1440px]:max-w-[19rem]" title={item.title}>
                      <div className="font-semibold text-sm text-[#14181F] group-hover:text-[#14181F] transition-colors truncate">
                        {item.title}
                      </div>
                      <div className="text-xs text-[#5A6472] truncate"><CategoryMark sub={item.sub ?? item.categoryRaw} main={item.main} />{[item.notice?.nature === 'notice' && 'Official notice', item.category, item.kind === 'service_issue' && 'Service complaint', item.feedOnly && 'Railway record via RailRadar', item.longDistance && 'Long-distance train', dateRange(item.startDate, item.endDate)].filter(Boolean).join(' · ')}</div>
                    </td>

                    {/* Location */}
                    <td className="py-3 px-4 text-[#14181F] max-w-[12rem] min-[1440px]:max-w-[14rem]" title={item.location}>
                      <div className="font-medium text-sm truncate">{item.location}</div>
                      <div className="text-xs text-[#5A6472]">{item.zone}</div>
                      <MapsButton facts={item.facts} className="text-xs" />
                    </td>

                    {/* Detected */}
                    <td className="py-3 px-4 text-[#5A6472] whitespace-nowrap text-xs">
                      {item.firstDetected}
                      {item.latestReport !== item.firstDetected && <div>latest {item.latestReport}</div>}
                      {item.dayNote && <div className="text-[#14181F]">{item.dayNote.split(" · ").map((x) => <span key={x} className="block">{x}</span>)}
                        {item.daySource && <a href={item.daySource.url} target="_blank" rel="noreferrer" onClick={(e) => e.stopPropagation()} className="underline">{item.daySource.name}</a>}</div>}
                    </td>

                    {/* Reports */}
                    <td className="py-3 px-4 text-right font-semibold text-sm text-[#14181F]">
                      {item.relatedReportCount}
                    </td>

                    {/* Priority */}
                    <td className="py-3 px-4 text-right whitespace-nowrap">
                      <span title={item.severityWhy}
                        className={`text-xs font-bold px-2 py-0.5 rounded-sm ${
                          isCritical
                            ? 'text-[#D12B1F] bg-[#D12B1F]/10'
                            : item.severity === 'HIGH'
                            ? 'text-[#C77700] bg-[#C77700]/10'
                            : 'text-[#14181F] bg-[#E8ECF1]'
                        }`}
                      >
                        {item.priorityScore}
                      </span>
                    </td>

                    {/* Status */}
                    <td className="py-3 px-4 whitespace-nowrap">
                      <div className="flex items-center gap-1.5">
                        <span
                          className={`text-xs font-semibold px-2 py-0.5 rounded-sm ${
                            VERIFICATION_STYLE[item.verificationStatus]
                          }`}
                        >
                          {VERIFICATION_LABEL[item.verificationStatus]}
                        </span>
                        <DataLabelBadge label={item.dataOrigin} size="sm" />
                      </div>
                      {item.reviewStatus === 'pending' && <span className="block mt-1 text-[11px] text-[#5A6472]">Not checked by staff</span>}
                    </td>
                  </tr>
                );
              })
            ) : (
              loading ? (
                [0, 1, 2, 3, 4].map((i) => (
                  <tr key={i}>
                    <td colSpan={7} className="py-4 px-4">
                      <Skeleton className="h-4 w-full" />
                    </td>
                  </tr>
                ))
              ) : (
                <tr>
                  <td colSpan={7} className="py-10 text-center text-[#5A6472] text-sm">
                    <p className="font-semibold text-[#14181F]">{nothingToday ? nothingText : 'No incidents to show.'}</p>
                    {!nothingToday && <p className="mt-1">Nothing matches the search and filters.</p>}
                    {emptyHint && <div className="mt-3">{emptyHint}</div>}
                  </td>
                </tr>
              )
            )}
          </tbody>
        </table>
      </div>

      {/* Compact Pagination Footer */}
      <div className="p-2.5 lg:p-3 bg-[#F3F5F8] border-t border-[#DDE2E8] flex items-center justify-between text-xs text-[#5A6472] select-none">
        <div>
          Showing <strong className="text-[#14181F]">{paginatedData.length}</strong> of{' '}
          <strong className="text-[#14181F]">{filteredData.length}</strong> incidents
        </div>

        <div className="flex items-center gap-1.5">
          <button
            onClick={() => setCurrentPage((p) => Math.max(p - 1, 1))}
            disabled={currentPage === 1}
            className="p-1 rounded-sm bg-[#FFFFFF] border border-[#DDE2E8] disabled:opacity-40 hover:bg-[#E8ECF1] text-[#14181F] transition-colors"
          >
            <ChevronLeft className="w-3.5 h-3.5" />
          </button>
          <span className="text-xs text-[#14181F] px-2 font-medium">
            Page {currentPage} of {totalPages}
          </span>
          <button
            onClick={() => setCurrentPage((p) => Math.min(p + 1, totalPages))}
            disabled={currentPage === totalPages}
            className="p-1 rounded-sm bg-[#FFFFFF] border border-[#DDE2E8] disabled:opacity-40 hover:bg-[#E8ECF1] text-[#14181F] transition-colors"
          >
            <ChevronRight className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>
    </div>
  );
};
