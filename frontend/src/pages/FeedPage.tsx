import { useCallback, useEffect, useState } from 'react';
import { RefreshCw, Search, SlidersHorizontal, X } from 'lucide-react';
import { fetchVacancies } from '../api/client';
import {
  SOURCE_LABELS,
  type SourceConfig,
  type VacancyListItem,
  type VacancyQueryParams,
  type VacancyStatus,
} from '../types';
import { VacancyCard } from '../components/VacancyCard';

interface FeedPageProps {
  sources: SourceConfig[];
  refreshKey: number;
  filterCompanyId: number | null;
  filterCompanyName: string | null;
  onClearCompanyFilter: () => void;
  onOpenVacancy: (id: number) => void;
  onStatusChange: (id: number, status: VacancyStatus, blacklistCompany?: boolean) => void;
  onSync: () => void;
  syncing: boolean;
}

const GEO_OPTIONS = [
  { value: 'all', label: 'Любое гео' },
  { value: 'РФ / СНГ', label: 'РФ / СНГ' },
  { value: 'Worldwide', label: 'Worldwide' },
  { value: 'EMEA / EU', label: 'EMEA / EU' },
  { value: 'US / Americas', label: 'US / Americas' },
];

const ALL_SOURCE_KEYS = [
  'hirehi',
  'hirify',
  'habr',
  'geekjob',
  'remotejob',
  'rabota',
  'telegram',
  'remotive',
  'himalayas',
  'jobicy',
  'wwr',
  'hh',
  'manual',
];

