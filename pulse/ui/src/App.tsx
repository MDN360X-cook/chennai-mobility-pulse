import React, { Suspense, lazy, useMemo, useState } from 'react';
import { Sidebar, NavigationPage } from './components/layout/Sidebar';
import { Header } from './components/layout/Header';
import { OverviewPage } from './pages/OverviewPage';
import { LiveIntelligenceMapPage } from './pages/LiveIntelligenceMapPage';
import { IncidentManagementPage } from './pages/IncidentManagementPage';
import { MobilityAnalyticsPage } from './pages/MobilityAnalyticsPage';
import { AIIntelligencePage } from './pages/AIIntelligencePage';
import { OfficialCommitmentsPage } from './pages/OfficialCommitmentsPage';
import { SourcesEvidencePage } from './pages/SourcesEvidencePage';
import { IncidentDetailDrawer } from './components/incidents/IncidentDetailDrawer';
import { LiveDataProvider, useLive } from './api/LiveData';
import { Incident } from './types/mobility';

// the 3D map brings its own library, so it loads only when someone opens it
const Map3DPage = lazy(() => import('./pages/Map3DPage'));

function Dashboard() {
  const live = useLive();
  const [currentPage, setCurrentPage] = useState<NavigationPage>('overview');
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [isDetailDrawerOpen, setIsDetailDrawerOpen] = useState(false);
  // Most incidents come from the TomTom traffic feed alone (nobody has reported them). They are hidden by default so
  // that incidents people actually reported stand out; the header switch shows them.
  const [showFeed, setShowFeed] = useState(false);
  const [onlyYouTube, setOnlyYouTube] = useState(false);

  const incidents = useMemo(
    () => live.incidents.filter((i) => (showFeed || !i.feedOnly) && (!onlyYouTube || i.fromYouTube)),
    [live.incidents, showFeed, onlyYouTube],
  );
  const selectedIncident: Incident | null = useMemo(
    () => live.incidents.find((i) => i.id === selectedId) ?? null,
    [live.incidents, selectedId],
  );

  const select = (inc: Incident | null) => setSelectedId(inc ? inc.id : null);

  const handleNavigateToIncident = (incidentId: string) => {
    if (live.incidents.some((i) => i.id === incidentId)) {
      setSelectedId(incidentId);
      setCurrentPage('incidents');
      setIsDetailDrawerOpen(true);
    }
  };

  const handleOpenFullDetail = (incident: Incident) => {
    setSelectedId(incident.id);
    setIsDetailDrawerOpen(true);
  };

  return (
    <div className="flex h-screen w-screen overflow-hidden bg-[#F3F5F8] text-[#14181F]">
      <Sidebar
        currentPage={currentPage}
        onSelectPage={setCurrentPage}
        collapsed={sidebarCollapsed}
        onToggleCollapse={() => setSidebarCollapsed(!sidebarCollapsed)}
        incidentCount={incidents.length}
      />

      <div className="flex flex-col flex-1 min-w-0 h-full overflow-hidden">
        <Header
          currentPage={currentPage}
          incidents={live.incidents}
          connection={live.connection}
          lastUpdate={live.lastUpdate}
          showFeed={showFeed}
          onToggleFeed={() => setShowFeed((v) => !v)}
          onlyYouTube={onlyYouTube}
          onToggleYouTube={() => setOnlyYouTube((v) => !v)}
          feedCount={live.incidents.filter((i) => i.feedOnly).length}
          onNavigateToIncident={handleNavigateToIncident}
          onRefreshData={live.refresh}
        />

        {live.demoData && (
          <div className="px-6 py-1.5 bg-[#C77700]/10 border-b border-[#C77700]/30 text-xs text-[#8a5a12]">
            <strong>Demo history is loaded.</strong> Trends and recurring-problem figures include clearly marked synthetic data
            (incidents whose summary starts with [DEMO]).
          </div>
        )}

        <main className="flex-1 overflow-y-auto bg-[#F3F5F8]">
          {currentPage === 'overview' && (
            <OverviewPage
              incidents={incidents}
              hotspots={live.hotspots}
              onSelectIncident={select}
              onNavigateToMap={() => setCurrentPage('map')}
              onNavigateToIncidents={() => setCurrentPage('incidents')}
              onNavigateToCommitments={() => setCurrentPage('commitments')}
            />
          )}

          {currentPage === 'map' && (
            <LiveIntelligenceMapPage
              incidents={incidents}
              hotspots={live.hotspots}
              selectedIncident={selectedIncident}
              onSelectIncident={select}
              onOpenFullDetail={handleOpenFullDetail}
            />
          )}

          {currentPage === 'heat3d' && (
            <Suspense fallback={<div className="p-6 text-sm text-[#5A6472]">Loading 3D map…</div>}>
              <Map3DPage />
            </Suspense>
          )}

          {currentPage === 'incidents' && (
            <IncidentManagementPage
              incidents={incidents}
              selectedIncident={selectedIncident}
              onSelectIncident={select}
              onSelectRelatedIncident={handleNavigateToIncident}
            />
          )}

          {currentPage === 'analytics' && <MobilityAnalyticsPage incidents={incidents} />}
          {currentPage === 'ai' && <AIIntelligencePage incidents={incidents} onNavigateToIncident={handleNavigateToIncident} />}
          {currentPage === 'commitments' && <OfficialCommitmentsPage onNavigateToIncident={handleNavigateToIncident} />}
          {currentPage === 'sources' && <SourcesEvidencePage />}
        </main>
      </div>

      {isDetailDrawerOpen && selectedIncident && (
        <IncidentDetailDrawer
          incident={selectedIncident}
          onClose={() => setIsDetailDrawerOpen(false)}
          onSelectRelatedIncident={handleNavigateToIncident}
          onChanged={live.refresh}
        />
      )}
    </div>
  );
}

export default function App() {
  return (
    <LiveDataProvider>
      <Dashboard />
    </LiveDataProvider>
  );
}
