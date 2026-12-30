import React from 'react';
import {
  LayoutDashboard,
  Map,
  AlertCircle,
  BarChart2,
  FileText,
  Box,
  ClipboardCheck,
  Database,
  Tags,
  ChevronLeft,
  ChevronRight,
  Table2,
  ShieldCheck,
  ExternalLink,
} from 'lucide-react';

export type NavigationPage =
  | 'overview'
  | 'map'
  | 'heat3d'
  | 'incidents'
  | 'analytics'
  | 'ai'
  | 'commitments'
  | 'sources'
  | 'categories';

interface SidebarProps {
  currentPage: NavigationPage;
  onSelectPage: (page: NavigationPage) => void;
  collapsed: boolean;
  onToggleCollapse: () => void;
  incidentCount?: number;
}

interface NavItem {
  id: NavigationPage;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
  badge?: number | string;
}

const NAV_ITEMS: NavItem[] = [
  { id: 'overview', label: 'Overview', icon: LayoutDashboard },
  { id: 'map', label: 'Live Map', icon: Map },
  { id: 'heat3d', label: '3D Density Map', icon: Box },
  { id: 'incidents', label: 'Incidents', icon: AlertCircle },
  { id: 'analytics', label: 'Analytics', icon: BarChart2 },
  { id: 'ai', label: 'Briefing', icon: FileText },
  { id: 'commitments', label: 'Commitments', icon: ClipboardCheck },
  { id: 'sources', label: 'Sources & Evidence', icon: Database },
  { id: 'categories', label: 'Categories & Keywords', icon: Tags },
];

// Pages of the original dashboard that are still served by the backend (they open in a new tab).
const TOOLS = [
  { href: '/data', label: 'Data tables', icon: Table2 },
  { href: '/review', label: 'Review queue', icon: ShieldCheck },
  { href: '/classic', label: 'Classic map', icon: Map },
];

/** A heartbeat-style line in a square: the product name is "Pulse", so the mark is a pulse. */
const PulseMark: React.FC = () => (
  <span className="flex items-center justify-center w-8 h-8 bg-[#14181F] shrink-0" aria-hidden="true">
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#FFC20E" strokeWidth="2.2" strokeLinecap="square" strokeLinejoin="miter">
      <polyline points="2,13 7,13 9.5,6 13,19 15.5,11 17,13 22,13" />
    </svg>
  </span>
);

export const Sidebar: React.FC<SidebarProps> = ({
  currentPage,
  onSelectPage,
  collapsed,
  onToggleCollapse,
  incidentCount,
}) => {
  return (
    <aside
      className={`relative flex flex-col justify-between shrink-0 bg-[#FFFFFF] border-r border-[#DDE2E8] transition-all duration-200 z-[515] select-none ${
        collapsed ? 'w-16' : 'w-64'
      }`}
    >
      <div>
        {/* Brand: a wordmark and a small pulse line, not a generic icon in a coloured square */}
        <div className="flex items-center justify-between h-16 px-4 border-b border-[#DDE2E8]">
          {!collapsed ? (
            <div className="flex items-center gap-2.5 overflow-hidden">
              <PulseMark />
              <div className="flex flex-col min-w-0 leading-none">
                <span className="text-[10px] uppercase tracking-[0.18em] text-[#5A6472]">Chennai</span>
                <span className="text-[20px] font-semibold text-[#14181F] truncate mt-0.5" style={{ fontFamily: 'var(--font-display)' }}>
                  Mobility Pulse
                </span>
              </div>
            </div>
          ) : (
            <div className="mx-auto">
              <PulseMark />
            </div>
          )}

          <button
            onClick={onToggleCollapse}
            aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            className="p-1.5 text-[#5A6472] hover:text-[#14181F] hover:bg-[#E8ECF1] rounded-sm transition-colors"
          >
            {collapsed ? <ChevronRight className="w-4 h-4" /> : <ChevronLeft className="w-4 h-4" />}
          </button>
        </div>

        {/* Navigation list */}
        <nav className="p-3 space-y-1">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const isActive = currentPage === item.id;
            return (
              <button
                key={item.id}
                onClick={() => onSelectPage(item.id)}
                title={collapsed ? item.label : undefined}
                className={`w-full flex items-center gap-3 px-3 py-2.5 rounded-sm text-left text-sm font-medium transition-colors ${
                  isActive
                    ? 'bg-[#FFF6D1] text-[#14181F] font-semibold shadow-[inset_3px_0_0_#FFC20E]'
                    : 'text-[#5A6472] hover:text-[#14181F] hover:bg-[#F3F5F8]'
                } ${collapsed ? 'justify-center px-0' : ''}`}
              >
                <Icon
                  className={`w-4 h-4 shrink-0 transition-colors ${
                    isActive ? 'text-[#14181F]' : 'text-[#5A6472]'
                  }`}
                />
                {!collapsed && (
                  <div className="flex items-center justify-between flex-1 min-w-0">
                    <span className="truncate">{item.label}</span>
                    {(item.id === 'incidents' ? incidentCount : item.badge) !== undefined && (
                      <span
                        className={`text-xs px-2 py-0.5 rounded-sm font-medium ${
                          isActive
                            ? 'bg-[#FFC20E] text-[#14181F]'
                            : 'bg-[#E8ECF1] text-[#5A6472]'
                        }`}
                      >
                        {item.id === 'incidents' ? incidentCount : item.badge}
                      </span>
                    )}
                  </div>
                )}
              </button>
            );
          })}
        </nav>

        <div className="px-3 pb-3 space-y-1">
          {!collapsed && <span className="px-3 text-[10px] font-semibold uppercase tracking-wider text-[#8693A3]">Tools</span>}
          {TOOLS.map((t) => (
            <a
              key={t.href}
              href={t.href}
              target="_blank"
              rel="noreferrer"
              title={collapsed ? t.label : undefined}
              className={`w-full flex items-center gap-3 px-3 py-2 rounded-sm text-sm font-medium text-[#5A6472] hover:text-[#14181F] hover:bg-[#F3F5F8] transition-colors ${collapsed ? 'justify-center px-0' : ''}`}
            >
              <t.icon className="w-4 h-4 shrink-0" />
              {!collapsed && (
                <span className="flex items-center justify-between flex-1 min-w-0">
                  <span className="truncate">{t.label}</span>
                  <ExternalLink className="w-3 h-3 opacity-60" />
                </span>
              )}
            </a>
          ))}
        </div>
      </div>

      {/* Footer: what this is, without an invented person */}
      <div className="p-3.5 border-t border-[#DDE2E8] bg-[#F3F5F8]/60">
        {!collapsed ? (
          <div className="text-xs text-[#5A6472] leading-snug">
            <span className="font-semibold text-[#14181F] block">Prototype</span>
            Built from public posts. Not an official system. Includes demonstration data.
          </div>
        ) : (
          <div className="flex items-center justify-center w-8 h-8 mx-auto rounded-full bg-[#FFC20E] text-[#14181F] text-[10px] font-bold" title="Prototype, not an official government system">
            P
          </div>
        )}
      </div>
    </aside>
  );
};
