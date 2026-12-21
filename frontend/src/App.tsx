import { useCallback, useEffect, useRef, useState } from 'react';
import {
  fetchSources,
  fetchTracker,
  fetchVacancyDetail,
  triggerSync,
  updateVacancyStatus,
} from './api/client';
import { Header, type AppTab } from './components/Header';
import { ImportModal } from './components/ImportModal';
import { VacancyDrawer } from './components/VacancyDrawer';
import { CompaniesPage } from './pages/CompaniesPage';
import { FeedPage } from './pages/FeedPage';
import { SettingsPage } from './pages/SettingsPage';
import { TrackerPage } from './pages/TrackerPage';
import {
  STATUS_LABELS,
  type SourceConfig,
  type VacancyDetail,
  type VacancyStatus,
} from './types';

export default function App() {
  const [activeTab, setActiveTab] = useState<AppTab>('feed');
  const [sources, setSources] = useState<SourceConfig[]>([]);
  const [followupCount, setFollowupCount] = useState(0);
  const [syncing, setSyncing] = useState(false);
  const [refreshKey, setRefreshKey] = useState(0);

  const [filterCompanyId, setFilterCompanyId] = useState<number | null>(null);
  const [filterCompanyName, setFilterCompanyName] = useState<string | null>(null);

  const [drawerOpen, setDrawerOpen] = useState(false);
  const [drawerLoading, setDrawerLoading] = useState(false);
  const [drawerVacancy, setDrawerVacancy] = useState<VacancyDetail | null>(null);
  const [importOpen, setImportOpen] = useState(false);

  const [toast, setToast] = useState<{ msg: string; error?: boolean } | null>(null);
  const toastTimer = useRef<number | null>(null);

  const showToast = useCallback((msg: string, error = false) => {
    setToast({ msg, error });
    if (toastTimer.current) window.clearTimeout(toastTimer.current);
    toastTimer.current = window.setTimeout(() => setToast(null), 4200);
  }, []);

  const loadSources = useCallback(async () => {
    try {
      setSources(await fetchSources());
    } catch {
      // backend might be warming up
    }
  }, []);

  const loadFollowupCount = useCallback(async () => {
    try {
      const tr = await fetchTracker();
      setFollowupCount(tr.needs_followup_count);
    } catch {
      // ignore
    }
  }, []);

  useEffect(() => {
    loadSources();
    loadFollowupCount();
  }, [loadSources, loadFollowupCount, refreshKey]);

  const handleSyncAll = async () => {
    setSyncing(true);
    try {
      const res = await triggerSync();
      setRefreshKey((k) => k + 1);
      await loadSources();
      const errCount = res.results.filter((r) => r.status === 'error').length;
      showToast(
        `Собрано ${res.total_fetched} (новых: ${res.total_created}, дублей: ${res.total_deduplicated})${
          errCount ? ` · ошибок: ${errCount}` : ''
        }`,
      );
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Ошибка синхронизации', true);
    } finally {
      setSyncing(false);
    }
  };

  const handleOpenVacancy = async (id: number) => {
    setDrawerOpen(true);
    setDrawerLoading(true);
    setDrawerVacancy(null);
    try {
      const detail = await fetchVacancyDetail(id);
      setDrawerVacancy(detail);
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Не удалось открыть карточку', true);
      setDrawerOpen(false);
    } finally {
      setDrawerLoading(false);
    }
  };

  const handleStatusChange = async (
    id: number,
    status: VacancyStatus,
    notes?: string,
    blacklistCompany?: boolean,
  ) => {
    try {
      const updated = await updateVacancyStatus(id, {
        status,
        user_notes: notes,
        blacklist_company: blacklistCompany,
      });
      if (drawerVacancy?.id === id) {
        setDrawerVacancy(updated);
      }
      setRefreshKey((k) => k + 1);
      if (status === 'scam' && blacklistCompany) {
        showToast(`Отмечено как скам, «${updated.company.name}» добавлена в чёрный список`);
      } else if (status === 'ghosted') {
        showToast(`Отмечен игнор — рейтинг «${updated.company.name}» снижен`);
      } else {
        showToast(`Статус обновлён: ${STATUS_LABELS[status]}`);
      }
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Ошибка смены статуса', true);
    }
  };

  const handleViewCompanyVacancies = (id: number, name: string) => {
    setFilterCompanyId(id);
    setFilterCompanyName(name);
    setActiveTab('feed');
  };

  return (
    <>
      <Header
        activeTab={activeTab}
        onTabChange={setActiveTab}
        followupCount={followupCount}
        syncing={syncing}
        onSync={handleSyncAll}
        onOpenImport={() => setImportOpen(true)}
      />

      <main className="app-main">
        {activeTab === 'feed' && (
          <FeedPage
            sources={sources}
            refreshKey={refreshKey}
            filterCompanyId={filterCompanyId}
            filterCompanyName={filterCompanyName}
            onClearCompanyFilter={() => {
              setFilterCompanyId(null);
              setFilterCompanyName(null);
            }}
            onOpenVacancy={handleOpenVacancy}
            onStatusChange={(id, st, bl) => handleStatusChange(id, st, undefined, bl)}
            onSync={handleSyncAll}
            syncing={syncing}
          />
        )}

        {activeTab === 'tracker' && (
          <TrackerPage
            refreshKey={refreshKey}
            onOpenVacancy={handleOpenVacancy}
            onStatusChange={(id, st) => handleStatusChange(id, st)}
          />
        )}

        {activeTab === 'companies' && (
          <CompaniesPage
            refreshKey={refreshKey}
            onViewCompanyVacancies={handleViewCompanyVacancies}
            onChanged={(msg) => {
              setRefreshKey((k) => k + 1);
              showToast(msg);
            }}
          />
        )}

        {activeTab === 'settings' && (
          <SettingsPage
            sources={sources}
            onReloadSources={loadSources}
            onToast={showToast}
            onDataChanged={() => setRefreshKey((k) => k + 1)}
          />
        )}
      </main>

      {drawerOpen && (
        <VacancyDrawer
          vacancy={drawerVacancy}
          loading={drawerLoading}
          onClose={() => setDrawerOpen(false)}
          onUpdateStatus={handleStatusChange}
        />
      )}

      {importOpen && (
        <ImportModal
          onClose={() => setImportOpen(false)}
          onImported={(vac) => {
            setImportOpen(false);
            setRefreshKey((k) => k + 1);
            setDrawerOpen(true);
            setDrawerVacancy(vac);
            showToast(`Импортировано: Trust ${vac.trust_score.toFixed(1)}, Compat ${vac.compat_score.toFixed(1)}`);
          }}
        />
      )}

      {toast && (
        <div className={`toast ${toast.error ? 'error' : ''}`} role="status">
          {toast.msg}
        </div>
      )}
    </>
  );
}
