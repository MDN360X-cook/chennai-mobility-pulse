import React, { useState } from 'react';
import { Bell, RefreshCw, ChevronDown } from 'lucide-react';
import { NavigationPage } from './Sidebar';
import { Incident } from '../../types/mobility';
import { Connection, getReviewer, setReviewer } from '../../api/LiveData';
import { ago } from '../../api/adapter';

interface HeaderProps {
  currentPage: NavigationPage;
  incidents: Incident[];
  connection: Connection;
  lastUpdate: Date | null;
  showFeed: boolean;
  onToggleFeed: () => void;
  onlyYouTube: boolean;
  onToggleYouTube: () => void;
  feedCount: number;
  onNavigateToIncident?: (incidentId: string) => void;
  onRefreshData?: () => void;
}

// Pages with their own heading do not repeat it in the top bar. The two full-screen maps have no heading, so they get one here.
const MAP_TITLES: Partial<Record<NavigationPage, string>> = {
  map: 'Live map',
  heat3d: '3D density map',
};

const CONNECTION_STYLE: Record<Connection, string> = {
  live: 'text-[#2E7D4F]',
  connecting: 'text-[#BF7A0A]',
  reconnecting: 'text-[#B3261E]',
};

export const Header: React.FC<HeaderProps> = ({
  currentPage,
  incidents,
  connection,
  lastUpdate,
  showFeed,
  onToggleFeed,
  onlyYouTube,
  onToggleYouTube,
  feedCount,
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

  // Alerts = the highest-priority incidents that people reported, not the TomTom-only ones
  const alerts = incidents
    .filter((i) => !i.feedOnly && (i.severity === 'CRITICAL' || i.severity === 'HIGH') && i.verificationStatus !== 'REJECTED')
    .slice(0, 5);

  const mapTitle = MAP_TITLES[currentPage];
  const status = connection === 'live' ? 'Live' : connection === 'connecting' ? 'Connecting' : 'Reconnecting';

  const toggle = (on: boolean) =>
    `px-2.5 py-1.5 border text-xs font-medium transition-colors ${
      on ? 'bg-[#1C1F24] text-white border-[#1C1F24]' : 'bg-[#FFFFFF] text-[#1C1F24] border-[#D8D3C7] hover:bg-[#F6F3EC]'
    }`;

  return (
    <header className="h-12 bg-[#FFFFFF] border-b border-[#D8D3C7] px-5 flex items-center justify-between gap-6 shrink-0 z-20 select-none">
      <div className="flex items-baseline gap-4 min-w-0 text-xs text-[#666257]">
        {mapTitle && (
          <span className="text-base font-semibold text-[#1C1F24]" style={{ fontFamily: 'var(--font-serif)' }}>
            {mapTitle}
          </span>
        )}
        <span>Greater Chennai</span>
        <span className={`font-medium ${CONNECTION_STYLE[connection]}`}>
          {status}
          {lastUpdate ? `, updated ${ago(lastUpdate.toISOString())}` : ''}
        </span>
      </div>

      <div className="flex items-center gap-2 shrink-0">
        <button
          onClick={onToggleFeed}
          title="Incidents detected only by the TomTom traffic feed (nobody has reported them). Hidden by default so people's reports stand out."
          className={toggle(showFeed)}
        >
          TomTom-only <span className="font-semibold">{feedCount}</span>
        </button>
        <button onClick={onToggleYouTube} title="Show only incidents that have a YouTube report" className={toggle(onlyYouTube)}>
          YouTube only
        </button>

        <button
          onClick={handleManualRefresh}
          title="Reload from the server"
          aria-label="Reload data"
          className="p-1.5 border border-[#D8D3C7] bg-[#FFFFFF] text-[#666257] hover:text-[#1C1F24] hover:bg-[#F6F3EC] transition-colors"
        >
          <RefreshCw className={`w-4 h-4 ${isRefreshing ? 'animate-spin' : ''}`} />
        </button>

        <div className="relative">
          <button
            onClick={() => {
              setShowNotifications(!showNotifications);
              setShowUserMenu(false);
            }}
            aria-label="Priority alerts"
            className="relative p-1.5 border border-[#D8D3C7] bg-[#FFFFFF] text-[#666257] hover:text-[#1C1F24] hover:bg-[#F6F3EC] transition-colors"
          >
            <Bell className="w-4 h-4" />
            {alerts.length > 0 && (
              <span className="absolute -top-1.5 -right-1.5 min-w-[16px] h-4 px-1 bg-[#B3261E] text-white text-[10px] font-semibold flex items-center justify-center">
                {alerts.length}
              </span>
            )}
          </button>

          {showNotifications && (
            <div className="absolute right-0 mt-2 w-80 bg-[#FFFFFF] border border-[#D8D3C7] shadow-lg py-2 z-50 text-xs">
              <div className="px-3 py-2 border-b border-[#D8D3C7] font-semibold text-[#1C1F24]">High or critical, reported by people</div>
              <div className="divide-y divide-[#D8D3C7] max-h-72 overflow-y-auto">
                {alerts.length === 0 && <p className="p-3 text-[#666257]">Nothing high-priority right now.</p>}
                {alerts.map((a) => (
                  <div
                    key={a.id}
                    onClick={() => {
                      onNavigateToIncident?.(a.id);
                      setShowNotifications(false);
                    }}
                    className="p-3 hover:bg-[#F6F3EC] cursor-pointer transition-colors"
                  >
                    <div className="flex items-center justify-between mb-1">
                      <span className={`font-semibold ${a.severity === 'CRITICAL' ? 'text-[#B3261E]' : 'text-[#BF7A0A]'}`}>{a.severity}</span>
                      <span className="text-[#666257]">
                        {a.locality}, {ago(a.lastSeenAt)}
                      </span>
                    </div>
                    <p className="text-[#1C1F24] leading-snug">{a.title}</p>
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
            className="flex items-center gap-1.5 px-2.5 py-1.5 border border-[#D8D3C7] bg-[#FFFFFF] hover:bg-[#F6F3EC] text-[#1C1F24] text-xs font-medium transition-colors"
          >
            <span>{reviewer || 'Set reviewer name'}</span>
            <ChevronDown className="w-3.5 h-3.5 text-[#666257]" />
          </button>

          {showUserMenu && (
            <div className="absolute right-0 mt-2 w-64 bg-[#FFFFFF] border border-[#D8D3C7] shadow-lg p-3 z-50 text-xs space-y-2">
              <label className="block font-semibold text-[#1C1F24]">Reviewer name</label>
              <input
                value={reviewer}
                onChange={(e) => setReviewerState(e.target.value)}
                onBlur={() => setReviewer(reviewer)}
                placeholder="Your name"
                className="w-full px-2.5 py-1.5 border border-[#D8D3C7] text-xs outline-none focus:border-[#1C1F24]"
              />
              <p className="text-[#666257] leading-snug">Saved with each confirm, reject or resolve. A typed name, not a login.</p>
            </div>
          )}
        </div>
      </div>
    </header>
  );
};
