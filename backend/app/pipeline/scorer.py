from dataclasses import dataclass, field
from datetime import datetime, timezone
import re
from typing import Any

from app.models import Company, FilterRule, Vacancy
from app.pipeline.normalizer import ensure_utc


@dataclass
class ScoreResult:
    trust_score: float
    compat_score: float
    green_flags: list[dict[str, str]] = field(default_factory=list)
    red_flags: list[dict[str, str]] = field(default_factory=list)
    compat_flags: list[dict[str, Any]] = field(default_factory=list)


_SCAM_MARKETPLACE = re.compile(
    r"(менеджер\s+(?:wb|wildberries|ozon|маркетплейс)).{0,80}(без опыта|от\s*1\d\d|доход с первого дня)",
    re.I | re.S,
)
_SCAM_ADULT_CHAT = re.compile(
    r"(брачн\w*|общение с иностранцами|переписк\w* с иностранцами|анкеты девушек|вебкам|onlyfans|секстинг|dating chat operator|chatter for onlyfans)",
    re.I,
)
_SCAM_CRYPTO_DROP = re.compile(
    r"(p2p\s*арбитраж|арбитраж крипт|дроп\b|обнал|выкуп товаров|лайки за деньги|платное обучение|предоплата за доступ)",
    re.I,
)
_SCAM_TYPING_RE = re.compile(
    r"(перепечатк\w*.{0,45}(?:текст|рукопис|скан|word|страниц)|наборщик\w*\s+текст|набор текста на дому|оцифровк\w*\s+текст)",
    re.I | re.S,
)
_SCAM_FAKE_REVIEWS_RE = re.compile(
    r"(написани\w*\s+отзыв\w*\s+за\s+деньги|платные отзывы|выкуп\w*\s+(?:wb|wildberries|ozon|товар)|задания за лайки)",
    re.I,
)
_PART_TIME_EXPLICIT_RE = re.compile(
    r"(подработк|частичная занятость|неполный день|2[-–]4\s*часа|3[-–]4\s*часа|4\s*часа в день|10[-–]20\s*(?:hours|hrs)|15[-–]20\s*(?:hours|hrs)|20\s*(?:hours|hrs)\s*(?:per|a|/)\s*week|part[-_ ]?time|parttime|freelance|фриланс|проектная работа|project[- ]based|independent contractor|contract (?:role|position)|1099\b|temporary (?:role|position))",
    re.I,
)
_ASYNC_CHAT_STRONG_RE = re.compile(
    r"(чат[- ]?поддерж|в чате|в чатах|поддержка в чатах|только чат|только переписк|без звонков|обработк\w*\s+тикет|тикет[- ]?систем|chat support|email support|non[- ]?voice|no phone calls|written support|support tickets|zendesk|intercom|freshdesk|модератор|модерация|content moderat)",
    re.I,
)
_SUPPORT_ROLE_TITLE_RE = re.compile(
    r"(техподдерж|техническ\w*\s+поддерж|саппорт|чат[- ]?поддерж|customer support|technical support|product support|support specialist|support representative|support engineer|support analyst|helpdesk|service desk|модератор|moderator|\bqa\b|тестировщик|data entry|оператор чата|ассистент|assistant)",
    re.I,
)
_FLEX_SCHEDULE_RE = re.compile(
    r"(гибкий график|свободный график|удобный график|вечерн\w*\s+(?:смен|время|график)|ночн\w*\s+смен|по выходным|выходные дни|сб[-–]вс|\b2/2\b|сменный график|flexible hours|flexible schedule|set your own hours|own schedule|choose your (?:own )?(?:hours|shifts)|evening shift|night shift|weekend shift|weekends only)",
    re.I,
)
_HIGH_COMMITMENT_TITLE_RE = re.compile(
    r"\b(?:head of|director|vp|vice president|chief|c-level|principal|staff engineer|account executive|sales executive|inside sales|business development|sales manager|construction manager|team lead|руководитель|директор|тимлид|начальник)\b",
    re.I,
)
_HOURLY_PAY_RE = re.compile(
    r"(почасов|за час|за смену|за задачу|сдельн|/hr\b|/hour\b|per hour|hourly)",
    re.I,
)
_STRICT_FULLTIME_RE = re.compile(
    r"(5/2|с\s*9\s*до\s*18|9:00\s*[-–]\s*18:00|с\s*10\s*до\s*19|полный рабочий день|полная занятость|full[-_ ]?time|fulltime)",
    re.I,
)
_CALLS_TRACKER_RE = re.compile(
    r"(холодные звонки|исходящие звонки|на линии|колл[- ]?центр|call[- ]?центр|телефонные продажи|phone support|inbound calls|cold calling|hubstaff|timedoctor|time doctor|трекер экрана|мониторинг экрана|веб[- ]?камер\w*\s+весь день)",
    re.I,
)
_GEO_RESTRICTED_RE = re.compile(
    r"(в офисе|\bгибрид\b|\bonsite\b|\bhybrid\b|us only|usa only|us[- ]only|us[- ]remote|authorized to work in the us|must reside in the us|uk only|remote \(us\)|remote \(usa\)|remote \(uk\)|remote \(united_kingdom\)|remote \(philippines\))",
    re.I,
)


