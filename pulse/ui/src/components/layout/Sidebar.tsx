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
  ChevronLeft,
  ChevronRight,
  Compass,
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
  | 'sources';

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
];

// Pages of the original dashboard that are still served by the backend (they open in a new tab).
const TOOLS = [
  { href: '/data', label: 'Data tables', icon: Table2 },
  { href: '/review', label: 'Review queue', icon: ShieldCheck },
  { href: '/classic', label: 'Classic map', icon: Map },
];

export const Sidebar: React.FC<SidebarProps> = ({
  currentPage,
  onSelectPage,
  collapsed,
  onToggleCollapse,
  incidentCount,
}) => {
  return (
    <aside
      className={`relative flex flex-col justify-between shrink-0 bg-[#FFFFFF] border-r border-[#DFE6EA] transition-all duration-200 z-30 select-none ${
        collapsed ? 'w-16' : 'w-64'
      }`}
    >
      <div>
        {/* Brand Header */}
        <div className="flex items-center justify-between h-16 px-4 border-b border-[#DFE6EA]">
          {!collapsed ? (
            <div className="flex items-center gap-3 overflow-hidden">
              <div className="flex items-center justify-center w-8 h-8 rounded-lg bg-[#21627F] text-white shrink-0 shadow-sm">
                <Compass className="w-4 h-4 text-white" />
              </div>
              <div className="flex flex-col min-w-0">
                <span className="text-[15px] font-bold tracking-tight text-[#183247] truncate">
                  Chennai Mobility
                </span>
                <span className="text-xs text-[#61758A] truncate font-medium">
                  Civic Intelligence Workspace
                </span>
              </div>
            </div>
          ) : (
            <div className="mx-auto flex items-center justify-center w-8 h-8 rounded-lg bg-[#21627F] text-white shadow-sm">
              <Compass className="w-4 h-4 text-white" />
            </div>
          )}

          <button
            onClick={onToggleCollapse}
            aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            className="p-1.5 text-[#61758A] hover:text-[#183247] hover:bg-[#EDF2F5] rounded-md transition-colors"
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
                className={`w-full flex items-center gap-3 px-3 py-2.5 rounded-md text-left text-sm font-medium transition-colors ${
                  isActive
                    ? 'bg-[#EDF2F5] text-[#21627F] font-semibold'
                    : 'text-[#61758A] hover:text-[#183247] hover:bg-[#F5F7F8]'
                } ${collapsed ? 'justify-center px-0' : ''}`}
              >
                <Icon
                  className={`w-4 h-4 shrink-0 transition-colors ${
                    isActive ? 'text-[#21627F]' : 'text-[#61758A]'
                  }`}
                />
                {!collapsed && (
                  <div className="flex items-center justify-between flex-1 min-w-0">
                    <span className="truncate">{item.label}</span>
                    {(item.id === 'incidents' ? incidentCount : item.badge) !== undefined && (
                      <span
                        className={`text-xs px-2 py-0.5 rounded-md font-medium ${
                          isActive
                            ? 'bg-[#21627F]/10 text-[#21627F]'
                            : 'bg-[#EDF2F5] text-[#61758A]'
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
          {!collapsed && <span className="px-3 text-[10px] font-semibold uppercase tracking-wider text-[#8497A8]">Tools</span>}
          {TOOLS.map((t) => (
            <a
              key={t.href}
              href={t.href}
              target="_blank"
              rel="noreferrer"
              title={collapsed ? t.label : undefined}
              className={`w-full flex items-center gap-3 px-3 py-2 rounded-md text-sm font-medium text-[#61758A] hover:text-[#183247] hover:bg-[#F5F7F8] transition-colors ${collapsed ? 'justify-center px-0' : ''}`}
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
      <div className="p-3.5 border-t border-[#DFE6EA] bg-[#F5F7F8]/60">
        {!collapsed ? (
          <div className="text-xs text-[#61758A] leading-snug">
            <span className="font-semibold text-[#183247] block">Prototype</span>
            Built from public posts. Not an official government system.
          </div>
        ) : (
          <div className="flex items-center justify-center w-8 h-8 mx-auto rounded-full bg-[#21627F]/10 text-[#21627F] text-[10px] font-bold" title="Prototype, not an official government system">
            P
          </div>
        )}
      </div>
    </aside>
  );
};
