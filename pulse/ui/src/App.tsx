import React, { Suspense, lazy, useEffect, useMemo, useRef, useState } from 'react';
import { Sidebar, NavigationPage } from './components/layout/Sidebar';
import { Header } from './components/layout/Header';
import { OverviewPage } from './pages/OverviewPage';
import { LiveIntelligenceMapPage } from './pages/LiveIntelligenceMapPage';
import { IncidentManagementPage } from './pages/IncidentManagementPage';
import { MobilityAnalyticsPage } from './pages/MobilityAnalyticsPage';
import { AIIntelligencePage } from './pages/AIIntelligencePage';
import { OfficialCommitmentsPage } from './pages/OfficialCommitmentsPage';
import { SourcesEvidencePage } from './pages/SourcesEvidencePage';
import { CategoriesPage } from './pages/CategoriesPage';
import { IncidentDetailDrawer } from './components/incidents/IncidentDetailDrawer';
import { ToastProvider, useToast } from './components/ui/Toast';
import { getJSON, LiveDataProvider, useLive } from './api/LiveData';
import { CategoryBar } from './components/layout/CategoryBar';
import { CategoryProvider, filterQuery, useCategories } from './api/Categories';
import { LiveTrafficProvider } from './api/LiveTraffic';
import { DayProvider, dmy, useDay } from './api/Day';
import { BottomNav } from './components/layout/BottomNav';
import { Incident } from './types/mobility';

// the 3D map brings its own library, so it loads only when someone opens it
const Map3DPage = lazy(() => import('./pages/Map3DPage'));
const CityViewPage = lazy(() => import('./pages/CityViewPage'));

// ---------------------------------------------------------------- addresses: #/overview, #/incidents, #/incident/458 ...
// Hash addresses need no server support, survive a refresh, work with the back button, and can be shared.
const PAGES: NavigationPage[] = ['overview', 'city', 'map', 'heat3d', 'incidents', 'analytics', 'ai', 'commitments', 'sources', 'categories'];
const TITLES: Record<NavigationPage, string> = {
  overview: 'Home',
  city: 'City view',
  map: 'Live map',
  heat3d: '3D heat map',
  incidents: 'Incidents',
  analytics: 'Analytics',
  ai: 'Briefing',
  commitments: 'Commitments',
  sources: 'Sources & evidence',
  categories: 'Categories & keywords',
};

interface Route {
  page: NavigationPage;
  incident: string | null;
}

