import { useCallback, useEffect, useState } from 'react';
import { AlertTriangle, ExternalLink } from 'lucide-react';
import { fetchTracker } from '../api/client';
import {
  SOURCE_LABELS,
  STATUS_LABELS,
  type TrackerResponse,
  type VacancyStatus,
} from '../types';
import { ScoreMeter } from '../components/ScoreMeter';

interface TrackerPageProps {
  refreshKey: number;
  onOpenVacancy: (id: number) => void;
  onStatusChange: (id: number, status: VacancyStatus) => void;
}

const STAGES: VacancyStatus[] = [
  'saved',
  'applied',
  'interview',
  'offer',
  'rejected',
  'ghosted',
];

export function TrackerPage({
  refreshKey,
  onOpenVacancy,
  onStatusChange,
}: TrackerPageProps) {
  const [data, setData] = useState<TrackerResponse | null>(null);
  const [stageFilter, setStageFilter] = useState<string>('all');
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const resp = await fetchTracker();
      setData(resp);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load, refreshKey]);

  const items = (data?.items || []).filter((it) =>
    stageFilter === 'all' ? true : stageFilter === 'overdue' ? it.needs_followup : it.status === stageFilter,
  );

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">Трекер откликов</h1>
          <p className="page-subtitle">
            Через 7 дней без ответа система напомнит отметить «Игнор» — и снизит рейтинг компании автоматически
          </p>
        </div>
      </div>

      {data && (
        <>
          <div className="summary-strip">
            <button
              type="button"
              className={`summary-stat ${stageFilter === 'all' ? 'active' : ''}`}
              onClick={() => setStageFilter('all')}
            >
              <div className="stat-num">{data.items.length}</div>
              <div className="stat-lbl">Всего в воронке</div>
            </button>
            {STAGES.map((st) => (
              <button
                key={st}
                type="button"
                className={`summary-stat ${stageFilter === st ? 'active' : ''}`}
                onClick={() => setStageFilter(st)}
              >
                <div className="stat-num">{data.counts[st] || 0}</div>
                <div className="stat-lbl">{STATUS_LABELS[st]}</div>
              </button>
            ))}
          </div>

          {data.needs_followup_count > 0 && (
            <div className="followup-banner">
              <div className="inline-row">
                <AlertTriangle size={18} color="var(--warn)" />
                <span>
                  <strong>Требуют проверки ({data.needs_followup_count}):</strong>{' '}
                  отклики висят больше 7 дней без ответа.
                </span>
              </div>
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => setStageFilter('overdue')}
              >
                Показать только их
              </button>
            </div>
          )}
        </>
      )}

      {loading ? (
        <div className="card-list">
          <div className="skeleton-card" />
          <div className="skeleton-card" />
        </div>
      ) : items.length === 0 ? (
        <div className="empty-state">
          <h3>В трекере пока пусто</h3>
          <p>
            Нажмите «Откликнулся» или «Сохранить» на любой карточке в ленте, либо добавьте вакансию через «Импорт».
          </p>
        </div>
      ) : (
        <div className="card-list">
          {items.map((item) => {
            const url = item.sources[0]?.url;
            return (
              <article
                key={item.id}
                className={`tracker-card ${item.needs_followup ? 'overdue' : ''}`}
              >
                <div className="card-top">
                  <div style={{ minWidth: 0, flex: 1 }}>
                    <div className="card-meta-row">
                      <span className="company-name">{item.company.name}</span>
                      <span>
                        {item.sources.map((s) => SOURCE_LABELS[s.source] || s.source).join(' + ')}
                      </span>
                      {item.days_since_applied !== null && (
                        <span className="mono" style={{ fontSize: 12 }}>
                          {item.days_since_applied} дн. с отклика
                        </span>
                      )}
                      {item.needs_followup && (
                        <span className="flag-tag warn">Пора проверить</span>
                      )}
                    </div>
                    <button
                      type="button"
                      className="card-title-btn"
                      onClick={() => onOpenVacancy(item.id)}
                    >
                      {item.title}
                    </button>
                    {item.salary_text && (
                      <div className="card-salary">{item.salary_text}</div>
                    )}
                    {item.user_notes && (
                      <p
                        style={{
                          margin: '6px 0 0',
                          fontSize: 13,
                          color: 'var(--text-secondary)',
                        }}
                      >
                        {item.user_notes}
                      </p>
                    )}
                  </div>

                  <ScoreMeter
                    trustScore={item.trust_score}
                    compatScore={item.compat_score}
                  />
                </div>

                <div className="card-footer">
                  <div className="inline-row">
                    <select
                      className="select"
                      style={{ width: 'auto', padding: '5px 10px' }}
                      value={item.status}
                      aria-label={`Статус для ${item.title}`}
                      onChange={(e) =>
                        onStatusChange(item.id, e.target.value as VacancyStatus)
                      }
                    >
                      {STAGES.map((st) => (
                        <option key={st} value={st}>
                          {STATUS_LABELS[st]}
                        </option>
                      ))}
                      <option value="scam">Скам (+ бан)</option>
                    </select>
                    {item.needs_followup && (
                      <button
                        type="button"
                        className="btn btn-sm btn-danger-ghost"
                        onClick={() => onStatusChange(item.id, 'ghosted')}
                      >
                        Отметить Игнор
                      </button>
                    )}
                  </div>

                  {url && !url.startsWith('manual://') && (
                    <a
                      href={url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="btn btn-sm"
                    >
                      Открыть <ExternalLink size={12} />
                    </a>
                  )}
                </div>
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}
