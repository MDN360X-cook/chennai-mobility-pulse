export type NavigationPage = 'overview' | 'map' | 'heat3d' | 'incidents' | 'analytics' | 'ai' | 'commitments' | 'sources';

export const NAV: { id: NavigationPage; label: string }[] = [
  { id: 'overview', label: 'Overview' },
  { id: 'map', label: 'Live map' },
  { id: 'heat3d', label: '3D map' },
  { id: 'incidents', label: 'Incidents' },
  { id: 'analytics', label: 'Analytics' },
  { id: 'ai', label: 'Briefing' },
  { id: 'commitments', label: 'Commitments' },
  { id: 'sources', label: 'Sources' },
];

// pages of the original dashboard that the backend still serves (they open in a new tab)
export const TOOLS = [
  { href: '/data', label: 'Data tables' },
  { href: '/review', label: 'Review queue' },
  { href: '/classic', label: 'Classic map' },
];
