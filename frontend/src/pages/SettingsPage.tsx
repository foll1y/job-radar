import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { Copy, KeyRound, Plus, RefreshCw, X } from 'lucide-react';
import {
  IS_STATIC_MODE,
  createRule,
  deleteRule,
  fetchRules,
  triggerSync,
  updateSource,
} from '../api/client';
import type { FilterRule, SourceConfig } from '../types';

interface SettingsPageProps {
  sources: SourceConfig[];
  onReloadSources: () => Promise<void>;
  onToast: (message: string, isError?: boolean) => void;
  onDataChanged: () => void;
}

const STATUS_LABEL_MAP: Record<string, string> = {
  never: 'Ещё не запускался',
  ok: 'Работает',
  partial: 'Частично',
  error: 'Ошибка',
};

export function SettingsPage({
  sources,
  onReloadSources,
  onToast,
  onDataChanged,
}: SettingsPageProps) {
  const [apiKeyDrafts, setApiKeyDrafts] = useState<Record<string, string>>({});
  const [syncingSource, setSyncingSource] = useState<string | null>(null);
  const [rules, setRules] = useState<FilterRule[]>([]);
  const [newRuleKind, setNewRuleKind] = useState<'stop_word' | 'boost_word'>('stop_word');
  const [newRuleVal, setNewRuleVal] = useState('');

  const loadRules = useCallback(async () => {
    try {
      setRules(await fetchRules());
    } catch {
      // handled elsewhere
    }
  }, []);

  useEffect(() => {
    loadRules();
  }, [loadRules]);

  const handleToggleEnabled = async (src: SourceConfig) => {
    try {
      await updateSource(src.source, { enabled: !src.enabled });
      await onReloadSources();
      onToast(`${src.display_name}: ${!src.enabled ? 'включён' : 'выключен'}`);
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Ошибка обновления', true);
    }
  };

  const handleModeChange = async (src: SourceConfig, mode: 'free' | 'api') => {
    try {
      await updateSource(src.source, { mode });
      await onReloadSources();
      onToast(`${src.display_name}: режим ${mode === 'api' ? 'API' : 'бесплатный'}`);
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Ошибка смены режима', true);
    }
  };

  const handleSaveKey = async (src: SourceConfig) => {
    const val = (apiKeyDrafts[src.source] || '').trim();
    try {
      await updateSource(src.source, { api_key: val });
      setApiKeyDrafts((prev) => ({ ...prev, [src.source]: '' }));
      await onReloadSources();
      onToast(val ? `Ключ для ${src.display_name} сохранён` : `Ключ для ${src.display_name} очищен`);
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Ошибка сохранения ключа', true);
    }
  };

  const handleSyncOne = async (source: string) => {
    setSyncingSource(source);
    try {
      const res = await triggerSync(source);
      const item = res.results[0];
      await onReloadSources();
      onDataChanged();
      if (item && item.status === 'error') {
        onToast(`${source}: ${item.message}`, true);
      } else {
        onToast(
          `${source}: получено ${item?.fetched ?? 0}, новых ${item?.created ?? 0}, дублей ${item?.deduplicated ?? 0}`,
        );
      }
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Ошибка сбора', true);
    } finally {
      setSyncingSource(null);
    }
  };

  const copyWebhook = async (path: string) => {
    const full = `${window.location.origin}${path}`;
    try {
      await navigator.clipboard.writeText(full);
      onToast('Webhook URL скопирован');
    } catch {
      onToast(full);
    }
  };

  const handleAddRule = async (e: FormEvent) => {
    e.preventDefault();
    if (!newRuleVal.trim()) return;
    try {
      await createRule(newRuleKind, newRuleVal.trim());
      setNewRuleVal('');
      await loadRules();
      onDataChanged();
      onToast('Правило добавлено — оценки пересчитаны');
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Ошибка добавления правила', true);
    }
  };

  const handleDeleteRule = async (id: number) => {
    try {
      await deleteRule(id);
      await loadRules();
      onDataChanged();
      onToast('Правило удалено — оценки пересчитаны');
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Ошибка удаления', true);
    }
  };

  const stopWords = rules.filter((r) => r.kind === 'stop_word');
  const boostWords = rules.filter((r) => r.kind === 'boost_word');

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">Источники и правила</h1>
          <p className="page-subtitle">
            Работают в бесплатном режиме из коробки; для Hirify, HireHi и hh.ru можно подключить официальные API-ключи и вебхуки
          </p>
        </div>
      </div>

      {IS_STATIC_MODE && (
        <div
          className="active-company-banner"
          style={{ marginBottom: 18, lineHeight: 1.5, fontWeight: 500 }}
        >
          <span>
            <strong>Статический режим GitHub Pages:</strong> лента загружается из обновляемого снимка, а статусы откликов, заметки, чёрный список, импорт и стоп-слова сохраняются локально в твоём браузере. Для подключения живых API-ключей (Hirify Plus / HireHi PRO / hh.ru) и вебхуков запусти проект локально через <code>./start.sh</code>.
          </span>
        </div>
      )}

      <div className="source-grid">
        {sources.map((src) => {
          const isWebhookSource = src.source === 'hirify' || src.source === 'hirehi';
          const webhookPath = `/api/webhooks/${src.source}`;
          return (
            <article key={src.source} className="source-card">
              <div className="source-card-head">
                <div style={{ minWidth: 0 }}>
                  <h2 className="source-name">{src.display_name}</h2>
                  <p className="source-desc">{src.description}</p>
                </div>
                <button
                  type="button"
                  role="switch"
                  aria-checked={src.enabled}
                  aria-label={`Включить ${src.display_name}`}
                  className={`toggle ${src.enabled ? 'on' : ''}`}
                  onClick={() => handleToggleEnabled(src)}
                >
                  <span className="toggle-knob" />
                </button>
              </div>

              <div
                className={`source-status-line ${
                  src.last_sync_status === 'error'
                    ? 'error'
                    : src.last_sync_status === 'ok'
                      ? 'ok'
                      : ''
                }`}
              >
                <strong>{STATUS_LABEL_MAP[src.last_sync_status] || src.last_sync_status}</strong>
                {src.last_sync_count > 0 ? ` · ${src.last_sync_count} вак.` : ''}
                {src.last_sync_message ? ` — ${src.last_sync_message}` : ''}
              </div>

              {src.supports_api && (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                  <div className="inline-row" style={{ justifyContent: 'space-between' }}>
                    <span style={{ fontSize: 12.5, color: 'var(--text-secondary)', fontWeight: 600 }}>
                      Режим работы:
                    </span>
                    <div className="mode-switch">
                      <button
                        type="button"
                        className={`mode-btn ${src.mode === 'free' ? 'active' : ''}`}
                        onClick={() => handleModeChange(src, 'free')}
                      >
                        Бесплатный
                      </button>
                      <button
                        type="button"
                        className={`mode-btn ${src.mode === 'api' ? 'active' : ''}`}
                        onClick={() => handleModeChange(src, 'api')}
                      >
                        API
                      </button>
                    </div>
                  </div>

                  <div className="inline-row">
                    <div className="input-icon-wrap" style={{ flex: 1 }}>
                      <KeyRound size={14} className="input-icon" />
                      <input
                        type="password"
                        className="input"
                        style={{ padding: '6px 9px 6px 30px', fontSize: 12.5 }}
                        placeholder={
                          src.has_api_key
                            ? `Сохранён: ${src.masked_api_key}`
                            : 'Вставьте API-ключ (опционально)'
                        }
                        value={apiKeyDrafts[src.source] || ''}
                        onChange={(e) =>
                          setApiKeyDrafts((prev) => ({
                            ...prev,
                            [src.source]: e.target.value,
                          }))
                        }
                      />
                    </div>
                    <button
                      type="button"
                      className="btn btn-sm"
                      onClick={() => handleSaveKey(src)}
                    >
                      Сохранить
                    </button>
                  </div>
                </div>
              )}

              {isWebhookSource && (
                <div className="webhook-box" title="URL для доставки новых вакансий по вебхуку">
                  <span>POST {webhookPath}</span>
                  <button
                    type="button"
                    className="btn btn-ghost btn-sm"
                    style={{ padding: '2px 6px' }}
                    onClick={() => copyWebhook(webhookPath)}
                    aria-label="Скопировать webhook URL"
                  >
                    <Copy size={13} />
                  </button>
                </div>
              )}

              <div className="inline-row" style={{ justifyContent: 'space-between', marginTop: 'auto' }}>
                <span style={{ fontSize: 12, color: 'var(--text-muted)' }}>
                  {src.last_sync_at
                    ? `Обновлено: ${new Date(src.last_sync_at).toLocaleTimeString('ru-RU', {
                        hour: '2-digit',
                        minute: '2-digit',
                      })}`
                    : 'Синхронизация не выполнялась'}
                </span>
                <button
                  type="button"
                  className="btn btn-sm"
                  disabled={syncingSource === src.source}
                  onClick={() => handleSyncOne(src.source)}
                >
                  <RefreshCw
                    size={13}
                    className={syncingSource === src.source ? 'spin' : ''}
                  />
                  Запустить
                </button>
              </div>
            </article>
          );
        })}
      </div>

      <section className="rules-card">
        <h2 style={{ margin: 0, fontSize: 17, fontWeight: 800 }}>
          Свои стоп-слова и буст-слова
        </h2>
        <p style={{ margin: '4px 0 12px', fontSize: 13, color: 'var(--text-secondary)' }}>
          Стоп-слова штрафуют Trust и Compat, буст-слова поднимают совместимость. При изменении все карточки пересчитываются мгновенно.
        </p>

        <form className="inline-row" onSubmit={handleAddRule}>
          <select
            className="select"
            style={{ width: 'auto' }}
            value={newRuleKind}
            onChange={(e) => setNewRuleKind(e.target.value as 'stop_word' | 'boost_word')}
          >
            <option value="stop_word">Стоп-слово</option>
            <option value="boost_word">Буст-слово</option>
          </select>
          <input
            className="input"
            style={{ width: 'min(300px, 100%)' }}
            placeholder="Например: крипта, ставка, тикеты, ночные…"
            value={newRuleVal}
            onChange={(e) => setNewRuleVal(e.target.value)}
          />
          <button type="submit" className="btn btn-primary btn-sm">
            <Plus size={14} /> Добавить
          </button>
        </form>

        <div className="rules-columns">
          <div>
            <h3 className="drawer-section-title">Стоп-слова ({stopWords.length})</h3>
            <div className="chip-grid">
              {stopWords.length === 0 ? (
                <span style={{ fontSize: 12.5, color: 'var(--text-muted)' }}>Пока не задано</span>
              ) : (
                stopWords.map((r) => (
                  <span key={r.id} className="rule-chip stop">
                    {r.value}
                    <button
                      type="button"
                      onClick={() => handleDeleteRule(r.id)}
                      aria-label={`Удалить стоп-слово ${r.value}`}
                    >
                      <X size={12} />
                    </button>
                  </span>
                ))
              )}
            </div>
          </div>

          <div>
            <h3 className="drawer-section-title">Буст-слова ({boostWords.length})</h3>
            <div className="chip-grid">
              {boostWords.length === 0 ? (
                <span style={{ fontSize: 12.5, color: 'var(--text-muted)' }}>Пока не задано</span>
              ) : (
                boostWords.map((r) => (
                  <span key={r.id} className="rule-chip boost">
                    {r.value}
                    <button
                      type="button"
                      onClick={() => handleDeleteRule(r.id)}
                      aria-label={`Удалить буст-слово ${r.value}`}
                    >
                      <X size={12} />
                    </button>
                  </span>
                ))
              )}
            </div>
          </div>
        </div>
      </section>
    </div>
  );
}
