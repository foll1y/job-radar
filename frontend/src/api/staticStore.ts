import type {
  CompanyOut,
  CompatFlagItem,
  FilterRule,
  FlagItem,
  SourceConfig,
  SyncResponse,
  TrackerItem,
  TrackerResponse,
  VacancyDetail,
  VacancyListItem,
  VacancyListResponse,
  VacancyQueryParams,
  VacancyStatus,
} from '../types';

export const IS_STATIC_MODE = import.meta.env.VITE_STATIC_MODE === 'true';

const STORAGE_KEY = 'job_radar_static_v1';
const TRACKER_STATUSES: VacancyStatus[] = [
  'saved',
  'applied',
  'interview',
  'offer',
  'rejected',
  'ghosted',
];

interface VacancyOverride {
  status?: VacancyStatus;
  user_notes?: string;
  applied_at?: string | null;
  followup_at?: string | null;
}

interface CompanyOverride {
  is_blacklisted?: boolean;
  ghost_count_delta?: number;
  scam_reports_delta?: number;
  notes?: string;
  manual_trust_delta?: number;
}

interface LocalState {
  vacancyOverrides: Record<string, VacancyOverride>;
  companyOverrides: Record<string, CompanyOverride>;
  manualVacancies: VacancyDetail[];
  rules: FilterRule[];
  sourceEnabled: Record<string, boolean>;
  nextManualId: number;
  nextRuleId: number;
}

interface SnapshotMeta {
  generated_at: string;
  total_vacancies: number;
  total_companies: number;
}

let cachedVacancies: VacancyDetail[] | null = null;
let cachedSources: SourceConfig[] | null = null;
let cachedMeta: SnapshotMeta | null = null;

function defaultState(): LocalState {
  return {
    vacancyOverrides: {},
    companyOverrides: {},
    manualVacancies: [],
    rules: [],
    sourceEnabled: {},
    nextManualId: -1,
    nextRuleId: 1,
  };
}

function loadState(): LocalState {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return defaultState();
    const parsed = JSON.parse(raw) as Partial<LocalState>;
    return {
      ...defaultState(),
      ...parsed,
    };
  } catch {
    return defaultState();
  }
}

function saveState(state: LocalState): void {
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
  } catch {
    // ignore storage quota errors
  }
}

function clamp(v: number, lo = 0, hi = 10): number {
  return Math.round(Math.max(lo, Math.min(hi, v)) * 10) / 10;
}

async function ensureSnapshot(force = false): Promise<{
  vacancies: VacancyDetail[];
  sources: SourceConfig[];
  meta: SnapshotMeta | null;
}> {
  if (!force && cachedVacancies && cachedSources) {
    return { vacancies: cachedVacancies, sources: cachedSources, meta: cachedMeta };
  }
  const base = import.meta.env.BASE_URL || '/';
  const bust = force ? `?t=${Date.now()}` : '';
  const [vacResp, srcResp, metaResp] = await Promise.all([
    fetch(`${base}data/vacancies.json${bust}`),
    fetch(`${base}data/sources.json${bust}`),
    fetch(`${base}data/meta.json${bust}`).catch(() => null),
  ]);
  if (!vacResp.ok) throw new Error('Не удалось загрузить снимок вакансий');
  if (!srcResp.ok) throw new Error('Не удалось загрузить список источников');
  cachedVacancies = (await vacResp.json()) as VacancyDetail[];
  cachedSources = (await srcResp.json()) as SourceConfig[];
  cachedMeta = metaResp && metaResp.ok ? ((await metaResp.json()) as SnapshotMeta) : null;
  return { vacancies: cachedVacancies, sources: cachedSources, meta: cachedMeta };
}

