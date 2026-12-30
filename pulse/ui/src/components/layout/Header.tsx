import React, { useState } from 'react';
import { Bell, RefreshCw, ChevronDown } from 'lucide-react';
import { NavigationPage } from './Sidebar';
import { Incident } from '../../types/mobility';
import { Connection, getReviewer, setReviewer, useLive } from '../../api/LiveData';
import { useLiveTraffic } from '../../api/LiveTraffic';
import { ago, clock } from '../../api/adapter';
import { useDay } from '../../api/Day';
import { SyncButton } from './SyncButton';

interface HeaderProps {
  currentPage: NavigationPage;
  incidents: Incident[];
  connection: Connection;
  lastFetch: string | null;
  onlyYouTube: boolean;
  onToggleYouTube: () => void;
  onNavigateToIncident?: (incidentId: string) => void;
  onRefreshData?: () => void;
}

// Pages with their own heading do not repeat it in the top bar. The two full-screen maps have no heading, so they get one here.
const MAP_TITLES: Partial<Record<NavigationPage, string>> = {
  map: 'Live map',
  heat3d: '3D density map',
};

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
  onlyYouTube,
  onToggleYouTube,
  onNavigateToIncident,
  onRefreshData,
}) => {
  const [showNotifications, setShowNotifications] = useState(false);
  const [showUserMenu, setShowUserMenu] = useState(false);
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [reviewer, setReviewerState] = useState(getReviewer());

  const handleManualRefresh = () => {
    setIsRefreshing(true);
    onRefreshData?.();
    setTimeout(() => setIsRefreshing(false), 600);
  };

  // Alerts = the highest-priority incidents that people reported, not the ones known only from a railway record
  const alerts = incidents
    .filter((i) => !i.feedOnly && (i.severity === 'CRITICAL' || i.severity === 'HIGH') && i.verificationStatus !== 'REJECTED')
    .slice(0, 5);

  const traffic = useLiveTraffic();
  const { isToday } = useDay();
  const mapTitle = MAP_TITLES[currentPage];
  const { snapshotAt, loaded } = useLive();
  const status =
    connection === 'live' ? 'Connected' : connection === 'connecting' ? 'Connecting' : connection === 'snapshot' ? 'Demo snapshot, read-only' : 'Reconnecting';
  const snapshotWhen = snapshotAt ? new Date(snapshotAt).toLocaleString('en-IN', { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' }) : '';

  const toggle = (on: boolean) =>
    `px-2.5 py-1.5 border text-xs font-medium transition-colors ${
      on ? 'bg-[#FFC20E] text-[#14181F] border-[#FFC20E]' : 'bg-[#FFFFFF] text-[#14181F] border-[#DDE2E8] hover:bg-[#F3F5F8]'
    }`;

  return (
    <header className="min-h-[51px] bg-[#FFFFFF] border-t-[3px] border-t-[#FFC20E] border-b border-[#DDE2E8] px-3 sm:px-5 py-1.5 lg:py-0 flex flex-wrap items-center justify-between gap-x-6 gap-y-1.5 shrink-0 relative z-[510] select-none">
      <div className="flex flex-wrap items-baseline gap-x-4 gap-y-0.5 min-w-0 text-xs text-[#5A6472]">
        {mapTitle && (
          <span className="text-base font-semibold text-[#14181F]" style={{ fontFamily: 'var(--font-display)' }}>
            {mapTitle}
          </span>
        )}
        <span>Chennai Metropolitan Area</span>
        <span className={`font-medium ${CONNECTION_STYLE[connection]}`}>
          {status}
          {connection === 'snapshot' && snapshotWhen ? `, taken ${snapshotWhen}` : ''}
        </span>
        {connection !== 'snapshot' && loaded && (
          <span title="When a source last answered. The connection state beside it only says whether this page can reach the server.">
            {lastFetch ? `Last fetched ${clock(lastFetch)}` : 'Not fetched yet'}
          </span>
        )}
      </div>

      <div className="flex flex-wrap items-center gap-2">
        {connection !== 'snapshot' && (
          <button
            onClick={traffic.toggle}
            disabled={!isToday}
            aria-pressed={traffic.on}
            title={isToday ? 'Live traffic from TomTom, not recorded. Shown on the maps, read again every 15 minutes, and never counted.' : 'Live traffic is never recorded, so a past date has none.'}
            className={`${toggle(traffic.on)} disabled:opacity-40`}
          >
            Live traffic
          </button>
        )}
        <button onClick={onToggleYouTube} aria-pressed={onlyYouTube} title="Show only incidents that have a YouTube report" className={toggle(onlyYouTube)}>
          YouTube only
        </button>

        <button
          onClick={handleManualRefresh}
          title="Reload from the server"
          aria-label="Reload data"
          className="p-1.5 border border-[#DDE2E8] bg-[#FFFFFF] text-[#5A6472] hover:text-[#14181F] hover:bg-[#F3F5F8] transition-colors"
        >
          <RefreshCw className={`w-4 h-4 ${isRefreshing ? 'animate-spin' : ''}`} />
        </button>
        {connection !== 'snapshot' && <SyncButton onDone={() => onRefreshData?.()} />}

        <div className="relative">
          <button
            onClick={() => {
              setShowNotifications(!showNotifications);
              setShowUserMenu(false);
            }}
            aria-label="Priority alerts"
            className="relative p-1.5 border border-[#DDE2E8] bg-[#FFFFFF] text-[#5A6472] hover:text-[#14181F] hover:bg-[#F3F5F8] transition-colors"
          >
            <Bell className="w-4 h-4" />
            {alerts.length > 0 && (
              <span className="absolute -top-1.5 -right-1.5 min-w-[16px] h-4 px-1 bg-[#D12B1F] text-white text-[10px] font-semibold flex items-center justify-center">
                {alerts.length}
              </span>
            )}
          </button>

          {showNotifications && (
            <div className="absolute right-0 mt-2 w-72 sm:w-80 bg-[#FFFFFF] border border-[#DDE2E8] shadow-lg py-2 z-50 text-xs">
              <div className="px-3 py-2 border-b border-[#DDE2E8] font-semibold text-[#14181F]">High or critical, reported by people</div>
              <div className="divide-y divide-[#DDE2E8] max-h-72 overflow-y-auto">
                {alerts.length === 0 && <p className="p-3 text-[#5A6472]">{isToday ? 'Nothing high-priority right now.' : 'Nothing high-priority on this date.'}</p>}
                {alerts.map((a) => (
                  <div
                    key={a.id}
                    onClick={() => {
                      onNavigateToIncident?.(a.id);
                      setShowNotifications(false);
                    }}
                    className="p-3 hover:bg-[#F3F5F8] cursor-pointer transition-colors"
                  >
                    <div className="flex items-center justify-between mb-1">
                      <span className={`font-semibold ${a.severity === 'CRITICAL' ? 'text-[#D12B1F]' : 'text-[#C77700]'}`}>{a.severity}</span>
                      <span className="text-[#5A6472]">
                        {a.locality}, {ago(a.lastSeenAt)}
                      </span>
                    </div>
                    <p className="text-[#14181F] leading-snug">{a.title}</p>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>

        <div className="relative">
          <button
            onClick={() => {
              setShowUserMenu(!showUserMenu);
              setShowNotifications(false);
            }}
            className="flex items-center gap-1.5 px-2.5 py-1.5 border border-[#DDE2E8] bg-[#FFFFFF] hover:bg-[#F3F5F8] text-[#14181F] text-xs font-medium transition-colors"
          >
            <span>{reviewer || 'Set reviewer name'}</span>
            <ChevronDown className="w-3.5 h-3.5 text-[#5A6472]" />
          </button>

          {showUserMenu && (
            <div className="absolute right-0 mt-2 w-64 bg-[#FFFFFF] border border-[#DDE2E8] shadow-lg p-3 z-50 text-xs space-y-2">
              <label className="block font-semibold text-[#14181F]">Reviewer name</label>
              <input
                value={reviewer}
                onChange={(e) => setReviewerState(e.target.value)}
                onBlur={() => setReviewer(reviewer)}
                placeholder="Your name"
                className="w-full px-2.5 py-1.5 border border-[#DDE2E8] text-xs outline-none focus:border-[#FFC20E]"
              />
              <p className="text-[#5A6472] leading-snug">Saved with each confirm, reject or resolve. A typed name, not a login.</p>
            </div>
          )}
        </div>
      </div>
    </header>
  );
};
