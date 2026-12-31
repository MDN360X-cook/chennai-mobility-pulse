import React, { useEffect, useRef, useState } from 'react';
import { House, Waves, Map, AlertCircle, BarChart2, FileText, ClipboardCheck, Database, Tags, ChevronDown, Table2, ShieldCheck, ExternalLink, Pin, PinOff, Wrench, X } from 'lucide-react';
import { getReviewer, setReviewer } from '../../api/LiveData';

export type NavigationPage =
  | 'overview'
  | 'city'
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
  incidentCount?: number;
  /** wide screens: the menu stays open beside the page. Otherwise it is a strip of icons that opens over the page under the mouse */
  pinned?: boolean;
  /** left out where there is no room to keep the menu open */
  onTogglePin?: () => void;
  /** phone: the menu lies over the page and has a close button */
  drawer?: boolean;
  onClose?: () => void;
}

interface NavItem {
  id: NavigationPage;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
}

const NAV_ITEMS: NavItem[] = [
  { id: 'overview', label: 'Home', icon: House },
  { id: 'city', label: 'City view', icon: Waves },
  { id: 'map', label: 'Live Map', icon: Map },
  { id: 'incidents', label: 'Incidents', icon: AlertCircle },
  { id: 'analytics', label: 'Analytics', icon: BarChart2 },
  { id: 'ai', label: 'Briefing', icon: FileText },
  { id: 'commitments', label: 'Commitments', icon: ClipboardCheck },
];

// For the people who run the dashboard, not for reading it.
const STAFF_ITEMS: NavItem[] = [
  { id: 'sources', label: 'Sources & Evidence', icon: Database },
  { id: 'categories', label: 'Categories & Keywords', icon: Tags },
];
// Pages of the original dashboard that are still served by the backend (they open in a new tab).
const TOOLS = [
  { href: '/data', label: 'Data tables', icon: Table2 },
  { href: '/review', label: 'Review queue', icon: ShieldCheck },
];

/** A heartbeat-style line in a square: the product name is "Pulse", so the mark is a pulse. */
export const PulseMark: React.FC<{ size?: number }> = ({ size = 36 }) => (
  <span className="brand flex items-center justify-center rounded-[11px] shrink-0" style={{ width: size, height: size }} aria-hidden="true">
    <svg width={size * 0.6} height={size * 0.6} viewBox="0 0 24 24" fill="none" stroke="#fff" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round">
      <polyline points="2,13 7,13 9.5,6 13,19 15.5,11 17,13 22,13" />
    </svg>
  </span>
);

