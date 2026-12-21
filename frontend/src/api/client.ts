import type {
  CompanyOut,
  FilterRule,
  SourceConfig,
  SyncResponse,
  TrackerResponse,
  VacancyDetail,
  VacancyListResponse,
  VacancyQueryParams,
  VacancyStatus,
} from '../types';
import {
  IS_STATIC_MODE,
  staticCreateRule,
  staticDeleteRule,
  staticFetchCompanies,
  staticFetchRules,
  staticFetchSources,
  staticFetchTracker,
  staticFetchVacancies,
  staticFetchVacancyDetail,
  staticImportVacancy,
  staticTriggerSync,
  staticUpdateCompany,
  staticUpdateSource,
  staticUpdateVacancyStatus,
} from './staticStore';

export { IS_STATIC_MODE };

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(path, {
    headers: {
      'Content-Type': 'application/json',
      ...(init?.headers || {}),
    },
    ...init,
  });
  if (!resp.ok) {
    let detail = `Ошибка ${resp.status}`;
    try {
      const data = await resp.json();
      if (data?.detail) detail = String(data.detail);
    } catch {
      // ignore non-json error body
    }
    throw new Error(detail);
  }
  return (await resp.json()) as T;
}

export function fetchVacancies(params: VacancyQueryParams): Promise<VacancyListResponse> {
  if (IS_STATIC_MODE) return staticFetchVacancies(params);
  const qs = new URLSearchParams();
  if (params.q?.trim()) qs.set('q', params.q.trim());
  if (params.sources && params.sources.length > 0) qs.set('sources', params.sources.join(','));
  if (params.min_trust && params.min_trust > 0) qs.set('min_trust', String(params.min_trust));
  if (params.min_compat && params.min_compat > 0) qs.set('min_compat', String(params.min_compat));
  if (params.with_salary_only) qs.set('with_salary_only', 'true');
  if (params.no_calls_only) qs.set('no_calls_only', 'true');
  if (params.part_time_only) qs.set('part_time_only', 'true');
  if (params.fresh_days) qs.set('fresh_days', String(params.fresh_days));
  if (params.geo && params.geo !== 'all') qs.set('geo', params.geo);
  if (params.include_hidden) qs.set('include_hidden', 'true');
  if (params.include_blacklisted) qs.set('include_blacklisted', 'true');
  if (params.company_id) qs.set('company_id', String(params.company_id));
  qs.set('sort', params.sort || 'best');
  qs.set('limit', String(params.limit ?? 30));
  qs.set('offset', String(params.offset ?? 0));
  return request<VacancyListResponse>(`/api/vacancies?${qs.toString()}`);
}

export function fetchVacancyDetail(id: number): Promise<VacancyDetail> {
  if (IS_STATIC_MODE) return staticFetchVacancyDetail(id);
  return request<VacancyDetail>(`/api/vacancies/${id}`);
}

export function updateVacancyStatus(
  id: number,
  body: { status: VacancyStatus; user_notes?: string; blacklist_company?: boolean },
): Promise<VacancyDetail> {
  if (IS_STATIC_MODE) return staticUpdateVacancyStatus(id, body);
  return request<VacancyDetail>(`/api/vacancies/${id}/status`, {
    method: 'PATCH',
    body: JSON.stringify(body),
  });
}

export function importVacancy(body: {
  url?: string;
  title?: string;
  company_name?: string;
  description?: string;
  salary_text?: string;
  status?: VacancyStatus;
}): Promise<VacancyDetail> {
  if (IS_STATIC_MODE) return staticImportVacancy(body);
  return request<VacancyDetail>('/api/vacancies/import', {
    method: 'POST',
    body: JSON.stringify(body),
  });
}

export function fetchTracker(): Promise<TrackerResponse> {
  if (IS_STATIC_MODE) return staticFetchTracker();
  return request<TrackerResponse>('/api/tracker');
}

export function fetchCompanies(params?: { q?: string; blacklisted_only?: boolean }): Promise<CompanyOut[]> {
  if (IS_STATIC_MODE) return staticFetchCompanies(params);
  const qs = new URLSearchParams();
  if (params?.q?.trim()) qs.set('q', params.q.trim());
  if (params?.blacklisted_only) qs.set('blacklisted_only', 'true');
  const suffix = qs.toString() ? `?${qs.toString()}` : '';
  return request<CompanyOut[]>(`/api/companies${suffix}`);
}

export function updateCompany(
  id: number,
  body: { is_blacklisted?: boolean; notes?: string; manual_trust_delta?: number },
): Promise<CompanyOut> {
  if (IS_STATIC_MODE) return staticUpdateCompany(id, body);
  return request<CompanyOut>(`/api/companies/${id}`, {
    method: 'PATCH',
    body: JSON.stringify(body),
  });
}

export function fetchSources(): Promise<SourceConfig[]> {
  if (IS_STATIC_MODE) return staticFetchSources();
  return request<SourceConfig[]>('/api/sources');
}

export function updateSource(
  source: string,
  body: { enabled?: boolean; mode?: 'free' | 'api'; api_key?: string },
): Promise<SourceConfig> {
  if (IS_STATIC_MODE) return staticUpdateSource(source, body);
  return request<SourceConfig>(`/api/sources/${source}`, {
    method: 'PATCH',
    body: JSON.stringify(body),
  });
}

export function triggerSync(source?: string): Promise<SyncResponse> {
  if (IS_STATIC_MODE) return staticTriggerSync();
  const qs = source ? `?source=${encodeURIComponent(source)}` : '';
  return request<SyncResponse>(`/api/sync${qs}`, { method: 'POST' });
}

export function fetchRules(): Promise<FilterRule[]> {
  if (IS_STATIC_MODE) return staticFetchRules();
  return request<FilterRule[]>('/api/rules');
}

export function createRule(kind: 'stop_word' | 'boost_word', value: string): Promise<FilterRule> {
  if (IS_STATIC_MODE) return staticCreateRule(kind, value);
  return request<FilterRule>('/api/rules', {
    method: 'POST',
    body: JSON.stringify({ kind, value }),
  });
}

export function deleteRule(id: number): Promise<{ deleted: boolean }> {
  if (IS_STATIC_MODE) return staticDeleteRule(id);
  return request<{ deleted: boolean }>(`/api/rules/${id}`, { method: 'DELETE' });
}