function buildEffectiveVacancy(base: VacancyDetail, state: LocalState): VacancyDetail {
  const vo = state.vacancyOverrides[String(base.id)] || {};
  const co = state.companyOverrides[String(base.company.id)] || {};

  const ghostCount = base.company.ghost_count + (co.ghost_count_delta || 0);
  const scamReports = base.company.scam_reports + (co.scam_reports_delta || 0);
  const isBlacklisted =
    co.is_blacklisted !== undefined ? co.is_blacklisted : base.company.is_blacklisted;

  let trust = base.trust_score;
  let compat = base.compat_score;
  const redFlags: FlagItem[] = [...base.red_flags];
  const compatFlags: CompatFlagItem[] = [...base.compat_flags];

  if (co.ghost_count_delta && co.ghost_count_delta > 0) {
    trust -= 1.5 * co.ghost_count_delta;
    redFlags.push({
      code: 'company_ghosted',
      label: `Игнор по прошлым откликам (${ghostCount})`,
    });
  }
  if (isBlacklisted || scamReports > 0) {
    trust -= 5.0;
    if (!redFlags.some((f) => f.code === 'company_blacklisted')) {
      redFlags.push({
        code: 'company_blacklisted',
        label: 'Компания в чёрном списке / жалобы',
      });
    }
  }
  if (co.manual_trust_delta) {
    trust += co.manual_trust_delta;
  }

  // Clamp base scores before user stop/boost words so explicit stop-words visibly drop 10.0 cards
  trust = clamp(trust);
  compat = clamp(compat);

  const blob = `${base.title}\n${base.geo_tag}\n${base.salary_text || ''}\n${base.employment_type}\n${base.description}`.toLowerCase();
  for (const rule of state.rules) {
    const token = rule.value.trim().toLowerCase();
    if (!token || !blob.includes(token)) continue;
    if (rule.kind === 'stop_word') {
      trust -= 2.0;
      compat -= 1.5;
      redFlags.push({ code: 'user_stop_word', label: `Стоп-слово: «${rule.value}»` });
      compatFlags.push({
        code: 'user_stop_word',
        label: `Стоп-слово: «${rule.value}»`,
        positive: false,
      });
    } else if (rule.kind === 'boost_word') {
      compat += 0.7;
      compatFlags.push({
        code: 'user_boost',
        label: `Совпадение: «${rule.value}»`,
        positive: true,
      });
    }
  }

  return {
    ...base,
    trust_score: clamp(trust),
    compat_score: clamp(compat),
    red_flags: redFlags,
    compat_flags: compatFlags,
    status: vo.status ?? base.status,
    user_notes: vo.user_notes ?? base.user_notes,
    applied_at: vo.applied_at !== undefined ? vo.applied_at : base.applied_at,
    followup_at: vo.followup_at !== undefined ? vo.followup_at : base.followup_at,
    company: {
      ...base.company,
      is_blacklisted: isBlacklisted,
      ghost_count: ghostCount,
      scam_reports: scamReports,
    },
  };
}

function getAllEffective(snapshot: VacancyDetail[], state: LocalState): VacancyDetail[] {
  return [...state.manualVacancies, ...snapshot].map((v) => buildEffectiveVacancy(v, state));
}

function toListItem(v: VacancyDetail): VacancyListItem {
  const { description: _desc, source_trusted_employer: _tr, ...rest } = v;
  return rest;
}

function hasFlag(flags: CompatFlagItem[], code: string): boolean {
  return flags.some((f) => f.code === code);
}