def _clamp(value: float, low: float = 0.0, high: float = 10.0) -> float:
    return round(max(low, min(high, value)), 1)


def score_vacancy(
    vacancy: Vacancy,
    company: Company,
    rules: list[FilterRule],
    recent_company_vacancy_count: int = 0,
    now: datetime | None = None,
) -> ScoreResult:
    now_utc = ensure_utc(now) or datetime.now(timezone.utc)
    title_low = (vacancy.title or "").lower()
    body_low = (vacancy.description or "").lower()
    blob = f"{title_low}\n{(vacancy.geo_tag or '').lower()}\n{(vacancy.salary_text or '').lower()}\n{vacancy.employment_type}\n{body_low}"

    trust = 6.0
    compat = 5.0
    green: list[dict[str, str]] = []
    red: list[dict[str, str]] = []
    compat_flags: list[dict[str, Any]] = []

    # ---- TRUST SCORE ----
    if company.is_hidden_placeholder:
        trust -= 0.5
        red.append({"code": "hirify_hidden_company", "label": "Компания скрыта до Hirify Plus"})
    elif company.normalized_name not in ("__unknown__", "__hidden_hirify__", ""):
        trust += 1.2
        green.append({"code": "named_company", "label": "Указана конкретная компания"})

    if vacancy.source_trusted_employer or company.domain:
        trust += 0.8
        green.append({"code": "verified_employer", "label": "Подтверждённый работодатель / домен"})

    has_salary = bool(vacancy.salary_min or vacancy.salary_max or vacancy.salary_text)
    if has_salary:
        trust += 1.0
        green.append({"code": "has_salary", "label": "Указана вилка или ставка"})

    if len(vacancy.description or "") >= 220:
        trust += 0.8
        green.append({"code": "detailed_desc", "label": "Подробное описание задач"})

    pub = ensure_utc(vacancy.published_at)
    repost_cnt = vacancy.repost_count or 1
    age_days = (now_utc - pub).days if pub else None
    if age_days is not None and age_days <= 7 and repost_cnt == 1:
        trust += 0.5
        green.append({"code": "fresh_post", "label": "Свежая публикация (до 7 дней)"})
    elif age_days is not None and age_days > 45:
        trust -= 2.0
        red.append({"code": "stale_vacancy", "label": f"Висит больше 45 дней ({age_days} дн.)"})

    if repost_cnt >= 3:
        trust -= 2.5
        red.append({"code": "frequent_reposts", "label": f"Перепубликована {repost_cnt} раз"})

    # Scam / gray-scheme heuristics
    if (
        "без опыта" in blob
        and vacancy.salary_currency == "RUB"
        and max(vacancy.salary_min or 0, vacancy.salary_max or 0) >= 120000
    ):
        trust -= 4.0
        red.append({"code": "scam_no_exp_high_pay", "label": "Аномальная ЗП «без опыта» (120к+ ₽)"})

    if _SCAM_MARKETPLACE.search(blob):
        trust -= 4.0
        red.append({"code": "scam_marketplace_cards", "label": "Паттерн скама: менеджер WB/Ozon без опыта"})

    if _SCAM_ADULT_CHAT.search(blob):
        trust -= 4.0
        red.append({"code": "scam_adult_chat", "label": "Риск серого/адалт чат-агентства"})

    if _SCAM_CRYPTO_DROP.search(blob):
        trust -= 4.0
        red.append({"code": "scam_crypto_drop", "label": "Признаки крипта/дроп/предоплата"})

    if _SCAM_TYPING_RE.search(blob):
        trust -= 4.5
        red.append({"code": "scam_typing_job", "label": "Классический скам: перепечатка / набор текста"})

    if _SCAM_FAKE_REVIEWS_RE.search(blob):
        trust -= 4.0
        red.append({"code": "scam_fake_reviews", "label": "Риск скама: платные отзывы / выкупы"})

    if (company.name or "").strip().lower().startswith(("рекрутер ", "частный рекрутер")):
        trust -= 0.8
        red.append({"code": "private_recruiter", "label": "Частный рекрутер / посредник"})

    if (
        (company.normalized_name == "__unknown__" and not company.domain)
        and re.search(r"@[a-z0-9_]{5,}|t\.me/", blob)
    ):
        trust -= 2.5
        red.append({"code": "anon_tg_only", "label": "Нет компании, контакт только в Telegram"})

    if not company.is_hidden_placeholder and recent_company_vacancy_count >= 8:
        trust -= 1.5
        red.append({"code": "high_volume_hiring", "label": f"Массовый найм ({recent_company_vacancy_count} вак. за неделю)"})

    ghost_cnt = company.ghost_count or 0
    if ghost_cnt > 0:
        trust -= 1.5 * ghost_cnt
        red.append({"code": "company_ghosted", "label": f"Игнор по прошлым откликам ({ghost_cnt})"})

    if (company.scam_reports or 0) > 0 or bool(company.is_blacklisted):
        trust -= 5.0
        red.append({"code": "company_blacklisted", "label": "Компания в чёрном списке / жалобы"})

    # ---- COMPAT SCORE ----
    is_true_part_time = vacancy.employment_type == "part_time" or bool(
        _PART_TIME_EXPLICIT_RE.search(title_low) or _PART_TIME_EXPLICIT_RE.search(body_low)
    )
    if is_true_part_time:
        compat += 2.4
        compat_flags.append({"code": "part_time", "label": "Частичная занятость / подработка", "positive": True})
    elif vacancy.employment_type in ("project", "contract"):
        compat += 1.6
        compat_flags.append({"code": "part_time", "label": "Контракт / проектная занятость", "positive": True})

    if (
        vacancy.work_format == "async_chat"
        or _ASYNC_CHAT_STRONG_RE.search(title_low)
        or _ASYNC_CHAT_STRONG_RE.search(body_low)
    ):
        compat += 1.8
        compat_flags.append({"code": "async_chat", "label": "Чаты / тикеты / модерация", "positive": True})

    is_high_commitment = bool(_HIGH_COMMITMENT_TITLE_RE.search(title_low))
    if not is_high_commitment and _SUPPORT_ROLE_TITLE_RE.search(title_low):
        compat += 0.9
        compat_flags.append({"code": "sidegig_role", "label": "Профильная роль (поддержка / QA / ассистент)", "positive": True})

    has_flex = vacancy.work_format in ("flexible", "shifts") or bool(_FLEX_SCHEDULE_RE.search(blob))
    if has_flex:
        compat += 1.5
        compat_flags.append({"code": "flexible_shifts", "label": "Гибкий / вечерний / сменный график", "positive": True})

    if _HOURLY_PAY_RE.search(blob):
        compat += 0.8
        compat_flags.append({"code": "hourly_pay", "label": "Почасовая / сдельная оплата", "positive": True})

    if vacancy.is_remote and vacancy.geo_tag in ("Worldwide", "РФ / СНГ"):
        compat += 0.5
        compat_flags.append({"code": "remote_confirmed", "label": f"Удалёнка ({vacancy.geo_tag})", "positive": True})

    if not is_true_part_time and (
        vacancy.employment_type == "full_time" or _STRICT_FULLTIME_RE.search(blob)
    ):
        compat -= 2.0 if has_flex else 2.6
        compat_flags.append({"code": "strict_fulltime", "label": "Полная занятость / 5/2", "positive": False})

    if is_high_commitment:
        compat -= 2.2
        compat_flags.append({"code": "role_high_commitment", "label": "Руководящая / sales-роль (сложно совмещать)", "positive": False})

    if _CALLS_TRACKER_RE.search(blob):
        compat -= 2.6
        compat_flags.append({"code": "calls_or_tracker", "label": "Звонки на линии или трекер экрана", "positive": False})

    if (
        not vacancy.is_remote
        or vacancy.geo_tag in ("US / Americas", "USA")
        or _GEO_RESTRICTED_RE.search(blob)
    ):
        compat -= 2.0
        compat_flags.append({"code": "geo_or_office_limit", "label": "Ограничение по гео / офис / гибрид", "positive": False})

    # ---- USER FILTER RULES ----
    # Clamp base scores before applying user stop-words so explicit user rules always visibly reduce 10.0 cards
    trust = _clamp(trust)
    compat = _clamp(compat)
    for rule in rules:
        token = rule.value.strip().lower()
        if not token or token not in blob:
            continue
        if rule.kind == "stop_word":
            trust -= 2.0
            compat -= 1.5
            red.append({"code": "user_stop_word", "label": f"Стоп-слово: «{rule.value}»"})
            compat_flags.append({"code": "user_stop_word", "label": f"Стоп-слово: «{rule.value}»", "positive": False})
        elif rule.kind == "boost_word":
            compat += 0.7
            compat_flags.append({"code": "user_boost", "label": f"Совпадение: «{rule.value}»", "positive": True})

    trust += company.manual_trust_delta or 0.0

    return ScoreResult(
        trust_score=_clamp(trust),
        compat_score=_clamp(compat),
        green_flags=green,
        red_flags=red,
        compat_flags=compat_flags,
    )
