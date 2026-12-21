export type VacancyStatus =
  | 'new'
  | 'saved'
  | 'applied'
  | 'interview'
  | 'offer'
  | 'rejected'
  | 'ghosted'
  | 'hidden'
  | 'scam';

export interface FlagItem {
  code: string;
  label: string;
}

export interface CompatFlagItem {
  code: string;
  label: string;
  positive: boolean;
}

export interface VacancySource {
  id: number;
  source: string;
  external_id: string;
  url: string;
  raw_company_name: string;
  scraped_at: string;
}

export interface CompanyBrief {
  id: number;
  name: string;
  domain: string | null;
  is_blacklisted: boolean;
  ghost_count: number;
  scam_reports: number;
  is_hidden_placeholder: boolean;
}

export interface VacancyListItem {
  id: number;
  title: string;
  summary: string;
  salary_min: number | null;
  salary_max: number | null;
  salary_currency: string | null;
  salary_text: string | null;
  employment_type: string;
  work_format: string;
  is_remote: boolean;
  geo_tag: string;
  trust_score: number;
  compat_score: number;
  green_flags: FlagItem[];
  red_flags: FlagItem[];
  compat_flags: CompatFlagItem[];
  skills: string[];
  first_seen_at: string;
  last_seen_at: string;
  published_at: string | null;
  repost_count: number;
  status: VacancyStatus;
  applied_at: string | null;
  followup_at: string | null;
  user_notes: string;
  company: CompanyBrief;
  sources: VacancySource[];
}

export interface VacancyDetail extends VacancyListItem {
  description: string;
  source_trusted_employer: boolean;
}

export interface VacancyListResponse {
  total: number;
  items: VacancyListItem[];
}

export interface TrackerItem extends VacancyListItem {
  days_since_applied: number | null;
  needs_followup: boolean;
}

export interface TrackerResponse {
  counts: Record<string, number>;
  needs_followup_count: number;
  items: TrackerItem[];
}

export interface CompanyOut {
  id: number;
  name: string;
  domain: string | null;
  is_blacklisted: boolean;
  ghost_count: number;
  scam_reports: number;
  notes: string;
  manual_trust_delta: number;
  is_hidden_placeholder: boolean;
  vacancy_count: number;
  avg_trust_score: number;
  avg_compat_score: number;
  last_seen_at: string | null;
}

export interface SourceConfig {
  source: string;
  display_name: string;
  description: string;
  enabled: boolean;
  mode: 'free' | 'api';
  supports_api: boolean;
  has_api_key: boolean;
  masked_api_key: string;
  extra_config: Record<string, unknown>;
  last_sync_at: string | null;
  last_sync_status: 'never' | 'ok' | 'partial' | 'error';
  last_sync_message: string;
  last_sync_count: number;
}

export interface FilterRule {
  id: number;
  kind: 'stop_word' | 'boost_word';
  value: string;
  created_at: string;
}

export interface SourceSyncResult {
  source: string;
  status: string;
  fetched: number;
  created: number;
  updated: number;
  deduplicated: number;
  message: string;
}

export interface SyncResponse {
  total_fetched: number;
  total_created: number;
  total_deduplicated: number;
  results: SourceSyncResult[];
}

export interface VacancyQueryParams {
  q?: string;
  sources?: string[];
  min_trust?: number;
  min_compat?: number;
  with_salary_only?: boolean;
  no_calls_only?: boolean;
  part_time_only?: boolean;
  fresh_days?: number | null;
  geo?: string;
  include_hidden?: boolean;
  include_blacklisted?: boolean;
  company_id?: number | null;
  sort?: 'best' | 'newest' | 'trust' | 'compat' | 'salary';
  limit?: number;
  offset?: number;
}

export const SOURCE_LABELS: Record<string, string> = {
  hirehi: 'HireHi',
  hirify: 'Hirify',
  habr: 'Хабр',
  geekjob: 'GeekJob',
  remotejob: 'Remote-job',
  rabota: 'Rabota.ru',
  telegram: 'Telegram',
  remotive: 'Remotive',
  himalayas: 'Himalayas',
  jobicy: 'Jobicy',
  wwr: 'WWR',
  hh: 'hh.ru',
  manual: 'Импорт',
};

export const STATUS_LABELS: Record<VacancyStatus, string> = {
  new: 'Новая',
  saved: 'Сохранено',
  applied: 'Откликнулся',
  interview: 'Общаемся',
  offer: 'Оффер',
  rejected: 'Отказ',
  ghosted: 'Игнор',
  hidden: 'Скрыта',
  scam: 'Скам',
};
