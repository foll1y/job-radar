import { useEffect, useState } from 'react';
import { ExternalLink, ShieldAlert, X } from 'lucide-react';
import {
  SOURCE_LABELS,
  STATUS_LABELS,
  type VacancyDetail,
  type VacancyStatus,
} from '../types';
import { ScoreMeter } from './ScoreMeter';
import { formatRelativeDate } from './VacancyCard';

interface VacancyDrawerProps {
  vacancy: VacancyDetail | null;
  loading: boolean;
  onClose: () => void;
  onUpdateStatus: (
    id: number,
    status: VacancyStatus,
    notes?: string,
    blacklistCompany?: boolean,
  ) => Promise<void>;
}

const ALL_STATUSES: VacancyStatus[] = [
  'new',
  'saved',
  'applied',
  'interview',
  'offer',
  'rejected',
  'ghosted',
  'hidden',
  'scam',
];

export function VacancyDrawer({
  vacancy,
  loading,
  onClose,
  onUpdateStatus,
}: VacancyDrawerProps) {
  const [notes, setNotes] = useState('');
  const [savingNotes, setSavingNotes] = useState(false);

  useEffect(() => {
    setNotes(vacancy?.user_notes || '');
  }, [vacancy?.id, vacancy?.user_notes]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  const handleSaveNotes = async () => {
    if (!vacancy) return;
    setSavingNotes(true);
    try {
      await onUpdateStatus(vacancy.id, vacancy.status, notes);
    } finally {
      setSavingNotes(false);
    }
  };

  return (
    <div
      className="backdrop"
      role="dialog"
      aria-modal="true"
      aria-label="Детали вакансии"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="drawer">
        <div className="drawer-header">
          <div style={{ minWidth: 0 }}>
            {vacancy ? (
              <>
                <div className="card-meta-row" style={{ marginBottom: 4 }}>
                  <span
                    className={
                      vacancy.company.is_hidden_placeholder
                        ? 'company-hidden'
                        : 'company-name'
                    }
                  >
                    {vacancy.company.name}
                  </span>
                  {vacancy.company.is_blacklisted && (
                    <span className="flag-tag bad">
                      <ShieldAlert size={11} /> В бан-листе
                    </span>
                  )}
                  <span>{vacancy.geo_tag}</span>
                  <span>
                    {formatRelativeDate(
                      vacancy.published_at || vacancy.first_seen_at,
                    )}
                  </span>
                </div>
                <h2
                  style={{
                    margin: 0,
                    fontSize: 19,
                    fontWeight: 800,
                    lineHeight: 1.25,
                    letterSpacing: '-0.02em',
                  }}
                >
                  {vacancy.title}
                </h2>
                {vacancy.salary_text && (
                  <div className="card-salary" style={{ marginTop: 6 }}>
                    {vacancy.salary_text}
                  </div>
                )}
              </>
            ) : (
              <h2 style={{ margin: 0, fontSize: 17 }}>Загрузка…</h2>
            )}
          </div>
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            onClick={onClose}
            aria-label="Закрыть панель"
          >
            <X size={18} />
          </button>
        </div>

        <div className="drawer-body">
          {loading || !vacancy ? (
            <div className="skeleton-card" style={{ height: 220 }} />
          ) : (
            <>
              <div className="inline-row" style={{ justifyContent: 'space-between' }}>
                <ScoreMeter
                  trustScore={vacancy.trust_score}
                  compatScore={vacancy.compat_score}
                />
                <div className="field" style={{ minWidth: 168 }}>
                  <label className="field-label" htmlFor="drawer-status-select">
                    Статус отклика
                  </label>
                  <select
                    id="drawer-status-select"
                    className="select"
                    value={vacancy.status}
                    onChange={(e) =>
                      onUpdateStatus(
                        vacancy.id,
                        e.target.value as VacancyStatus,
                        notes,
                      )
                    }
                  >
                    {ALL_STATUSES.map((st) => (
                      <option key={st} value={st}>
                        {STATUS_LABELS[st]}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <section>
                <h3 className="drawer-section-title">Разбор оценки</h3>
                <div className="breakdown-grid">
                  <div>
                    <div
                      style={{
                        fontSize: 12,
                        fontWeight: 700,
                        color: 'var(--text-secondary)',
                        marginBottom: 6,
                      }}
                    >
                      Надёжность (Trust: {vacancy.trust_score.toFixed(1)}/10)
                    </div>
                    <div className="chip-grid">
                      {vacancy.green_flags.map((f) => (
                        <span key={f.code} className="flag-tag good">
                          + {f.label}
                        </span>
                      ))}
                      {vacancy.red_flags.map((f) => (
                        <span
                          key={f.code}
                          className={`flag-tag ${
                            f.code === 'hirify_hidden_company' ? 'warn' : 'bad'
                          }`}
                        >
                          − {f.label}
                        </span>
                      ))}
                      {vacancy.green_flags.length === 0 &&
                        vacancy.red_flags.length === 0 && (
                          <span className="flag-tag">Нейтральный профиль</span>
                        )}
                    </div>
                  </div>
                  <div>
                    <div
                      style={{
                        fontSize: 12,
                        fontWeight: 700,
                        color: 'var(--text-secondary)',
                        marginBottom: 6,
                      }}
                    >
                      Совместимость (Compat: {vacancy.compat_score.toFixed(1)}/10)
                    </div>
                    <div className="chip-grid">
                      {vacancy.compat_flags.map((f, idx) => (
                        <span
                          key={`${f.code}-${idx}`}
                          className={`flag-tag ${f.positive ? 'good' : 'warn'}`}
                        >
                          {f.positive ? '+' : '−'} {f.label}
                        </span>
                      ))}
                      {vacancy.compat_flags.length === 0 && (
                        <span className="flag-tag">
                          Мало данных о графике — уточните по ссылке
                        </span>
                      )}
                    </div>
                  </div>
                </div>
              </section>

              <section>
                <h3 className="drawer-section-title">
                  Источники ({vacancy.sources.length})
                </h3>
                <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                  {vacancy.sources.map((src) => (
                    <div key={src.id} className="source-link-row">
                      <span>
                        <strong>{SOURCE_LABELS[src.source] || src.source}</strong>
                        {src.raw_company_name ? ` · ${src.raw_company_name}` : ''}
                      </span>
                      {!src.url.startsWith('manual://') ? (
                        <a
                          href={src.url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="btn btn-sm"
                        >
                          Открыть <ExternalLink size={12} />
                        </a>
                      ) : (
                        <span className="flag-tag">Ручной ввод</span>
                      )}
                    </div>
                  ))}
                </div>
              </section>

              {vacancy.skills.length > 0 && (
                <section>
                  <h3 className="drawer-section-title">Навыки и теги</h3>
                  <div className="chip-grid">
                    {vacancy.skills.map((sk) => (
                      <span key={sk} className="flag-tag">
                        {sk}
                      </span>
                    ))}
                  </div>
                </section>
              )}

              <section>
                <h3 className="drawer-section-title">Описание</h3>
                <p className="drawer-desc">
                  {vacancy.description || vacancy.summary}
                </p>
              </section>

              <section>
                <h3 className="drawer-section-title">Личная заметка</h3>
                <textarea
                  className="textarea"
                  rows={3}
                  placeholder="Например: написал рекрутеру в ТГ, обещали ответить в среду…"
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                />
                <div
                  className="inline-row"
                  style={{ marginTop: 8, justifyContent: 'space-between' }}
                >
                  <button
                    type="button"
                    className="btn btn-sm btn-primary"
                    onClick={handleSaveNotes}
                    disabled={savingNotes}
                  >
                    {savingNotes ? 'Сохранение…' : 'Сохранить заметку'}
                  </button>
                  {!vacancy.company.is_hidden_placeholder &&
                    !vacancy.company.is_blacklisted && (
                      <button
                        type="button"
                        className="btn btn-sm btn-danger-ghost"
                        onClick={() =>
                          onUpdateStatus(vacancy.id, 'scam', notes, true)
                        }
                      >
                        Скам и в чёрный список
                      </button>
                    )}
                </div>
              </section>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