export async function staticFetchVacancies(
  params: VacancyQueryParams,
): Promise<VacancyListResponse> {
  const { vacancies } = await ensureSnapshot();
  const state = loadState();
  let rows = getAllEffective(vacancies, state);

  const minTrust = params.min_trust ?? 0;
  const minCompat = params.min_compat ?? 0;
  rows = rows.filter((v) => v.trust_score >= minTrust && v.compat_score >= minCompat);

  if (!params.include_hidden) {
    rows = rows.filter((v) => v.status !== 'hidden' && v.status !== 'scam');
  }
  if (!params.include_blacklisted) {
    rows = rows.filter((v) => !v.company.is_blacklisted);
  }
  if (params.company_id) {
    rows = rows.filter((v) => v.company.id === params.company_id);
  }
  if (params.with_salary_only) {
    rows = rows.filter((v) => Boolean(v.salary_min || v.salary_max || v.salary_text));
  }
  if (params.fresh_days) {
    const cutoff = Date.now() - params.fresh_days * 86400_000;
    rows = rows.filter((v) => {
      const ts = new Date(v.published_at || v.first_seen_at).getTime();
      return !Number.isNaN(ts) && ts >= cutoff;
    });
  }
  if (params.geo && params.geo !== 'all') {
    rows = rows.filter((v) => v.geo_tag === params.geo);
  }
  if (params.q?.trim()) {
    const needle = params.q.trim().toLowerCase();
    rows = rows.filter(
      (v) =>
        v.title.toLowerCase().includes(needle) ||
        v.description.toLowerCase().includes(needle) ||
        v.summary.toLowerCase().includes(needle) ||
        v.company.name.toLowerCase().includes(needle),
    );
  }
  if (params.sources && params.sources.length > 0) {
    const allowed = new Set(params.sources);
    rows = rows.filter((v) => v.sources.some((s) => allowed.has(s.source)));
  }
  if (params.no_calls_only) {
    rows = rows.filter((v) => !hasFlag(v.compat_flags, 'calls_or_tracker'));
  }
  if (params.part_time_only) {
    rows = rows.filter(
      (v) =>
        ['part_time', 'project', 'contract'].includes(v.employment_type) ||
        hasFlag(v.compat_flags, 'part_time') ||
        hasFlag(v.compat_flags, 'flexible_shifts') ||
        hasFlag(v.compat_flags, 'async_chat'),
    );
  }

  const sort = params.sort || 'best';
  rows.sort((a, b) => {
    const ta = new Date(a.published_at || a.first_seen_at).getTime() || 0;
    const tb = new Date(b.published_at || b.first_seen_at).getTime() || 0;
    if (sort === 'newest') return tb - ta || b.id - a.id;
    if (sort === 'trust') return b.trust_score - a.trust_score || b.compat_score - a.compat_score;
    if (sort === 'compat') return b.compat_score - a.compat_score || b.trust_score - a.trust_score;
    if (sort === 'salary') {
      const sa = a.salary_max ?? a.salary_min ?? -1;
      const sb = b.salary_max ?? b.salary_min ?? -1;
      return sb - sa || b.compat_score - a.compat_score;
    }
    const ca = a.compat_score * 0.55 + a.trust_score * 0.45;
    const cb = b.compat_score * 0.55 + b.trust_score * 0.45;
    return cb - ca || tb - ta || b.id - a.id;
  });

  const offset = params.offset ?? 0;
  const limit = params.limit ?? 30;
  return {
    total: rows.length,
    items: rows.slice(offset, offset + limit).map(toListItem),
  };
}

export async function staticFetchVacancyDetail(id: number): Promise<VacancyDetail> {
  const { vacancies } = await ensureSnapshot();
  const state = loadState();
  const raw = [...state.manualVacancies, ...vacancies].find((v) => v.id === id);
  if (!raw) throw new Error('Вакансия не найдена');
  return buildEffectiveVacancy(raw, state);
}

export async function staticUpdateVacancyStatus(
  id: number,
  body: { status: VacancyStatus; user_notes?: string; blacklist_company?: boolean },
): Promise<VacancyDetail> {
  const { vacancies } = await ensureSnapshot();
  const state = loadState();
  const raw = [...state.manualVacancies, ...vacancies].find((v) => v.id === id);
  if (!raw) throw new Error('Вакансия не найдена');

  const key = String(id);
  const prevOv = state.vacancyOverrides[key] || {};
  const prevStatus = prevOv.status ?? raw.status;
  const nowIso = new Date().toISOString();

  const nextOv: VacancyOverride = {
    ...prevOv,
    status: body.status,
    user_notes: body.user_notes !== undefined ? body.user_notes : prevOv.user_notes,
  };
  if (body.status === 'applied' && prevStatus !== 'applied') {
    nextOv.applied_at = nowIso;
    nextOv.followup_at = new Date(Date.now() + 7 * 86400_000).toISOString();
  }
  state.vacancyOverrides[key] = nextOv;

  const compKey = String(raw.company.id);
  const prevComp = state.companyOverrides[compKey] || {};
  if (!raw.company.is_hidden_placeholder) {
    if (body.status === 'ghosted' && prevStatus !== 'ghosted') {
      state.companyOverrides[compKey] = {
        ...prevComp,
        ghost_count_delta: (prevComp.ghost_count_delta || 0) + 1,
      };
    }
    if (body.status === 'scam' && prevStatus !== 'scam') {
      state.companyOverrides[compKey] = {
        ...prevComp,
        scam_reports_delta: (prevComp.scam_reports_delta || 0) + 1,
        is_blacklisted: body.blacklist_company !== false ? true : prevComp.is_blacklisted,
      };
    } else if (body.blacklist_company === true) {
      state.companyOverrides[compKey] = { ...prevComp, is_blacklisted: true };
    }
  }

  saveState(state);
  return buildEffectiveVacancy(raw, state);
}

