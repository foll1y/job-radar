import { Plus, Radar, RefreshCw } from 'lucide-react';

export type AppTab = 'feed' | 'tracker' | 'companies' | 'settings';

interface HeaderProps {
  activeTab: AppTab;
  onTabChange: (tab: AppTab) => void;
  followupCount: number;
  syncing: boolean;
  onSync: () => void;
  onOpenImport: () => void;
}

export function Header({
  activeTab,
  onTabChange,
  followupCount,
  syncing,
  onSync,
  onOpenImport,
}: HeaderProps) {
  return (
    <header className="app-header">
      <div className="header-inner">
        <div className="brand">
          <div className="brand-mark" aria-hidden="true">
            <Radar size={18} strokeWidth={2.2} />
          </div>
          <div>
            <div className="brand-title">Job Radar</div>
            <div className="brand-sub">радар удалённой подработки</div>
          </div>
        </div>

        <nav className="nav-tabs" aria-label="Основная навигация">
          <button
            id="nav-tab-feed"
            type="button"
            className={`nav-tab ${activeTab === 'feed' ? 'active' : ''}`}
            onClick={() => onTabChange('feed')}
          >
            Лента
          </button>
          <button
            id="nav-tab-tracker"
            type="button"
            className={`nav-tab ${activeTab === 'tracker' ? 'active' : ''}`}
            onClick={() => onTabChange('tracker')}
          >
            Трекер
            {followupCount > 0 && (
              <span className="nav-badge" title="Нужна проверка откликов старше 7 дней">
                {followupCount}
              </span>
            )}
          </button>
          <button
            id="nav-tab-companies"
            type="button"
            className={`nav-tab ${activeTab === 'companies' ? 'active' : ''}`}
            onClick={() => onTabChange('companies')}
          >
            Компании
          </button>
          <button
            id="nav-tab-settings"
            type="button"
            className={`nav-tab ${activeTab === 'settings' ? 'active' : ''}`}
            onClick={() => onTabChange('settings')}
          >
            Источники
          </button>
        </nav>

        <div className="header-actions">
          <button
            id="btn-open-import"
            type="button"
            className="btn"
            onClick={onOpenImport}
            title="Добавить вакансию по ссылке или тексту"
          >
            <Plus size={15} />
            <span className="btn-label-hide">Импорт</span>
          </button>
          <button
            id="btn-sync-all"
            type="button"
            className="btn btn-primary"
            onClick={onSync}
            disabled={syncing}
          >
            <RefreshCw size={15} className={syncing ? 'spin' : ''} />
            <span className="btn-label-hide">{syncing ? 'Сбор…' : 'Обновить'}</span>
          </button>
        </div>
      </div>
    </header>
  );
}
