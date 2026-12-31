import React, { useState } from 'react';
import { Bell } from 'lucide-react';
import { NavigationPage, PulseMark } from './Sidebar';
import { DateBar } from './DateBar';
import { Incident } from '../../types/mobility';
import { Connection, useLive } from '../../api/LiveData';
import { useLiveTraffic } from '../../api/LiveTraffic';
import { ago, clock } from '../../api/adapter';
import { useDay } from '../../api/Day';
import { SyncButton } from './SyncButton';
import { SeverityBadge } from '../ui/SeverityBadge';

interface HeaderProps {
  currentPage: NavigationPage;
  incidents: Incident[];
  connection: Connection;
  lastFetch: string | null;
  onNavigateToIncident?: (incidentId: string) => void;
  onRefreshData?: () => void;
}

const CONNECTION_STYLE: Record<Connection, string> = {
  live: 'text-[#0F8F47]',
  connecting: 'text-[#C77700]',
  reconnecting: 'text-[#D12B1F]',
  snapshot: 'text-[#C77700]',
};

export const Header: React.FC<HeaderProps> = ({
  currentPage,
  incidents,
  connection,
  lastFetch,
  onNavigateToIncident,
  onRefreshData,
}) => {
  const [showNotifications, setShowNotifications] = useState(false);

  // Alerts = the highest-priority incidents that people reported, not the ones known only from a railway record
  const alerts = incidents
    .filter((i) => !i.feedOnly && (i.severity === 'CRITICAL' || i.severity === 'HIGH') && i.verificationStatus !== 'REJECTED')
    .slice(0, 5);

  const traffic = useLiveTraffic();
  const { isToday } = useDay();
  const { snapshotAt, loaded, demoData } = useLive();
  const status = connection === 'live' ? 'Connected' : connection === 'connecting' ? 'Connecting' : connection === 'snapshot' ? 'Read-only demo' : 'Reconnecting';
  const snapshotWhen = snapshotAt ? new Date(snapshotAt).toLocaleString('en-IN', { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' }) : '';

  return (
    <header className="px-4 lg:px-6 pt-3 pb-2.5 flex flex-wrap items-center gap-2 shrink-0 relative z-[510] select-none text-xs">
      <span className="md:hidden"><PulseMark size={34} /></span>
      <DateBar>
        <span className={`inline-flex items-center gap-1.5 font-semibold shrink-0 ${CONNECTION_STYLE[connection]}`}
          title={connection === 'snapshot' ? `Taken ${snapshotWhen}` : loaded ? (lastFetch ? `Last fetched ${clock(lastFetch)}` : 'Not fetched yet') : undefined}>
          <span className="w-1.5 h-1.5 rounded-full bg-current" aria-hidden="true" /> {status}
        </span>
        {demoData && (
          <span className="shrink-0 px-2 py-0.5 rounded-full bg-[#FFF1D6] text-[#7A4A00] font-semibold"
            title="Demo history is loaded. Trends and recurring-problem figures include clearly marked synthetic data (incidents whose summary starts with [DEMO]).">
            Includes sample data
          </span>
        )}
      </DateBar>

      <div className="flex items-center gap-2 order-2 ml-auto">
        {connection !== 'snapshot' && (
          <button
            onClick={traffic.toggle}
            disabled={!isToday}
            aria-pressed={traffic.on}
            title={isToday ? 'Live traffic from TomTom, not recorded. Shown on the maps, read again every 15 minutes, and never counted.' : 'Live traffic is never recorded, so a past date has none.'}
            className={`h-9 px-3.5 rounded-full font-semibold soft transition-colors disabled:opacity-40 ${currentPage === 'map' ? '' : 'hidden md:block'} ${traffic.on ? 'bg-[#14181F] text-white' : 'bg-[#FFFFFF] text-[#14181F] hover:bg-[#F5F5F7]'}`}
          >
            Live traffic
          </button>
        )}
        {connection !== 'snapshot' && <SyncButton onDone={() => onRefreshData?.()} />}

      <div className="relative">
        <button
          onClick={() => {
            setShowNotifications(!showNotifications);
          }}
          aria-label="Priority alerts"
          className="relative flex items-center justify-center w-9 h-9 rounded-full bg-[#FFFFFF] soft text-[#14181F] hover:bg-[#F5F5F7] transition-colors"
        >
          <Bell className="w-4 h-4" />
          {alerts.length > 0 && (
            <span className="absolute -top-1.5 -right-1.5 min-w-[16px] h-4 px-1 rounded-full bg-[#D12B1F] text-white text-[11px] font-semibold flex items-center justify-center">
              {alerts.length}
            </span>
          )}
        </button>

        {showNotifications && (
          <div className="absolute right-0 mt-2 w-72 sm:w-80 card shadow-lg py-2 z-50 text-xs">
            <div className="px-3 py-2 border-b border-[#EBEBF0] font-semibold text-[#14181F]">High or critical, reported by people</div>
            <div className="divide-y divide-[#EBEBF0] max-h-72 overflow-y-auto">
              {alerts.length === 0 && <p className="p-3 text-[#5A6472]">{isToday ? 'Nothing high-priority right now.' : 'Nothing high-priority on this date.'}</p>}
              {alerts.map((a) => (
                <button
                  key={a.id}
                  onClick={() => {
                    onNavigateToIncident?.(a.id);
                    setShowNotifications(false);
                  }}
                  className="block w-full text-left p-3 hover:bg-[#F5F5F7] cursor-pointer transition-colors"
                >
                  <div className="flex items-center justify-between mb-1">
                    <SeverityBadge severity={a.severity} />
                    <span className="text-[#5A6472]">
                      {a.locality}, {ago(a.lastSeenAt)}
                    </span>
                  </div>
                  <p className="text-[#14181F] leading-snug">{a.title}</p>
                </button>
              ))}
            </div>
          </div>
        )}
      </div>
      </div>
    </header>
  );
};