export function FeedPage({
  sources,
  refreshKey,
  filterCompanyId,
  filterCompanyName,
  onClearCompanyFilter,
  onOpenVacancy,
  onStatusChange,
  onSync,
  syncing,
}: FeedPageProps) {
  const [queryText, setQueryText] = useState('');
  const [debouncedQuery, setDebouncedQuery] = useState('');
  const [selectedSources, setSelectedSources] = useState<string[]>([]);
  const [minTrust, setMinTrust] = useState(0);
  const [minCompat, setMinCompat] = useState(0);
  const [withSalary, setWithSalary] = useState(false);
  const [noCalls, setNoCalls] = useState(false);
  const [partTimeOnly, setPartTimeOnly] = useState(false);
  const [freshDays, setFreshDays] = useState<number | null>(null);
  const [geo, setGeo] = useState('all');
  const [sort, setSort] = useState<VacancyQueryParams['sort']>('best');
  const [includeHidden, setIncludeHidden] = useState(false);
  const [offset, setOffset] = useState(0);
  const limit = 25;

  const [mobileFiltersOpen, setMobileFiltersOpen] = useState(false);
  const [items, setItems] = useState<VacancyListItem[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    const t = window.setTimeout(() => {
      setDebouncedQuery(queryText);
      setOffset(0);
    }, 260);
    return () => window.clearTimeout(t);
  }, [queryText]);

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const resp = await fetchVacancies({
        q: debouncedQuery,
        sources: selectedSources,
        min_trust: minTrust,
        min_compat: minCompat,
        with_salary_only: withSalary,
        no_calls_only: noCalls,
        part_time_only: partTimeOnly,
        fresh_days: freshDays,
        geo,
        include_hidden: includeHidden,
        company_id: filterCompanyId,
        sort,
        limit,
        offset,
      });
      setItems(resp.items);
      setTotal(resp.total);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Не удалось загрузить ленту');
    } finally {
      setLoading(false);
    }
  }, [
    debouncedQuery,
    selectedSources,
    minTrust,
    minCompat,
    withSalary,
    noCalls,
    partTimeOnly,
    freshDays,
    geo,
    includeHidden,
    filterCompanyId,
    sort,
    offset,
  ]);

  useEffect(() => {
    load();
  }, [load, refreshKey]);

  const toggleSource = (src: string) => {
    setOffset(0);
    setSelectedSources((prev) =>
      prev.includes(src) ? prev.filter((x) => x !== src) : [...prev, src],
    );
  };

  const resetFilters = () => {
    setQueryText('');
    setDebouncedQuery('');
    setSelectedSources([]);
    setMinTrust(0);
    setMinCompat(0);
    setWithSalary(false);
    setNoCalls(false);
    setPartTimeOnly(false);
    setFreshDays(null);
    setGeo('all');
    setIncludeHidden(false);
    setOffset(0);
    onClearCompanyFilter();
  };

  const sourceList = sources.length > 0
    ? [...sources.map((s) => s.source), 'manual']
    : ALL_SOURCE_KEYS;

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">Лента подработок</h1>
          <p className="page-subtitle">
            Ранжирование по совместимости с основной работой (Compat) и надёжности работодателя (Trust)
          </p>
        </div>
        <button
          type="button"
          className="btn mobile-filter-toggle"
          onClick={() => setMobileFiltersOpen((v) => !v)}
        >
          <SlidersHorizontal size={15} />
          Фильтры
        </button>
      </div>

      <div className="feed-layout">
        <aside className={`filter-panel ${mobileFiltersOpen ? 'open' : ''}`} aria-label="Фильтры">
          <div>
            <h2 className="filter-section-title">Поиск</h2>
            <div className="input-icon-wrap">
              <Search size={15} className="input-icon" />
              <input
                id="filter-search-input"
                type="search"
                className="input"
                placeholder="чат, support, QA, модератор…"
                value={queryText}
                onChange={(e) => setQueryText(e.target.value)}
              />
            </div>
          </div>

          <div>
            <h2 className="filter-section-title">Быстрые фильтры</h2>
            <div className="chip-grid">
              <button
                type="button"
                className={`chip ${geo === 'РФ / СНГ' ? 'active' : ''}`}
                onClick={() => {
                  setGeo((v) => (v === 'РФ / СНГ' ? 'all' : 'РФ / СНГ'));
                  setOffset(0);
                }}
              >
                Только РФ / СНГ
              </button>
              <button
                type="button"
                className={`chip ${partTimeOnly ? 'active' : ''}`}
                onClick={() => {
                  setPartTimeOnly((v) => !v);
                  setOffset(0);
                }}
              >
                Подработка / чаты
              </button>
              <button
                type="button"
                className={`chip ${noCalls ? 'active' : ''}`}
                onClick={() => {
                  setNoCalls((v) => !v);
                  setOffset(0);
                }}
              >
                Без звонков и трекеров
              </button>
              <button
                type="button"
                className={`chip ${withSalary ? 'active' : ''}`}
                onClick={() => {
                  setWithSalary((v) => !v);
                  setOffset(0);
                }}
              >
                С зарплатой
              </button>
              <button
                type="button"
                className={`chip ${freshDays === 3 ? 'active' : ''}`}
                onClick={() => {
                  setFreshDays((v) => (v === 3 ? null : 3));
                  setOffset(0);
                }}
              >
                За 3 дня
              </button>
            </div>
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            <div className="range-row">
              <div className="range-label">
                <span>Мин. Trust</span>
                <span className="mono">{minTrust.toFixed(1)}</span>
              </div>
              <input
                id="filter-min-trust"
                type="range"
                min={0}
                max={9}
                step={0.5}
                className="range-input"
                value={minTrust}
                onChange={(e) => {
                  setMinTrust(Number(e.target.value));
                  setOffset(0);
                }}
              />
            </div>
            <div className="range-row">
              <div className="range-label">
                <span>Мин. Compat</span>
                <span className="mono">{minCompat.toFixed(1)}</span>
              </div>
              <input
                id="filter-min-compat"
                type="range"
                min={0}
                max={9}
                step={0.5}
                className="range-input"
                value={minCompat}
                onChange={(e) => {
                  setMinCompat(Number(e.target.value));
                  setOffset(0);
                }}
              />
            </div>
          </div>

          <div>
            <h2 className="filter-section-title">Гео</h2>
            <select
              className="select"
              value={geo}
              onChange={(e) => {
                setGeo(e.target.value);
                setOffset(0);
              }}
            >
              {GEO_OPTIONS.map((g) => (
                <option key={g.value} value={g.value}>
                  {g.label}
                </option>
              ))}
            </select>
          </div>

          <div>
            <h2 className="filter-section-title">Источники</h2>
            <div className="source-checklist">
              {sourceList.map((src) => (
                <label key={src} className="check-item">
                  <input
                    type="checkbox"
                    checked={selectedSources.includes(src)}
                    onChange={() => toggleSource(src)}
                  />
                  <span>{SOURCE_LABELS[src] || src}</span>
                </label>
              ))}
            </div>
          </div>

          <label className="check-item">
            <input
              type="checkbox"
              checked={includeHidden}
              onChange={(e) => {
                setIncludeHidden(e.target.checked);
                setOffset(0);
              }}
            />
            <span>Показывать скрытые и скам</span>
          </label>

          <button type="button" className="btn btn-sm" onClick={resetFilters}>
            Сбросить фильтры
          </button>
        </aside>

        <section>
          {filterCompanyId && (
            <div className="active-company-banner">
              <span>Показаны вакансии компании: {filterCompanyName || `#${filterCompanyId}`}</span>
              <button
                type="button"
                className="btn btn-sm"
                onClick={onClearCompanyFilter}
              >
                <X size={13} /> Показать все
              </button>
            </div>
          )}

          <div className="feed-toolbar">
            <div className="feed-count">
              Найдено: <strong>{total}</strong>
            </div>
            <div className="sort-control">
              <label htmlFor="feed-sort">Сортировка:</label>
              <select
                id="feed-sort"
                className="select"
                value={sort}
                onChange={(e) => {
                  setSort(e.target.value as VacancyQueryParams['sort']);
                  setOffset(0);
                }}
              >
                <option value="best">Лучший баланс</option>
                <option value="compat">Совместимость (Compat)</option>
                <option value="trust">Надёжность (Trust)</option>
                <option value="newest">Сначала свежие</option>
                <option value="salary">По зарплате</option>
              </select>
            </div>
          </div>

          {error && (
            <div className="source-status-line error" style={{ marginBottom: 12 }}>
              {error}
            </div>
          )}

          {loading ? (
            <div className="card-list">
              <div className="skeleton-card" />
              <div className="skeleton-card" />
              <div className="skeleton-card" />
            </div>
          ) : items.length === 0 ? (
            <div className="empty-state">
              <h3>Пока пусто</h3>
              <p>
                {total === 0 && !debouncedQuery && selectedSources.length === 0 && !partTimeOnly && !noCalls && !withSalary && minTrust === 0 && minCompat === 0
                  ? 'База вакансий пуста. Запустите сбор из бесплатных источников (HireHi, Hirify, Хабр, GeekJob, Remote-job, Rabota.ru, Telegram-каналы, Remotive, Himalayas, Jobicy, WWR).'
                  : 'По текущим фильтрам ничего не нашлось. Попробуйте ослабить фильтры или обновить ленту.'}
              </p>
              <div className="inline-row" style={{ marginTop: 6 }}>
                <button
                  type="button"
                  className="btn btn-primary"
                  onClick={onSync}
                  disabled={syncing}
                >
                  <RefreshCw size={15} className={syncing ? 'spin' : ''} />
                  {syncing ? 'Собираем…' : 'Собрать вакансии'}
                </button>
                <button type="button" className="btn" onClick={resetFilters}>
                  Сбросить фильтры
                </button>
              </div>
            </div>
          ) : (
            <>
              <div className="card-list">
                {items.map((vac) => (
                  <VacancyCard
                    key={vac.id}
                    vacancy={vac}
                    onOpen={onOpenVacancy}
                    onStatusChange={onStatusChange}
                  />
                ))}
              </div>

              {total > limit && (
                <div className="pagination">
                  <button
                    type="button"
                    className="btn btn-sm"
                    disabled={offset === 0}
                    onClick={() => setOffset((o) => Math.max(0, o - limit))}
                  >
                    Назад
                  </button>
                  <span className="mono" style={{ fontSize: 13, color: 'var(--text-secondary)' }}>
                    {offset + 1}–{Math.min(offset + limit, total)} из {total}
                  </span>
                  <button
                    type="button"
                    className="btn btn-sm"
                    disabled={offset + limit >= total}
                    onClick={() => setOffset((o) => o + limit)}
                  >
                    Далее
                  </button>
                </div>
              )}
            </>
          )}
        </section>
      </div>
    </div>
  );
}
