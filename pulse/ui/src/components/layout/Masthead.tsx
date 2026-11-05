import React, { useState } from 'react';
import { Bell, RefreshCw, ChevronDown } from 'lucide-react';
import { NAV, TOOLS, NavigationPage } from './nav';
import { Incident } from '../../types/mobility';
import { Connection, getReviewer, setReviewer } from '../../api/LiveData';
import { ago } from '../../api/adapter';

interface MastheadProps {
  currentPage: NavigationPage;
  onSelectPage: (page: NavigationPage) => void;
  incidents: Incident[];
  incidentCount: number;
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

const CONNECTION_STYLE: Record<Connection, string> = {
  live: 'text-[#0F8F47]',
  connecting: 'text-[#C77700]',
  reconnecting: 'text-[#D12B1F]',
};

/** A heartbeat line in a black square: the product name is "Pulse", so the mark is a pulse. */
const PulseMark: React.FC = () => (
  <span className="flex items-center justify-center w-11 h-11 bg-[#14181F] shrink-0" aria-hidden="true">
    <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="#FFC20E" strokeWidth="2.2" strokeLinecap="square" strokeLinejoin="miter">
      <polyline points="2,13 7,13 9.5,6 13,19 15.5,11 17,13 22,13" />
    </svg>
  </span>
);

const dateline = () =>
  new Date().toLocaleDateString('en-IN', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric', timeZone: 'Asia/Kolkata' });

/**
 * The top of every page, laid out like a newspaper masthead: a thin line of status and controls, then the name, then plain text
 * navigation sitting on a thick rule. It replaces the usual sidebar-plus-icons layout.
 */
export const Masthead: React.FC<MastheadProps> = ({
  currentPage,
  onSelectPage,
  incidents,
  incidentCount,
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

  const refresh = () => {
    setIsRefreshing(true);
    onRefreshData?.();
    setTimeout(() => setIsRefreshing(false), 600);
  };

  // Alerts = the highest-priority incidents that people reported, not the TomTom-only ones
  const alerts = incidents
    .filter((i) => !i.feedOnly && (i.severity === 'CRITICAL' || i.severity === 'HIGH') && i.verificationStatus !== 'REJECTED')
    .slice(0, 5);

  const status = connection === 'live' ? 'Live' : connection === 'connecting' ? 'Connecting' : 'Reconnecting';
  const toggle = (on: boolean) =>
    `px-2 py-1 text-xs font-medium border transition-colors ${on ? 'bg-[#14181F] text-white border-[#14181F]' : 'bg-white text-[#14181F] border-[#DDE2E8] hover:border-[#14181F]'}`;

  return (
    <div className="masthead shrink-0 bg-white">
      {/* status and controls */}
      <div className="px-6 h-9 flex items-center justify-between gap-4 text-xs text-[#5A6472] border-b border-[#E3E8EE]">
        <div className="flex items-center gap-4 min-w-0 whitespace-nowrap overflow-hidden">
          <span>{dateline()}</span>
          <span className="hidden md:inline">Greater Chennai</span>
          <span className={`font-medium ${CONNECTION_STYLE[connection]}`}>
            {status}
            {lastUpdate ? `, updated ${ago(lastUpdate.toISOString())}` : ''}
          </span>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          <button
            onClick={onToggleFeed}
            aria-pressed={showFeed}
            title="Feed-only incidents are detected by the TomTom traffic feed and nobody has reported them. They are hidden by default so reports from people stand out."
            className={toggle(showFeed)}
          >
            {showFeed ? 'Hide' : 'Show'} feed-only <span className="font-semibold">{feedCount}</span>
          </button>
          <button onClick={onToggleYouTube} aria-pressed={onlyYouTube} title="Show only incidents that have a YouTube report" className={toggle(onlyYouTube)}>
            YouTube only
          </button>

          <button onClick={refresh} title="Reload from the server" aria-label="Reload data" className="p-1 text-[#5A6472] hover:text-[#14181F]">
            <RefreshCw className={`w-4 h-4 ${isRefreshing ? 'animate-spin' : ''}`} />
          </button>

          <div className="relative">
            <button
              onClick={() => {
                setShowNotifications(!showNotifications);
                setShowUserMenu(false);
              }}
              aria-label="Priority alerts"
              className="relative p-1 text-[#5A6472] hover:text-[#14181F]"
            >
              <Bell className="w-4 h-4" />
              {alerts.length > 0 && (
                <span className="absolute -top-1 -right-1.5 min-w-[15px] h-[15px] px-1 bg-[#D12B1F] text-white text-[10px] font-semibold flex items-center justify-center">
                  {alerts.length}
                </span>
              )}
            </button>
            {showNotifications && (
              <div className="absolute right-0 mt-2 w-80 bg-white border border-[#14181F] shadow-lg py-2 z-50 text-xs">
                <div className="px-3 py-2 border-b border-[#DDE2E8] font-semibold text-[#14181F]">High or critical, reported by people</div>
                <div className="divide-y divide-[#E3E8EE] max-h-72 overflow-y-auto">
                  {alerts.length === 0 && <p className="p-3 text-[#5A6472]">Nothing high-priority right now.</p>}
                  {alerts.map((a) => (
                    <div
                      key={a.id}
                      onClick={() => {
                        onNavigateToIncident?.(a.id);
                        setShowNotifications(false);
                      }}
                      className="p-3 hover:bg-[#F7F8FA] cursor-pointer"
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
              className="flex items-center gap-1 px-2 py-1 text-xs font-medium text-[#14181F] hover:underline"
            >
              {reviewer || 'Set reviewer name'}
              <ChevronDown className="w-3.5 h-3.5 text-[#5A6472]" />
            </button>
            {showUserMenu && (
              <div className="absolute right-0 mt-2 w-64 bg-white border border-[#14181F] shadow-lg p-3 z-50 text-xs space-y-2">
                <label className="block font-semibold text-[#14181F]">Reviewer name</label>
                <input
                  value={reviewer}
                  onChange={(e) => setReviewerState(e.target.value)}
                  onBlur={() => setReviewer(reviewer)}
                  placeholder="Your name"
                  className="w-full px-2.5 py-1.5 border border-[#DDE2E8] text-xs outline-none focus:border-[#14181F]"
                />
                <p className="text-[#5A6472] leading-snug">Saved with each confirm, reject or resolve. A typed name, not a login.</p>
              </div>
            )}
          </div>
        </div>
      </div>

      {/* name and navigation, sitting on a thick rule */}
      <div className="px-6 pt-5 flex items-end justify-between gap-8 border-b-[3px] border-[#14181F]">
        <div className="flex items-center gap-3 pb-3 shrink-0">
          <PulseMark />
          <div className="leading-none">
            <span className="block text-[10px] uppercase tracking-[0.22em] text-[#5A6472]">Chennai</span>
            <span className="block text-[30px] font-semibold text-[#14181F] mt-1" style={{ fontFamily: 'var(--font-serif)' }}>
              Mobility Pulse
            </span>
          </div>
        </div>

        <nav className="flex items-end gap-6 overflow-x-auto min-w-0" aria-label="Pages">
          {NAV.map((item) => {
            const active = currentPage === item.id;
            return (
              <button
                key={item.id}
                onClick={() => onSelectPage(item.id)}
                aria-current={active ? 'page' : undefined}
                className={`whitespace-nowrap pb-3 -mb-[3px] border-b-[4px] text-[15px] transition-colors ${
                  active ? 'border-[#FFC20E] font-semibold text-[#14181F]' : 'border-transparent text-[#5A6472] hover:text-[#14181F]'
                }`}
              >
                {item.label}
                {item.id === 'incidents' && incidentCount > 0 && <sup className="ml-1 text-[10px] font-semibold text-[#14181F]">{incidentCount}</sup>}
              </button>
            );
          })}
        </nav>

        <div className="hidden xl:flex items-center gap-4 pb-3 text-xs text-[#5A6472] shrink-0">
          {TOOLS.map((t) => (
            <a key={t.href} href={t.href} target="_blank" rel="noreferrer" className="hover:text-[#14181F] underline decoration-[#C9D0D9] underline-offset-4">
              {t.label} ↗
            </a>
          ))}
        </div>
      </div>
    </div>
  );
};