export async function staticImportVacancy(body: {
  url?: string;
  title?: string;
  company_name?: string;
  description?: string;
  salary_text?: string;
  status?: VacancyStatus;
}): Promise<VacancyDetail> {
  const title = (body.title || '').trim() || (body.description || '').split('\n')[0]?.slice(0, 100) || (body.url || '').trim();
  const desc = (body.description || '').trim();
  if (!title && !desc && !body.url?.trim()) {
    throw new Error('Укажите ссылку на вакансию или вставьте заголовок/текст.');
  }

  const blob = `${title}\n${desc}\n${body.salary_text || ''}`.toLowerCase();
  const state = loadState();
  const id = state.nextManualId;
  state.nextManualId -= 1;
  const nowIso = new Date().toISOString();

  let trust = 6.0;
  let compat = 5.0;
  const greenFlags: FlagItem[] = [];
  const redFlags: FlagItem[] = [];
  const compatFlags: CompatFlagItem[] = [];

  const companyName = (body.company_name || '').trim() || 'Не указана';
  if (companyName !== 'Не указана') {
    trust += 1.2;
    greenFlags.push({ code: 'named_company', label: 'Указана конкретная компания' });
  }
  if (body.salary_text?.trim()) {
    trust += 1.0;
    greenFlags.push({ code: 'has_salary', label: 'Указана вилка или ставка' });
  }
  if (desc.length >= 200) {
    trust += 0.8;
    greenFlags.push({ code: 'detailed_desc', label: 'Подробное описание задач' });
  }
  if (/(wb|wildberries|ozon).{0,60}(без опыта|от\s*1\d\d)|выкуп товаров|платное обучение|onlyfans|вебкам|дроп\b|обнал/.test(blob)) {
    trust -= 4.0;
    redFlags.push({ code: 'scam_pattern', label: 'Признаки скама или серой схемы' });
  }

  const isPartTime = /part[-_ ]?time|подработк|частичн|неполный день|freelance|фриланс|2[-–]4\s*час/.test(blob);
  if (isPartTime) {
    compat += 2.4;
    compatFlags.push({ code: 'part_time', label: 'Частичная занятость / подработка', positive: true });
  }
  if (/чат[- ]?поддерж|в чате|в чатах|тикет|без звонков|chat support|email support|модератор/.test(blob)) {
    compat += 1.8;
    compatFlags.push({ code: 'async_chat', label: 'Чаты / тикеты / модерация', positive: true });
  }
  if (/гибкий график|свободный график|вечерн|выходн|сб[-–]вс|flexible hours|flexible schedule/.test(blob)) {
    compat += 1.5;
    compatFlags.push({ code: 'flexible_shifts', label: 'Гибкий / вечерний / сменный график', positive: true });
  }
  if (!isPartTime && /5\/2|полная занятость|полный рабочий день|full[-_ ]?time/.test(blob)) {
    compat -= 2.4;
    compatFlags.push({ code: 'strict_fulltime', label: 'Полная занятость / 5/2', positive: false });
  }
  if (/холодные звонки|колл[- ]?центр|на линии|hubstaff|timedoctor|трекер экрана/.test(blob)) {
    compat -= 2.6;
    compatFlags.push({ code: 'calls_or_tracker', label: 'Звонки на линии или трекер экрана', positive: false });
  }

  const vac: VacancyDetail = {
    id,
    title: title || 'Импортированная вакансия',
    description: desc || 'Добавлено вручную в локальный трекер браузера.',
    summary: (desc || title).replace(/\s+/g, ' ').slice(0, 220),
    salary_min: null,
    salary_max: null,
    salary_currency: null,
    salary_text: body.salary_text?.trim() || null,
    employment_type: isPartTime ? 'part_time' : 'unknown',
    work_format: compatFlags.some((f) => f.code === 'async_chat') ? 'async_chat' : 'unknown',
    is_remote: true,
    geo_tag: /[а-яё]/i.test(blob) ? 'РФ / СНГ' : 'Worldwide',
    trust_score: clamp(trust),
    compat_score: clamp(compat),
    green_flags: greenFlags,
    red_flags: redFlags,
    compat_flags: compatFlags,
    skills: [],
    first_seen_at: nowIso,
    last_seen_at: nowIso,
    published_at: nowIso,
    repost_count: 1,
    status: body.status || 'saved',
    applied_at: null,
    followup_at: null,
    user_notes: '',
    source_trusted_employer: false,
    company: {
      id: -10000 + id,
      name: companyName,
      domain: null,
      is_blacklisted: false,
      ghost_count: 0,
      scam_reports: 0,
      is_hidden_placeholder: false,
    },
    sources: [
      {
        id,
        source: 'manual',
        external_id: `manual-${id}`,
        url: body.url?.trim() || `manual://${Math.abs(id)}`,
        raw_company_name: companyName,
        scraped_at: nowIso,
      },
    ],
  };

  state.manualVacancies.unshift(vac);
  saveState(state);
  return buildEffectiveVacancy(vac, state);
}

