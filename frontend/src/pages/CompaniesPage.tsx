import { useCallback, useEffect, useState } from 'react';
import { Ban, CheckCircle2, Search, ShieldAlert } from 'lucide-react';
import { fetchCompanies, updateCompany } from '../api/client';
import type { CompanyOut } from '../types';

interface CompaniesPageProps {
  refreshKey: number;
  onViewCompanyVacancies: (id: number, name: string) => void;
  onChanged: (message: string) => void;
}

export function CompaniesPage({
  refreshKey,
  onViewCompanyVacancies,
  onChanged,
}: CompaniesPageProps) {
  const [query, setQuery] = useState('');
  const [blacklistedOnly, setBlacklistedOnly] = useState(false);
  const [companies, setCompanies] = useState<CompanyOut[]>([]);
  const [loading, setLoading] = useState(true);
  const [draftNotes, setDraftNotes] = useState<Record<number, string>>({});

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const data = await fetchCompanies({ q: query, blacklisted_only: blacklistedOnly });
      setCompanies(data);
    } finally {
      setLoading(false);
    }
  }, [query, blacklistedOnly]);

  useEffect(() => {
    load();
  }, [load, refreshKey]);

  const toggleBlacklist = async (comp: CompanyOut) => {
    const next = !comp.is_blacklisted;
    await updateCompany(comp.id, { is_blacklisted: next });
    onChanged(
      next
        ? `«${comp.name}» добавлена в чёрный список`
        : `«${comp.name}» убрана из чёрного списка`,
    );
    load();
  };

  const saveNote = async (comp: CompanyOut) => {
    const note = draftNotes[comp.id] ?? comp.notes;
    await updateCompany(comp.id, { notes: note });
    onChanged(`Заметка для «${comp.name}» сохранена`);
    load();
  };

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">Компании и чёрный список</h1>
          <p className="page-subtitle">
            История вакансий по работодателям, ваши отметки игнора и жалобы на скам
          </p>
        </div>
      </div>

      <div className="company-controls">
        <div className="input-icon-wrap" style={{ width: 'min(340px, 100%)' }}>
          <Search size={15} className="input-icon" />
          <input
            type="search"
            className="input"
            placeholder="Поиск компании…"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </div>
        <button
          type="button"
          className={`chip ${blacklistedOnly ? 'active' : ''}`}
          onClick={() => setBlacklistedOnly((v) => !v)}
        >
          Только чёрный список
        </button>
      </div>

      {loading ? (
        <div className="company-grid">
          <div className="skeleton-card" />
          <div className="skeleton-card" />
          <div className="skeleton-card" />
        </div>
      ) : companies.length === 0 ? (
        <div className="empty-state">
          <h3>Компании не найдены</h3>
          <p>Измените фильтр поиска или соберите вакансии во вкладке «Лента».</p>
        </div>
      ) : (
        <div className="company-grid">
          {companies.map((comp) => (
            <article
              key={comp.id}
              className={`company-card ${comp.is_blacklisted ? 'blacklisted' : ''}`}
            >
              <div className="source-card-head">
                <div style={{ minWidth: 0 }}>
                  <h3 className="source-name" style={{ wordBreak: 'break-word' }}>
                    {comp.name}
                  </h3>
                  {comp.domain && (
                    <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>
                      {comp.domain}
                    </div>
                  )}
                </div>
                {comp.is_blacklisted && (
                  <span className="flag-tag bad">
                    <ShieldAlert size={11} /> Бан
                  </span>
                )}
              </div>

              <div className="company-stats">
                <span>
                  Вакансий: <strong className="mono">{comp.vacancy_count}</strong>
                </span>
                <span>
                  Trust: <strong className="mono">{comp.avg_trust_score.toFixed(1)}</strong>
                </span>
                {comp.ghost_count > 0 && (
                  <span style={{ color: 'var(--warn)', fontWeight: 700 }}>
                    Игнор: {comp.ghost_count}
                  </span>
                )}
                {comp.scam_reports > 0 && (
                  <span style={{ color: 'var(--bad)', fontWeight: 700 }}>
                    Скам: {comp.scam_reports}
                  </span>
                )}
              </div>

              <div className="inline-row">
                <input
                  className="input"
                  style={{ flex: 1, padding: '6px 9px', fontSize: 12.5 }}
                  placeholder="Личная заметка…"
                  value={draftNotes[comp.id] ?? comp.notes}
                  onChange={(e) =>
                    setDraftNotes((prev) => ({ ...prev, [comp.id]: e.target.value }))
                  }
                  onBlur={() => {
                    if (
                      draftNotes[comp.id] !== undefined &&
                      draftNotes[comp.id] !== comp.notes
                    ) {
                      saveNote(comp);
                    }
                  }}
                />
              </div>

              <div className="inline-row" style={{ justifyContent: 'space-between' }}>
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => onViewCompanyVacancies(comp.id, comp.name)}
                >
                  Вакансии ({comp.vacancy_count})
                </button>
                {!comp.is_hidden_placeholder && (
                  <button
                    type="button"
                    className={`btn btn-sm ${comp.is_blacklisted ? '' : 'btn-danger-ghost'}`}
                    onClick={() => toggleBlacklist(comp)}
                  >
                    {comp.is_blacklisted ? (
                      <>
                        <CheckCircle2 size={14} /> Разбанить
                      </>
                    ) : (
                      <>
                        <Ban size={14} /> В бан-лист
                      </>
                    )}
                  </button>
                )}
              </div>
            </article>
          ))}
        </div>
      )}
    </div>
  );
}
