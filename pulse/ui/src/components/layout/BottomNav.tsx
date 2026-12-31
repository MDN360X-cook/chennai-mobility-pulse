import React from 'react';
import { AlertCircle, BarChart2, House, Map, MoreHorizontal, Waves } from 'lucide-react';
import { NavigationPage } from './Sidebar';

const ITEMS: { id: NavigationPage; label: string; icon: typeof House }[] = [
  { id: 'overview', label: 'Home', icon: House },
  { id: 'city', label: 'City view', icon: Waves },
  { id: 'map', label: 'Map', icon: Map },
  { id: 'incidents', label: 'Incidents', icon: AlertCircle },
  { id: 'analytics', label: 'Analytics', icon: BarChart2 },
];

/** Phone: the main pages under the thumb. Everything else is in the menu behind "More". */
export const BottomNav: React.FC<{ currentPage: NavigationPage; onSelectPage: (p: NavigationPage) => void; onMore: () => void }> = ({ currentPage, onSelectPage, onMore }) => {
  const page = currentPage === 'heat3d' ? 'map' : currentPage;
  const cls = (on: boolean) => `flex-1 min-w-0 flex flex-col items-center justify-center gap-0.5 py-2 text-[11px] font-semibold ${on ? 'text-[color:var(--brand-ink)]' : 'text-[#5A6472]'}`;
  return (
    <nav aria-label="Main pages" className="no-print md:hidden shrink-0 flex bg-[#FFFFFF] rounded-t-[20px] shadow-[0_-4px_20px_rgba(20,24,31,.07)] relative z-[520] px-2">
      {ITEMS.map((i) => (
        <button key={i.id} onClick={() => onSelectPage(i.id)} aria-current={page === i.id ? 'page' : undefined} className={cls(page === i.id)}>
          <i.icon className="w-5 h-5" strokeWidth={page === i.id ? 2.5 : 2} /> {i.label}
        </button>
      ))}
      <button onClick={onMore} aria-label="More pages" className={cls(!ITEMS.some((i) => i.id === page))}><MoreHorizontal className="w-5 h-5" /> More</button>
    </nav>
  );
};
