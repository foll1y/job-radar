import { useState, type FormEvent } from 'react';
import { X } from 'lucide-react';
import { importVacancy } from '../api/client';
import type { VacancyDetail } from '../types';

interface ImportModalProps {
  onClose: () => void;
  onImported: (vac: VacancyDetail) => void;
}

export function ImportModal({ onClose, onImported }: ImportModalProps) {
  const [url, setUrl] = useState('');
  const [title, setTitle] = useState('');
  const [companyName, setCompanyName] = useState('');
  const [salaryText, setSalaryText] = useState('');
  const [description, setDescription] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError('');
    if (!url.trim() && !title.trim() && !description.trim()) {
      setError('Вставьте ссылку или описание вакансии.');
      return;
    }
    setSubmitting(true);
    try {
      const vac = await importVacancy({
        url: url.trim() || undefined,
        title: title.trim() || undefined,
        company_name: companyName.trim() || undefined,
        salary_text: salaryText.trim() || undefined,
        description: description.trim() || undefined,
        status: 'saved',
      });
      onImported(vac);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Ошибка импорта');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      className="backdrop backdrop-center"
      role="dialog"
      aria-modal="true"
      aria-label="Импорт вакансии"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <form className="modal" onSubmit={handleSubmit}>
        <div className="modal-header">
          <h2 className="modal-title">Быстрый импорт вакансии</h2>
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            onClick={onClose}
            aria-label="Закрыть"
          >
            <X size={18} />
          </button>
        </div>
        <div className="modal-body">
          <p style={{ margin: 0, fontSize: 13, color: 'var(--text-secondary)' }}>
            Вставьте ссылку (Hirify, HireHi, hh.ru, любой сайт) или скопируйте текст поста из
            Telegram — сервис сразу рассчитает Trust / Compat и сохранит в трекер.
          </p>

          <div className="field">
            <label className="field-label" htmlFor="imp-url">
              Ссылка (опционально)
            </label>
            <input
              id="imp-url"
              className="input"
              type="url"
              placeholder="https://hirify.me/jobs/..."
              value={url}
              onChange={(e) => setUrl(e.target.value)}
            />
          </div>

          <div className="inline-row" style={{ flexWrap: 'nowrap' }}>
            <div className="field" style={{ flex: 1 }}>
              <label className="field-label" htmlFor="imp-title">
                Название
              </label>
              <input
                id="imp-title"
                className="input"
                placeholder="Чат-саппорт (part-time)"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
              />
            </div>
            <div className="field" style={{ flex: 1 }}>
              <label className="field-label" htmlFor="imp-company">
                Компания
              </label>
              <input
                id="imp-company"
                className="input"
                placeholder="Acme"
                value={companyName}
                onChange={(e) => setCompanyName(e.target.value)}
              />
            </div>
          </div>

          <div className="field">
            <label className="field-label" htmlFor="imp-salary">
              Зарплата / ставка
            </label>
            <input
              id="imp-salary"
              className="input"
              placeholder="Например: 35 000 ₽ или $15/hr"
              value={salaryText}
              onChange={(e) => setSalaryText(e.target.value)}
            />
          </div>

          <div className="field">
            <label className="field-label" htmlFor="imp-desc">
              Текст вакансии
            </label>
            <textarea
              id="imp-desc"
              className="textarea"
              rows={5}
              placeholder="Вставьте описание, график, требования, контакты..."
              value={description}
              onChange={(e) => setDescription(e.target.value)}
            />
          </div>

          {error && (
            <div className="source-status-line error">{error}</div>
          )}
        </div>
        <div className="modal-footer">
          <button type="button" className="btn" onClick={onClose}>
            Отмена
          </button>
          <button
            id="btn-submit-import"
            type="submit"
            className="btn btn-primary"
            disabled={submitting}
          >
            {submitting ? 'Оценка…' : 'Оценить и сохранить'}
          </button>
        </div>
      </form>
    </div>
  );
}