export const Sidebar: React.FC<SidebarProps> = ({ currentPage, onSelectPage, incidentCount, pinned = false, onTogglePin, drawer = false, onClose }) => {
  const [peek, setPeek] = useState(false);                  // the strip of icons is open over the page
  const [reviewer, setReviewerState] = useState(getReviewer());
  const inStaff = STAFF_ITEMS.some((i) => i.id === currentPage);
  const [staff, setStaff] = useState(inStaff);
  useEffect(() => { if (inStaff) setStaff(true); }, [inStaff]);
  const box = useRef<HTMLElement>(null);
  const timer = useRef(0);
  const open = drawer || pinned || peek;

  // a short wait, so that a mouse only passing by opens nothing
  const later = (on: boolean, ms: number) => {
    clearTimeout(timer.current);
    timer.current = window.setTimeout(() => {
      // somebody is typing the reviewer name: stay open
      if (!on && box.current?.contains(document.activeElement) && document.activeElement?.tagName === 'INPUT') return;
      setPeek(on);
    }, ms);
  };
  useEffect(() => () => clearTimeout(timer.current), []);
  useEffect(() => {
    if (!peek) return;
    const away = (e: PointerEvent) => !box.current?.contains(e.target as Node) && setPeek(false);
    const esc = (e: KeyboardEvent) => e.key === 'Escape' && setPeek(false);
    document.addEventListener('pointerdown', away);
    document.addEventListener('keydown', esc);
    return () => {
      document.removeEventListener('pointerdown', away);
      document.removeEventListener('keydown', esc);
    };
  }, [peek]);

  const row = 'group w-full flex items-center gap-3 px-3 py-2.5 rounded-[12px] text-left text-sm font-medium whitespace-nowrap overflow-hidden transition-colors';
  const idle = 'text-[#5A6472] hover:text-[#14181F] hover:bg-[#F5F5F7]';
  const icon = 'w-4 h-4 shrink-0 transition-transform duration-150 group-hover:scale-125';
  const label = `flex items-center justify-between flex-1 min-w-0 transition-opacity duration-150 ${open ? 'opacity-100' : 'opacity-0'}`;

  const page = (item: NavItem) => {
    const active = currentPage === item.id || (item.id === 'map' && currentPage === 'heat3d');
    return (
      <button key={item.id} onClick={() => onSelectPage(item.id)} aria-current={active ? 'page' : undefined}
        className={`${row} ${active ? 'bg-[color:var(--brand-tint)] text-[color:var(--brand-ink)] font-semibold' : idle}`}>
        <item.icon className={icon} />
        <span className={label}>
          <span className="truncate">{item.label}</span>
          {item.id === 'incidents' && incidentCount !== undefined && (
            <span className={`text-xs px-2 py-0.5 rounded-sm font-medium ${active ? 'bg-[color:var(--brand-ink)] text-white' : 'bg-[#EFEFF3] text-[#5A6472]'}`}>{incidentCount}</span>
          )}
        </span>
      </button>
    );
  };

  const menu = (
    <aside
      ref={box}
      aria-label="Menu"
      onPointerEnter={(e) => e.pointerType === 'mouse' && later(true, 90)}
      onPointerLeave={(e) => e.pointerType === 'mouse' && later(false, 180)}
      onFocus={(e) => (e.target as HTMLElement).matches(':focus-visible') && later(true, 0)}
      onBlur={(e) => !box.current?.contains(e.relatedTarget as Node) && later(false, 0)}
      className={`flex flex-col justify-between bg-[#FFFFFF] shadow-[4px_0_24px_rgba(20,24,31,.05)] select-none overflow-y-auto overflow-x-hidden no-bar ${
        drawer
          ? 'fixed inset-y-0 left-0 w-72 max-w-[85vw] z-[1200] shadow-2xl'
          : `absolute inset-y-0 left-0 transition-[width,box-shadow] duration-200 ease-out ${open ? 'w-64' : 'w-16'} ${peek && !pinned ? 'shadow-2xl' : ''}`
      }`}
    >
      <div>
        {/* Brand: a wordmark and a small pulse line, not a generic icon in a coloured square */}
        <div className="flex items-center h-16 px-3.5 overflow-hidden">
          <button onClick={() => (open ? onSelectPage('overview') : setPeek(true))} aria-label={open ? 'Go to the overview' : 'Open the menu'} className="flex items-center gap-2.5 shrink-0">
            <PulseMark />
            <span className={`flex flex-col leading-none text-left whitespace-nowrap transition-opacity duration-150 ${open ? 'opacity-100' : 'opacity-0'}`}>
              <span className="text-[11px] uppercase tracking-[0.18em] text-[#5A6472]">Chennai</span>
              <span className="text-[20px] font-semibold text-[#14181F] mt-0.5" style={{ fontFamily: 'var(--font-display)' }}>Mobility Pulse</span>
            </span>
          </button>
          {open && (drawer || onTogglePin) && (
            <button
              onClick={drawer ? onClose : onTogglePin}
              autoFocus={drawer}
              aria-pressed={drawer ? undefined : pinned}
              aria-label={drawer ? 'Close menu' : pinned ? 'Fold the menu' : 'Keep the menu open'}
              title={drawer ? undefined : pinned ? 'Fold the menu. It opens when the mouse is over it' : 'Keep the menu open'}
              className={`ml-auto p-1.5 rounded-sm transition-colors shrink-0 ${pinned && !drawer ? 'bg-[color:var(--brand-tint)] text-[color:var(--brand-ink)]' : 'text-[#5A6472] hover:text-[#14181F] hover:bg-[#EFEFF3]'}`}
            >
              {drawer ? <X className="w-5 h-5" /> : pinned ? <PinOff className="w-4 h-4" /> : <Pin className="w-4 h-4" />}
            </button>
          )}
        </div>

        <nav className="p-3 space-y-1">
          {NAV_ITEMS.map(page)}

          <div className="pt-2 mt-2 border-t border-[#EBEBF0] space-y-1">
            <button onClick={() => (open ? setStaff((v) => !v) : (setPeek(true), setStaff(true)))} aria-expanded={open && staff} className={`${row} ${!open && inStaff ? 'bg-[color:var(--brand-tint)] text-[color:var(--brand-ink)]' : idle}`}>
              <Wrench className={icon} />
              <span className={label}>
                Staff tools
                <ChevronDown className={`w-4 h-4 transition-transform ${staff ? 'rotate-180' : ''}`} />
              </span>
            </button>
            {open && staff && (
              <div className="ml-3 pl-1 border-l border-[#EBEBF0] space-y-0.5">
                {STAFF_ITEMS.map(page)}
                {TOOLS.map((t) => (
                  <a key={t.href} href={t.href} target="_blank" rel="noreferrer" className={`${row} ${idle}`}>
                    <t.icon className={icon} />
                    <span className={label}>
                      <span className="truncate">{t.label}</span>
                      <ExternalLink className="w-3 h-3 opacity-60" />
                    </span>
                  </a>
                ))}
                <label className="block px-3 pt-2 pb-1 text-xs text-[#5A6472]">
                  Reviewer name
                  <input
                    value={reviewer}
                    onFocus={() => setReviewerState(getReviewer())}
                    onChange={(e) => {
                      setReviewerState(e.target.value);
                      setReviewer(e.target.value);
                    }}
                    placeholder="Your name"
                    className="mt-1 w-full px-2.5 py-1.5 rounded-sm border border-[#EBEBF0] text-xs text-[#14181F] outline-none focus:border-[color:var(--brand-ink)]"
                  />
                  <span className="block mt-1 whitespace-normal leading-snug">Saved with each decision. A typed name, not a login.</span>
                </label>
              </div>
            )}
          </div>
        </nav>
      </div>

      {/* Footer: what this is, without an invented person */}
      <div className="p-3.5 shrink-0">
        {open ? (
          <div className="w-56 text-xs text-[#5A6472] leading-snug">
            <span className="font-semibold text-[#14181F] block">Prototype</span>
            Built from public posts. Not an official system. Includes demonstration data.
          </div>
        ) : (
          <div className="flex items-center justify-center w-8 h-8 mx-auto rounded-full bg-[#EFEFF3] text-[#5A6472] text-[11px] font-bold" title="Prototype, not an official government system">
            P
          </div>
        )}
      </div>
    </aside>
  );
  if (drawer) return menu;
  // the page keeps its place: only the strip takes room, and the open menu lies over the page
  return <div className={`no-print relative shrink-0 z-[515] transition-[width] duration-200 ease-out ${pinned ? 'w-64' : 'w-16'}`}>{menu}</div>;
};
