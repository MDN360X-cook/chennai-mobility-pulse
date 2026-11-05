import React, { useState, useMemo } from 'react';
import { Incident } from '../../types/mobility';
import { DataLabelBadge } from '../ui/DataLabelBadge';
import {
  Search,
  ArrowUpDown,
  ChevronLeft,
  ChevronRight,
} from 'lucide-react';
import { VERIFICATION_LABEL, VERIFICATION_STYLE } from '../../api/adapter';

interface IncidentTableProps {
  incidents: Incident[];
  onSelectIncident: (incident: Incident) => void;
  selectedIncidentId?: string;
}

type SortField = 'priorityScore' | 'firstDetected' | 'relatedReportCount';

export const IncidentTable: React.FC<IncidentTableProps> = ({
  incidents,
  onSelectIncident,
  selectedIncidentId,
}) => {
  const [searchTerm, setSearchTerm] = useState('');
  const [categoryFilter, setCategoryFilter] = useState<string>('ALL');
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

      const matchCategory = categoryFilter === 'ALL' || item.category === categoryFilter;
      const matchSeverity = severityFilter === 'ALL' || item.severity === severityFilter;
      const matchStatus = statusFilter === 'ALL' || item.verificationStatus === statusFilter;

      return matchSearch && matchCategory && matchSeverity && matchStatus;
    });
  }, [incidents, searchTerm, categoryFilter, severityFilter, statusFilter]);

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
    <div className="bg-[#FFFFFF] border border-[#DFE6EA] rounded-xl shadow-xs overflow-hidden w-full">
      {/* Compact One-Row Toolbar: Search & Filters */}
      <div className="p-3 lg:p-3.5 border-b border-[#DFE6EA] flex flex-wrap items-center justify-between gap-2.5">
        {/* Search */}
        <div className="relative flex-1 min-w-[220px] max-w-sm">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-3.5 h-3.5 text-[#61758A]" />
          <input
            type="text"
            value={searchTerm}
            onChange={(e) => {
              setSearchTerm(e.target.value);
              setCurrentPage(1);
            }}
            placeholder="Search by ID, road, or area..."
            className="w-full pl-9 pr-3 py-1.5 bg-[#F5F7F8] border border-[#DFE6EA] rounded-lg text-xs md:text-sm text-[#183247] placeholder-[#61758A] focus:outline-none focus:border-[#21627F] focus:bg-[#FFFFFF] transition-colors"
          />
        </div>

        {/* Dropdown Filters */}
        <div className="flex items-center gap-2 flex-wrap text-xs md:text-sm">
          <select
            value={categoryFilter}
            onChange={(e) => {
              setCategoryFilter(e.target.value);
              setCurrentPage(1);
            }}
            className="px-2.5 py-1.5 bg-[#F5F7F8] border border-[#DFE6EA] rounded-lg text-xs text-[#183247] focus:outline-none focus:border-[#21627F]"
          >
            <option value="ALL">All categories</option>
            <option value="Traffic Congestion">Traffic congestion</option>
            <option value="Waterlogging & Drainage">Waterlogging & drainage</option>
            <option value="Potholes & Road Damage">Road damage</option>
            <option value="Road Closures & Diversions">Road closures</option>
            <option value="Accidents & Hazards">Accidents & hazards</option>
            <option value="Public Transport Disruptions">Public transport</option>
          </select>

          <select
            value={severityFilter}
            onChange={(e) => {
              setSeverityFilter(e.target.value);
              setCurrentPage(1);
            }}
            className="px-2.5 py-1.5 bg-[#F5F7F8] border border-[#DFE6EA] rounded-lg text-xs text-[#183247] focus:outline-none focus:border-[#21627F]"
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
            className="px-2.5 py-1.5 bg-[#F5F7F8] border border-[#DFE6EA] rounded-lg text-xs text-[#183247] focus:outline-none focus:border-[#21627F]"
          >
            <option value="ALL">All statuses</option>
            <option value="AGENCY_CONFIRMED">Agency confirmed</option>
            <option value="CORROBORATED">Corroborated</option>
            <option value="UNVERIFIED">Unverified</option>
            <option value="CONFLICTING">Conflicting</option>
          </select>

          {(searchTerm || categoryFilter !== 'ALL' || severityFilter !== 'ALL' || statusFilter !== 'ALL') && (
            <button
              onClick={() => {
                setSearchTerm('');
                setCategoryFilter('ALL');
                setSeverityFilter('ALL');
                setStatusFilter('ALL');
                setCurrentPage(1);
              }}
              className="text-xs text-[#21627F] hover:underline px-2 py-1 font-semibold"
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
            <tr className="bg-[#F5F7F8] text-[#61758A] border-b border-[#DFE6EA] text-xs font-semibold uppercase tracking-wider select-none">
              <th className="py-2.5 px-4">Incident ID</th>
              <th className="py-2.5 px-4">Issue</th>
              <th className="py-2.5 px-4">Location</th>
              <th
                onClick={() => handleSort('firstDetected')}
                className="py-2.5 px-4 cursor-pointer hover:text-[#183247]"
              >
                <div className="flex items-center gap-1">
                  <span>Detected</span>
                  <ArrowUpDown className="w-3 h-3" />
                </div>
              </th>
              <th
                onClick={() => handleSort('relatedReportCount')}
                className="py-2.5 px-4 cursor-pointer hover:text-[#183247] text-right"
              >
                <div className="flex items-center justify-end gap-1">
                  <span>Reports</span>
                  <ArrowUpDown className="w-3 h-3" />
                </div>
              </th>
              <th
                onClick={() => handleSort('priorityScore')}
                className="py-2.5 px-4 cursor-pointer hover:text-[#183247] text-right"
              >
                <div className="flex items-center justify-end gap-1">
                  <span>Priority</span>
                  <ArrowUpDown className="w-3 h-3" />
                </div>
              </th>
              <th className="py-2.5 px-4">Status</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#DFE6EA]">
            {paginatedData.length > 0 ? (
              paginatedData.map((item) => {
                const isSelected = selectedIncidentId === item.id;
                const isCritical = item.severity === 'CRITICAL';

                return (
                  <tr
                    key={item.id}
                    onClick={() => onSelectIncident(item)}
                    className={`cursor-pointer transition-colors group ${
                      isSelected ? 'bg-[#EDF2F5]' : 'hover:bg-[#F5F7F8]'
                    }`}
                  >
                    {/* ID */}
                    <td className="py-3 px-4 font-mono text-xs font-semibold text-[#21627F] whitespace-nowrap">
                      {item.id}
                    </td>

                    {/* Issue */}
                    <td className="py-3 px-4 max-w-sm">
                      <div className="font-semibold text-sm text-[#183247] group-hover:text-[#21627F] transition-colors truncate">
                        {item.title}
                      </div>
                      <div className="text-xs text-[#61758A] truncate">{item.category}</div>
                    </td>

                    {/* Location */}
                    <td className="py-3 px-4 text-[#183247]">
                      <div className="font-medium text-sm truncate">{item.location}</div>
                      <div className="text-xs text-[#61758A]">{item.locality} · {item.zone}</div>
                    </td>

                    {/* Detected */}
                    <td className="py-3 px-4 text-[#61758A] whitespace-nowrap text-xs">
                      {item.firstDetected}
                    </td>

                    {/* Reports */}
                    <td className="py-3 px-4 text-right font-semibold text-sm text-[#183247]">
                      {item.relatedReportCount}
                    </td>

                    {/* Priority */}
                    <td className="py-3 px-4 text-right whitespace-nowrap">
                      <span
                        className={`text-xs font-bold px-2 py-0.5 rounded ${
                          isCritical
                            ? 'text-[#C94F52] bg-[#C94F52]/10'
                            : item.severity === 'HIGH'
                            ? 'text-[#D99535] bg-[#D99535]/10'
                            : 'text-[#183247] bg-[#EDF2F5]'
                        }`}
                      >
                        {item.priorityScore}
                      </span>
                    </td>

                    {/* Status */}
                    <td className="py-3 px-4 whitespace-nowrap">
                      <div className="flex items-center gap-1.5">
                        <span
                          className={`text-xs font-semibold px-2 py-0.5 rounded ${
                            VERIFICATION_STYLE[item.verificationStatus]
                          }`}
                        >
                          {VERIFICATION_LABEL[item.verificationStatus]}
                        </span>
                        <DataLabelBadge label={item.dataOrigin} size="sm" />
                      </div>
                    </td>
                  </tr>
                );
              })
            ) : (
              <tr>
                <td colSpan={7} className="py-8 text-center text-[#61758A] text-sm">
                  No incidents matched your search or filters.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      {/* Compact Pagination Footer */}
      <div className="p-2.5 lg:p-3 bg-[#F5F7F8] border-t border-[#DFE6EA] flex items-center justify-between text-xs text-[#61758A] select-none">
        <div>
          Showing <strong className="text-[#183247]">{paginatedData.length}</strong> of{' '}
          <strong className="text-[#183247]">{filteredData.length}</strong> incidents
        </div>

        <div className="flex items-center gap-1.5">
          <button
            onClick={() => setCurrentPage((p) => Math.max(p - 1, 1))}
            disabled={currentPage === 1}
            className="p-1 rounded-md bg-[#FFFFFF] border border-[#DFE6EA] disabled:opacity-40 hover:bg-[#EDF2F5] text-[#183247] transition-colors"
          >
            <ChevronLeft className="w-3.5 h-3.5" />
          </button>
          <span className="text-xs text-[#183247] px-2 font-medium">
            Page {currentPage} of {totalPages}
          </span>
          <button
            onClick={() => setCurrentPage((p) => Math.min(p + 1, totalPages))}
            disabled={currentPage === totalPages}
            className="p-1 rounded-md bg-[#FFFFFF] border border-[#DFE6EA] disabled:opacity-40 hover:bg-[#EDF2F5] text-[#183247] transition-colors"
          >
            <ChevronRight className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>
    </div>
  );
};