export async function staticFetchTracker(): Promise<TrackerResponse> {
  const { vacancies } = await ensureSnapshot();
  const state = loadState();
  const counts: Record<string, number> = {};
  for (const s of TRACKER_STATUSES) counts[s] = 0;

  const now = Date.now();
  let needsFollowupCount = 0;
  const items: TrackerItem[] = getAllEffective(vacancies, state)
    .filter((v) => TRACKER_STATUSES.includes(v.status))
    .map((v) => {
      counts[v.status] = (counts[v.status] || 0) + 1;
      const appliedMs = v.applied_at ? new Date(v.applied_at).getTime() : null;
      const followupMs = v.followup_at ? new Date(v.followup_at).getTime() : null;
      const daysSince = appliedMs !== null ? Math.floor((now - appliedMs) / 86400_000) : null;
      const needsFollowup = v.status === 'applied' && followupMs !== null && followupMs <= now;
      if (needsFollowup) needsFollowupCount += 1;
      return {
        ...toListItem(v),
        days_since_applied: daysSince,
        needs_followup: needsFollowup,
      };
    })
    .sort((a, b) => {
      const ta = new Date(a.applied_at || a.last_seen_at).getTime() || 0;
      const tb = new Date(b.applied_at || b.last_seen_at).getTime() || 0;
      return tb - ta || b.id - a.id;
    });

  return { counts, needs_followup_count: needsFollowupCount, items };
}

export async function staticFetchCompanies(params?: {
  q?: string;
  blacklisted_only?: boolean;
}): Promise<CompanyOut[]> {
  const { vacancies } = await ensureSnapshot();
  const state = loadState();
  const rows = getAllEffective(vacancies, state);
  const map = new Map<
    number,
    {
      comp: VacancyDetail['company'];
      count: number;
      trustSum: number;
      compatSum: number;
      lastSeen: string | null;
    }
  >();

  for (const v of rows) {
    const existing = map.get(v.company.id);
    if (!existing) {
      map.set(v.company.id, {
        comp: v.company,
        count: 1,
        trustSum: v.trust_score,
        compatSum: v.compat_score,
        lastSeen: v.last_seen_at,
      });
    } else {
      existing.count += 1;
      existing.trustSum += v.trust_score;
      existing.compatSum += v.compat_score;
      if (!existing.lastSeen || v.last_seen_at > existing.lastSeen) {
        existing.lastSeen = v.last_seen_at;
      }
    }
  }

  let out: CompanyOut[] = Array.from(map.values()).map((entry) => {
    const ov = state.companyOverrides[String(entry.comp.id)] || {};
    return {
      id: entry.comp.id,
      name: entry.comp.name,
      domain: entry.comp.domain,
      is_blacklisted: entry.comp.is_blacklisted,
      ghost_count: entry.comp.ghost_count,
      scam_reports: entry.comp.scam_reports,
      notes: ov.notes || '',
      manual_trust_delta: ov.manual_trust_delta || 0,
      is_hidden_placeholder: entry.comp.is_hidden_placeholder,
      vacancy_count: entry.count,
      avg_trust_score: Math.round((entry.trustSum / entry.count) * 10) / 10,
      avg_compat_score: Math.round((entry.compatSum / entry.count) * 10) / 10,
      last_seen_at: entry.lastSeen,
    };
  });

  if (params?.blacklisted_only) out = out.filter((c) => c.is_blacklisted);
  if (params?.q?.trim()) {
    const needle = params.q.trim().toLowerCase();
    out = out.filter((c) => c.name.toLowerCase().includes(needle));
  }
  out.sort((a, b) => Number(b.is_blacklisted) - Number(a.is_blacklisted) || b.vacancy_count - a.vacancy_count || a.name.localeCompare(b.name));
  return out;
}

