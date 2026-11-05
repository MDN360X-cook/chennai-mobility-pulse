import React, { useState, useEffect } from 'react';
import { Bell, MapPin, RefreshCw, ChevronDown, Radio, Youtube, UserCheck } from 'lucide-react';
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

const PAGE_TITLES: Record<NavigationPage, { title: string; subtitle: string }> = {
  overview: { title: 'Chennai at a glance', subtitle: 'Current mobility situation, built from public posts and live traffic feeds.' },
  map: { title: 'Live Map', subtitle: 'Where incidents are right now.' },
  heat3d: { title: '3D Density Map', subtitle: 'Where problems concentrate, as columns over the city.' },
  incidents: { title: 'Incident Investigation', subtitle: 'Multi-source incidents, claim-level verification and status tracking.' },
  analytics: { title: 'Mobility Analytics', subtitle: 'Incident volume, locality comparison and issue mix from collected data.' },
  ai: { title: 'Chennai Mobility Briefing', subtitle: 'Emerging and recurring problems identified from available evidence.' },
  commitments: { title: 'Official Commitments', subtitle: 'Not connected yet: no official announcements feed is available.' },
  sources: { title: 'Sources & Evidence Registry', subtitle: 'What each source actually delivered, and what became an incident.' },
};

const CONNECTION_STYLE: Record<Connection, string> = {
  live: 'text-[#278B7A]',
  connecting: 'text-[#D99535]',
  reconnecting: 'text-[#C94F52]',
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
  const [now, setNow] = useState(new Date());
  const [showNotifications, setShowNotifications] = useState(false);
  const [showUserMenu, setShowUserMenu] = useState(false);
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [reviewer, setReviewerState] = useState(getReviewer());

  useEffect(() => {
    const t = setInterval(() => setNow(new Date()), 1000);
    return () => clearInterval(t);
  }, []);

  const handleManualRefresh = () => {
    setIsRefreshing(true);
    onRefreshData?.();
    setTimeout(() => setIsRefreshing(false), 600);
  };

  // Alerts = the highest-priority incidents that people reported, not the TomTom-only ones
  const alerts = incidents
    .filter((i) => !i.feedOnly && (i.severity === 'CRITICAL' || i.severity === 'HIGH') && i.verificationStatus !== 'REJECTED')
    .slice(0, 5);

  const meta = PAGE_TITLES[currentPage];
  const dateStr = now.toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'Asia/Kolkata' });
  const timeStr = now.toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit', hour12: true, timeZone: 'Asia/Kolkata' });

  const chip = (on: boolean) =>
    `flex items-center gap-1.5 px-2.5 py-1.5 rounded-md border text-xs font-medium transition-colors ${
      on ? 'bg-[#21627F] text-white border-[#21627F]' : 'bg-[#FFFFFF] text-[#61758A] border-[#DFE6EA] hover:bg-[#F5F7F8]'
    }`;

  return (
    <header className="h-16 bg-[#FFFFFF] border-b border-[#DFE6EA] px-6 flex items-center justify-between gap-6 shrink-0 z-20 select-none">
      <div className="flex items-center gap-4 min-w-0">
        <div className="flex flex-col min-w-0">
          <h1 className="text-base font-bold text-[#183247] tracking-tight">{meta.title}</h1>
          <span className="text-xs text-[#61758A] truncate">{meta.subtitle}</span>
        </div>
        <div className="hidden xl:flex items-center gap-1.5 px-3 py-1 rounded-md bg-[#EDF2F5] text-xs font-medium text-[#61758A] shrink-0 border border-[#DFE6EA]">
          <MapPin className="w-3.5 h-3.5 text-[#21627F] shrink-0" />
          <span className="text-[#183247]">Greater Chennai</span>
        </div>
      </div>

      <div className="flex items-center gap-2.5 shrink-0">
        <button
          onClick={onToggleFeed}
          title="Incidents detected only by the TomTom traffic feed (nobody has reported them). Hidden so people's reports stand out."
          className={chip(showFeed)}
        >
          <Radio className="w-3.5 h-3.5" />
          <span className="hidden lg:inline">TomTom-only</span>
          <span className="font-semibold">{feedCount}</span>
        </button>
        <button onClick={onToggleYouTube} title="Show only incidents that have a YouTube report" className={chip(onlyYouTube)}>
          <Youtube className="w-3.5 h-3.5" />
          <span className="hidden lg:inline">YouTube only</span>
        </button>

        <div className="hidden md:flex flex-col items-end text-right mx-1">
          <span className="text-xs font-semibold text-[#183247]">
            {dateStr}, {timeStr} IST
          </span>
          <span className={`text-xs font-medium ${CONNECTION_STYLE[connection]}`}>
            {connection === 'live' ? 'Live' : connection === 'connecting' ? 'Connecting…' : 'Reconnecting…'}
            {lastUpdate ? ` · updated ${ago(lastUpdate.toISOString())}` : ''}
          </span>
        </div>

        <button
          onClick={handleManualRefresh}
          title="Reload from the server"
          aria-label="Reload data"
          className="p-2 rounded-md border border-[#DFE6EA] bg-[#FFFFFF] text-[#61758A] hover:text-[#183247] hover:bg-[#F5F7F8] transition-colors"
        >
          <RefreshCw className={`w-4 h-4 ${isRefreshing ? 'animate-spin text-[#21627F]' : ''}`} />
        </button>

        <div className="relative">
          <button
            onClick={() => {
              setShowNotifications(!showNotifications);
              setShowUserMenu(false);
            }}
            aria-label="Priority alerts"
            className="relative p-2 rounded-md border border-[#DFE6EA] bg-[#FFFFFF] text-[#61758A] hover:text-[#183247] hover:bg-[#F5F7F8] transition-colors"
          >
            <Bell className="w-4 h-4" />
            {alerts.length > 0 && <span className="absolute top-1.5 right-1.5 w-2 h-2 rounded-full bg-[#C94F52]" />}
          </button>

          {showNotifications && (
            <div className="absolute right-0 mt-2 w-80 bg-[#FFFFFF] border border-[#DFE6EA] rounded-lg shadow-lg py-2 z-50 text-xs">
              <div className="px-3 py-2 border-b border-[#DFE6EA] font-semibold text-[#183247]">
                Priority alerts ({alerts.length})
                <span className="block font-normal text-[#61758A]">High or critical incidents that people reported</span>
              </div>
              <div className="divide-y divide-[#DFE6EA] max-h-72 overflow-y-auto">
                {alerts.length === 0 && <p className="p-3 text-[#61758A]">Nothing high-priority right now.</p>}
                {alerts.map((a) => (
                  <div
                    key={a.id}
                    onClick={() => {
                      onNavigateToIncident?.(a.id);
                      setShowNotifications(false);
                    }}
                    className="p-3 hover:bg-[#F5F7F8] cursor-pointer transition-colors"
                  >
                    <div className="flex items-center justify-between mb-1">
                      <span className={`font-bold ${a.severity === 'CRITICAL' ? 'text-[#C94F52]' : 'text-[#D99535]'}`}>{a.severity}</span>
                      <span className="text-[#61758A]">
                        {a.locality} · {ago(a.lastSeenAt)}
                      </span>
                    </div>
                    <p className="text-[#183247] leading-snug">{a.title}</p>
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
            className="flex items-center gap-2 px-3 py-1.5 rounded-md border border-[#DFE6EA] bg-[#FFFFFF] hover:bg-[#F5F7F8] text-[#183247] text-xs transition-colors"
          >
            <UserCheck className="w-4 h-4 text-[#21627F]" />
            <span className="hidden sm:inline font-semibold">{reviewer || 'Set reviewer name'}</span>
            <ChevronDown className="w-3.5 h-3.5 text-[#61758A]" />
          </button>

          {showUserMenu && (
            <div className="absolute right-0 mt-2 w-64 bg-[#FFFFFF] border border-[#DFE6EA] rounded-lg shadow-lg p-3 z-50 text-xs space-y-2">
              <label className="block font-semibold text-[#183247]">Reviewer name</label>
              <input
                value={reviewer}
                onChange={(e) => setReviewerState(e.target.value)}
                onBlur={() => setReviewer(reviewer)}
                placeholder="e.g. your name"
                className="w-full px-2.5 py-1.5 border border-[#DFE6EA] rounded-md text-xs outline-none focus:border-[#21627F]"
              />
              <p className="text-[#61758A] leading-snug">
                Recorded with every confirm, reject or resolve you do in the incident panel. This is a typed name, not a login.
              </p>
            </div>
          )}
        </div>
      </div>
    </header>
  );
};
