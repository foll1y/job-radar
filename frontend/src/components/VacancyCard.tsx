import {
  Ban,
  Bookmark,
  Check,
  ExternalLink,
  EyeOff,
  MapPin,
  ShieldAlert,
} from 'lucide-react';
import {
  SOURCE_LABELS,
  STATUS_LABELS,
  type VacancyListItem,
  type VacancyStatus,
} from '../types';
import { ScoreMeter } from './ScoreMeter';

interface VacancyCardProps {
  vacancy: VacancyListItem;
  onOpen: (id: number) => void;
  onStatusChange: (id: number, status: VacancyStatus, blacklistCompany?: boolean) => void;
}

export function formatRelativeDate(iso: string | null): string {
  if (!iso) return 'недавно';
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return 'недавно';
  const diffMin = Math.floor((Date.now() - dt.getTime()) / 60000);
  if (diffMin < 60) return `${Math.max(1, diffMin)} мин назад`;
  const diffHours = Math.floor(diffMin / 60);
  if (diffHours < 24) return `${diffHours} ч назад`;
  const diffDays = Math.floor(diffHours / 24);
  if (diffDays === 1) return 'вчера';
  if (diffDays < 30) return `${diffDays} дн. назад`;
  return dt.toLocaleDateString('ru-RU', { day: 'numeric', month: 'short' });
}

export function VacancyCard({ vacancy, onOpen, onStatusChange }: VacancyCardProps) {
  const uniqueSources = Array.from(new Set(vacancy.sources.map((s) => s.source)));
  const primaryUrl = vacancy.sources[0]?.url;

  const chips: Array<{ key: string; label: string; tone: 'good' | 'warn' | 'bad' }> = [];
  for (const cf of vacancy.compat_flags) {
    if (cf.positive) chips.push({ key: `cp-${cf.code}`, label: cf.label, tone: 'good' });
  }
  for (const rf of vacancy.red_flags) {
    chips.push({
      key: `rf-${rf.code}`,
      label: rf.label,
      tone: rf.code === 'hirify_hidden_company' ? 'warn' : 'bad',
    });
  }
  for (const cf of vacancy.compat_flags) {
    if (!cf.positive) chips.push({ key: `cn-${cf.code}`, label: cf.label, tone: 'warn' });
  }

  return (
    <article
      className={`vacancy-card ${vacancy.company.is_blacklisted ? 'blacklisted' : ''}`}
    >
      <div className="card-top">
        <div style={{ minWidth: 0, flex: 1 }}>
          <div className="card-meta-row">
            <span
              className={
                vacancy.company.is_hidden_placeholder ? 'company-hidden' : 'company-name'
              }
            >
              {vacancy.company.name}
            </span>
            {vacancy.company.is_blacklisted && (
              <span className="flag-tag bad">
                <ShieldAlert size={11} /> Чёрный список
              </span>
            )}
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: 3 }}>
              <MapPin size={12} /> {vacancy.geo_tag}
            </span>
            <span>{formatRelativeDate(vacancy.published_at || vacancy.first_seen_at)}</span>
            {uniqueSources.length > 1 ? (
              <span
                className="source-pill dedup"
                title="Дубль схлопнут из нескольких источников"
              >
                {uniqueSources.map((s) => SOURCE_LABELS[s] || s).join(' + ')}
              </span>
            ) : (
              uniqueSources.map((s) => (
                <span key={s} className="source-pill">
                  {SOURCE_LABELS[s] || s}
                </span>
              ))
            )}
            {vacancy.status !== 'new' && (
              <span className={`status-pill ${vacancy.status}`}>
                {STATUS_LABELS[vacancy.status] || vacancy.status}
              </span>
            )}
          </div>

          <button
            type="button"
            className="card-title-btn"
            onClick={() => onOpen(vacancy.id)}
          >
            {vacancy.title}
          </button>

          {vacancy.salary_text && (
            <div className="card-salary">{vacancy.salary_text}</div>
          )}
        </div>

        <ScoreMeter
          trustScore={vacancy.trust_score}
          compatScore={vacancy.compat_score}
        />
      </div>

      <p className="card-summary">{vacancy.summary}</p>

      {chips.length > 0 && (
        <div className="flags-row">
          {chips.slice(0, 5).map((chip) => (
            <span key={chip.key} className={`flag-tag ${chip.tone}`}>
              {chip.label}
            </span>
          ))}
          {chips.length > 5 && (
            <span className="flag-tag">+{chips.length - 5}</span>
          )}
        </div>
      )}

      <div className="card-footer">
        <div className="card-actions">
          <button
            type="button"
            className={`btn btn-sm ${vacancy.status === 'applied' ? 'btn-primary' : ''}`}
            onClick={() => onStatusChange(vacancy.id, 'applied')}
          >
            <Check size={14} /> Откликнулся
          </button>
          <button
            type="button"
            className="btn btn-sm btn-ghost"
            onClick={() => onStatusChange(vacancy.id, 'saved')}
          >
            <Bookmark size={14} /> Сохранить
          </button>
          <button
            type="button"
            className="btn btn-sm btn-ghost"
            onClick={() => onStatusChange(vacancy.id, 'hidden')}
          >
            <EyeOff size={14} /> Скрыть
          </button>
          {!vacancy.company.is_hidden_placeholder && (
            <button
              type="button"
              className="btn btn-sm btn-danger-ghost"
              onClick={() => onStatusChange(vacancy.id, 'scam', true)}
              title="Пометить как скам и добавить компанию в чёрный список"
            >
              <Ban size={14} /> Бан компании
            </button>
          )}
        </div>

        {primaryUrl && !primaryUrl.startsWith('manual://') && (
          <a
            href={primaryUrl}
            target="_blank"
            rel="noopener noreferrer"
            className="btn btn-sm"
          >
            Открыть <ExternalLink size={13} />
          </a>
        )}
      </div>
    </article>
  );
}