const parseHash = (): Route => {
  const [a = '', b] = window.location.hash.replace(/^#\/?/, '').split('?')[0].split('/');
  if (a === 'incident' && b) return { page: 'incidents', incident: decodeURIComponent(b) };
  return { page: (PAGES as string[]).includes(a) ? (a as NavigationPage) : 'overview', incident: null };
};

const go = (path: string) => {
  window.location.hash = '#/' + path + filterQuery();          // the chosen categories stay when the page changes
};

function Dashboard() {
  const live = useLive();
  const toast = useToast();
  const day = useDay();
  const [route, setRoute] = useState<Route>(parseHash);
  const [wide, setWide] = useState(true);
  const [pinned, setPinned] = useState(() => { try { return localStorage.getItem('cmp_menu_pinned') === '1'; } catch { return false; } });
  const [phone, setPhone] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [youTube, setYouTube] = useState(false);
  const [search, setSearch] = useState('');                  // typed on Home, carried to the list
  const under = useRef<NavigationPage | null>(null);          // the page shown behind an open incident panel

  useEffect(() => {
    const on = () => setRoute(parseHash());
    window.addEventListener('hashchange', on);
    return () => window.removeEventListener('hashchange', on);
  }, []);

  useEffect(() => {
    if (!route.incident) under.current = route.page;
  }, [route]);

  const currentPage: NavigationPage = route.incident ? (under.current ?? 'incidents') : route.page;

  useEffect(() => { if (currentPage !== 'incidents' && currentPage !== 'overview') setSearch(''); }, [currentPage]);

  const onlyYouTube = youTube && currentPage === 'incidents';      // its switch is on that page, so it changes only that page

  // each page starts at its top, not where the last one was scrolled to
  useEffect(() => {
    document.getElementById('main')?.scrollTo(0, 0);
  }, [currentPage]);

  useEffect(() => {
    document.title = `${TITLES[currentPage]} · Chennai Mobility Pulse`;
  }, [currentPage]);

  // only a wide screen has room for a menu that stays open
  useEffect(() => {
    const mq = window.matchMedia('(max-width: 1100px)');
    const apply = () => setWide(!mq.matches);
    apply();
    mq.addEventListener('change', apply);
    return () => mq.removeEventListener('change', apply);
  }, []);

  // a phone has no room for a sidebar: the menu opens over the page
  useEffect(() => {
    const mq = window.matchMedia('(max-width: 767px)');
    const apply = () => {
      setPhone(mq.matches);
      setMenuOpen(false);
    };
    apply();
    mq.addEventListener('change', apply);
    return () => mq.removeEventListener('change', apply);
  }, []);
  useEffect(() => {
    if (!menuOpen) return;
    const esc = (e: KeyboardEvent) => e.key === 'Escape' && setMenuOpen(false);
    window.addEventListener('keydown', esc);
    return () => window.removeEventListener('keydown', esc);
  }, [menuOpen]);

  // "/" jumps to the search box, as on most sites
  useEffect(() => {
    const on = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement | null)?.tagName ?? '';
      if (e.key === '/' && !/INPUT|TEXTAREA|SELECT/.test(tag)) {
        const el = document.querySelector<HTMLInputElement>('input[placeholder^="Search"]');
        if (el) {
          e.preventDefault();
          el.focus();
        }
      }
    };
    window.addEventListener('keydown', on);
    return () => window.removeEventListener('keydown', on);
  }, []);

  // before the category filter; the counts on the filter buttons come from this list. Railway records of suburban trains are part of it
  const all = useMemo(() => {
    const pinned = live.incidents.filter((i) => i.pinned);
    const rest = live.incidents.filter((i) => !i.pinned && !(i.feedOnly && i.longDistance) && (!onlyYouTube || i.fromYouTube));
    return [...pinned, ...rest];
  }, [live.incidents, onlyYouTube]);
  const { match, long } = useCategories();
  // the switch adds long-distance trains to the lists and never to a count
  const incidents = useMemo(
    () => [...all, ...(long && !onlyYouTube ? live.incidents.filter((i) => !i.pinned && i.feedOnly && i.longDistance) : [])].filter(match),
    [all, match, long, onlyYouTube, live.incidents],
  );
  const openId = route.incident ?? selectedId;
  const selectedIncident: Incident | null = useMemo(() => live.incidents.find((i) => i.id === openId) ?? null, [live.incidents, openId]);

  const [waiting, setWaiting] = useState<{ id: string; date: string } | null>(null);
  // a link to an incident that is no longer active: say so instead of showing nothing
  useEffect(() => {
    if (route.incident && !waiting && live.loaded && !live.incidents.some((i) => i.id === route.incident)) {
      toast(day.isToday
        ? `Incident #${route.incident} is not in today's record. Choose the date it was reported to see it.`
        : `Incident #${route.incident} is not in the record of ${dmy(day.date)}.`, 'error');
      go(under.current ?? 'incidents');
    }
  }, [route.incident, waiting, live.loaded, live.incidents, toast, day]);

  const select = (inc: Incident | null) => setSelectedId(inc ? inc.id : null);
  const openIncident = (id: string) => {
    if (live.incidents.some((i) => i.id === id)) {
      setSelectedId(id);
      go(`incident/${id}`);
    } else toast(day.isToday ? `Incident #${id} is not in today's record.` : `Incident #${id} is not in the record of ${dmy(day.date)}.`, 'error');
  };
  // the 3D map also shows earlier days: go to the date the problem was first reported, then open it once that day's record has arrived
  const openFromMap = (id: string, firstSeen: string) => {
    if (live.incidents.some((i) => i.id === id)) return openIncident(id);
    const date = new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Kolkata' }).format(new Date(Date.parse(firstSeen) - (day.cycle?.day_start ?? 6) * 3_600_000));      // a day runs from 6 AM to 6 AM
    setWaiting({ id, date });
    day.setDate(date);
  };
  useEffect(() => {
    if (!waiting) return;
    if (day.date === waiting.date && live.incidents.some((i) => i.id === waiting.id)) {
      setWaiting(null);
      setSelectedId(waiting.id);
      go(`incident/${waiting.id}`);
      return;
    }
    const t = setTimeout(() => {
      setWaiting(null);
      toast(`Incident #${waiting.id} is not in the record of ${dmy(waiting.date)}.`, 'error');
    }, 8000);
    return () => clearTimeout(t);
  }, [waiting, day.date, live.incidents, toast]);
  // after a report was taken out or put back, an incident can belong to other dates: follow it there, so its panel and Undo stay open
  const followIncident = async (id: string) => {
    const dates = await getJSON<{ dates: string[] }>(`/api/incidents/${id}/days`).then((j) => j.dates, () => [] as string[]);
    if (!dates.length) return live.refresh();
    const here = dates.includes(day.date);
    setWaiting({ id, date: here ? day.date : dates[0] });
    if (here) live.refresh();
    else day.setDate(dates[0]);
  };
  const closeIncident = () => go(under.current ?? 'incidents');


  return (
    <LiveTrafficProvider mapShown={currentPage === 'overview' || currentPage === 'map' || currentPage === 'heat3d'} isToday={day.isToday}>
    <div className="flex h-screen w-screen overflow-hidden bg-[#F5F5F7] text-[#14181F]">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:z-[2000] focus:bg-[#14181F] focus:text-white focus:px-3 focus:py-2">
        Skip to content
      </a>
      {phone && menuOpen && <div className="no-print fixed inset-0 z-[1190] bg-[#14181F]/50" onClick={() => setMenuOpen(false)} aria-hidden="true" />}
      {(!phone || menuOpen) && (
        <Sidebar
          currentPage={currentPage}
          onSelectPage={(p) => {
            go(p);
            setMenuOpen(false);
          }}
          drawer={phone}
          onClose={() => setMenuOpen(false)}
          pinned={!phone && wide && pinned}
          onTogglePin={wide ? () => {
            setPinned(!pinned);
            try { localStorage.setItem('cmp_menu_pinned', pinned ? '' : '1'); } catch { /* it is remembered only until the page closes */ }
          } : undefined}
          incidentCount={live.incidents.filter((i) => i.pinned || !(i.feedOnly && i.longDistance)).length}
        />
      )}

      <div className="flex flex-col flex-1 min-w-0 h-full overflow-hidden">
        {/* City view is a full screen of its own: its day bars change the same date */}
        {currentPage !== 'city' && <Header
          currentPage={currentPage}
          incidents={live.incidents}
          connection={live.connection}
          lastFetch={live.lastFetch}
          onNavigateToIncident={openIncident}
          onRefreshData={live.refresh}
        />}

        {['map', 'heat3d', 'incidents', 'analytics'].includes(currentPage) && <CategoryBar items={all} />}

        {live.failed && (
          <div role="alert" className="no-print px-6 py-2 bg-[#D12B1F]/10 border-b border-[#D12B1F]/30 text-xs text-[#9b1c13] flex items-center justify-between gap-4">
            <span>
              <strong>Cannot reach the server.</strong> The page shows the last data it received and will keep retrying.
            </span>
            <button onClick={live.refresh} className="underline font-semibold shrink-0">
              Try now
            </button>
          </div>
        )}

        <main id="main" className="flex-1 overflow-y-auto bg-[#F5F5F7]">
          {currentPage === 'overview' && (
            <OverviewPage
              all={all}
              incidents={incidents}
              hotspots={live.hotspots}
              onSelectIncident={(inc) => openIncident(inc.id)}
              onOpenOther={(id, date) => openFromMap(id, `${date}T12:00:00+05:30`)}
              onNavigateToMap={() => go('map')}
              onNavigateToIncidents={() => go('incidents')}
              onSearch={(q) => { setSearch(q); go('incidents'); }}
            />
          )}

          {currentPage === 'city' && (
            <Suspense fallback={<div className="p-6 text-sm text-[#5A6472]">Loading the city…</div>}>
              <CityViewPage incidents={incidents} onOpen={openIncident} onOpenOther={(id, date) => openFromMap(id, `${date}T12:00:00+05:30`)} onSeeAll={() => go('incidents')} />
            </Suspense>
          )}

          {currentPage === 'map' && (
            <LiveIntelligenceMapPage
              all={all}
              incidents={incidents}
              hotspots={live.hotspots}
              selectedIncident={selectedIncident}
              onSelectIncident={select}
              onOpenFullDetail={(inc) => openIncident(inc.id)}
              onOpen3D={() => go('heat3d')}
            />
          )}

          {currentPage === 'heat3d' && (
            <Suspense fallback={<div className="p-6 text-sm text-[#5A6472]">Loading 3D map…</div>}>
              <Map3DPage onOpenIncident={openFromMap} onBack={() => go('map')} />
            </Suspense>
          )}

          {currentPage === 'incidents' && (
            <IncidentManagementPage onOpenOther={(id, date) => openFromMap(id, `${date}T12:00:00+05:30`)}
              all={all}
              incidents={incidents}
              selectedIncident={selectedIncident}
              onSelectIncident={select}
              onOpen={(inc) => openIncident(inc.id)}
              loading={!live.loaded}
              initialSearch={search}
              onlyYouTube={youTube}
              onToggleYouTube={() => setYouTube((v) => !v)}
            />
          )}

          {currentPage === 'analytics' && <MobilityAnalyticsPage all={all} incidents={incidents} />}
          {currentPage === 'ai' && <AIIntelligencePage onOpenOther={(id, date) => openFromMap(id, `${date}T12:00:00+05:30`)} onNavigateToIncident={openIncident} />}
          {currentPage === 'commitments' && <OfficialCommitmentsPage onNavigateToIncident={openIncident} />}
          {currentPage === 'sources' && <SourcesEvidencePage />}
          {currentPage === 'categories' && <CategoriesPage />}
        </main>
        {phone && <BottomNav currentPage={currentPage} onSelectPage={go} onMore={() => setMenuOpen(true)} />}
      </div>

      {route.incident && selectedIncident && (
        <IncidentDetailDrawer incident={selectedIncident} onClose={closeIncident} onSelectRelatedIncident={openIncident} onChanged={live.refresh} onFollow={followIncident} />
      )}
    </div>
    </LiveTrafficProvider>
  );
}

export default function App() {
  return (
    <ToastProvider>
      <CategoryProvider>
        <DayProvider>
        <LiveDataProvider>
          <Dashboard />
        </LiveDataProvider>
        </DayProvider>
      </CategoryProvider>
    </ToastProvider>
  );
}