export async function staticUpdateCompany(
  id: number,
  body: { is_blacklisted?: boolean; notes?: string; manual_trust_delta?: number },
): Promise<CompanyOut> {
  const state = loadState();
  const key = String(id);
  const prev = state.companyOverrides[key] || {};
  state.companyOverrides[key] = {
    ...prev,
    ...(body.is_blacklisted !== undefined ? { is_blacklisted: body.is_blacklisted } : {}),
    ...(body.notes !== undefined ? { notes: body.notes } : {}),
    ...(body.manual_trust_delta !== undefined ? { manual_trust_delta: body.manual_trust_delta } : {}),
  };
  saveState(state);
  const list = await staticFetchCompanies();
  const found = list.find((c) => c.id === id);
  if (!found) throw new Error('Компания не найдена');
  return found;
}

export async function staticFetchSources(): Promise<SourceConfig[]> {
  const { sources } = await ensureSnapshot();
  const state = loadState();
  return sources.map((s) => ({
    ...s,
    enabled: state.sourceEnabled[s.source] !== undefined ? state.sourceEnabled[s.source] : s.enabled,
  }));
}

export async function staticUpdateSource(
  source: string,
  body: { enabled?: boolean; mode?: 'free' | 'api'; api_key?: string },
): Promise<SourceConfig> {
  if (body.mode === 'api' || body.api_key) {
    throw new Error('В статическом режиме GitHub Pages живые API-ключи работают только при локальном запуске.');
  }
  const state = loadState();
  if (body.enabled !== undefined) state.sourceEnabled[source] = body.enabled;
  saveState(state);
  const list = await staticFetchSources();
  const found = list.find((s) => s.source === source);
  if (!found) throw new Error('Источник не найден');
  return found;
}

export async function staticTriggerSync(): Promise<SyncResponse> {
  const { vacancies, sources, meta } = await ensureSnapshot(true);
  const generated = meta?.generated_at
    ? new Date(meta.generated_at).toLocaleString('ru-RU')
    : 'недавно';
  return {
    total_fetched: vacancies.length,
    total_created: 0,
    total_deduplicated: 0,
    results: sources.map((s) => ({
      source: s.source,
      status: s.last_sync_status,
      fetched: s.last_sync_count,
      created: 0,
      updated: 0,
      deduplicated: 0,
      message: `Снимок от ${generated}`,
    })),
  };
}

export async function staticFetchRules(): Promise<FilterRule[]> {
  return loadState().rules;
}

export async function staticCreateRule(
  kind: 'stop_word' | 'boost_word',
  value: string,
): Promise<FilterRule> {
  const state = loadState();
  const clean = value.trim().toLowerCase();
  const existing = state.rules.find((r) => r.kind === kind && r.value.toLowerCase() === clean);
  if (existing) return existing;
  const rule: FilterRule = {
    id: state.nextRuleId++,
    kind,
    value: value.trim(),
    created_at: new Date().toISOString(),
  };
  state.rules.push(rule);
  saveState(state);
  return rule;
}

export async function staticDeleteRule(id: number): Promise<{ deleted: boolean }> {
  const state = loadState();
  state.rules = state.rules.filter((r) => r.id !== id);
  saveState(state);
  return { deleted: true };
}
