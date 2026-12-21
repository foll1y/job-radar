from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

from rapidfuzz import fuzz
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Company, FilterRule, Vacancy, VacancySource, utcnow
from app.pipeline.normalizer import (
    HIDDEN_COMPANY_PLACEHOLDER,
    clean_html,
    detect_employment_and_format,
    detect_geo,
    ensure_utc,
    is_hidden_company,
    make_summary,
    normalize_company_name,
    normalize_title,
    parse_salary,
)
from app.pipeline.scorer import score_vacancy


@dataclass
class RawVacancy:
    source: str
    external_id: str
    url: str
    title: str
    company_name: str = ""
    company_domain: str | None = None
    description: str = ""
    salary_text: str | None = None
    salary_min: int | float | None = None
    salary_max: int | float | None = None
    salary_currency: str | None = None
    employment_type: str | None = None
    is_remote: bool = True
    geo_raw: str | None = None
    skills: list[str] = field(default_factory=list)
    published_at: datetime | None = None
    source_trusted_employer: bool = False
    is_hidden_company_placeholder: bool = False


@dataclass
class IngestStats:
    created: int = 0
    updated: int = 0
    deduplicated: int = 0
    last_vacancy_id: int | None = None


def _extract_domain(raw_domain: str | None, url: str) -> str | None:
    if raw_domain:
        d = raw_domain.strip().lower()
        if d and "." in d:
            return d.removeprefix("www.")
    try:
        host = (urlparse(url).hostname or "").lower().removeprefix("www.")
    except ValueError:
        return None
    # Skip job board domains themselves
    board_hosts = (
        "hh.ru",
        "hirehi.ru",
        "hirify.me",
        "habr.com",
        "career.habr.com",
        "remotive.com",
        "himalayas.app",
        "jobicy.com",
        "weworkremotely.com",
        "t.me",
        "reddit.com",
    )
    if not host or any(host == b or host.endswith("." + b) for b in board_hosts):
        return None
    return host


def _get_or_create_company(
    db: Session,
    raw_name: str,
    domain: str | None,
    is_hidden_placeholder: bool,
) -> Company:
    if is_hidden_placeholder or (raw_name and "company hidden" in raw_name.lower()):
        norm = "__hidden_hirify__"
        display = HIDDEN_COMPANY_PLACEHOLDER
        hidden_flag = True
    elif is_hidden_company(raw_name):
        norm = "__unknown__"
        display = "Не указана"
        hidden_flag = False
    else:
        norm = normalize_company_name(raw_name)
        display = raw_name.strip()
        hidden_flag = False

    company = db.scalar(select(Company).where(Company.normalized_name == norm))
    if company is None:
        company = Company(
            name=display,
            normalized_name=norm,
            domain=domain if not hidden_flag else None,
            is_hidden_placeholder=hidden_flag,
        )
        db.add(company)
        db.flush()
    elif domain and not company.domain and not hidden_flag:
        company.domain = domain
    return company


def _recent_company_count(db: Session, company_id: int, now: datetime) -> int:
    cutoff = now - timedelta(days=7)
    return int(
        db.scalar(
            select(func.count(Vacancy.id)).where(
                Vacancy.company_id == company_id,
                Vacancy.first_seen_at >= cutoff,
            )
        )
        or 0
    )


def _apply_scores(
    vacancy: Vacancy,
    company: Company,
    rules: list[FilterRule],
    recent_count: int,
    now: datetime,
) -> None:
    res = score_vacancy(vacancy, company, rules, recent_company_vacancy_count=recent_count, now=now)
    vacancy.trust_score = res.trust_score
    vacancy.compat_score = res.compat_score
    vacancy.green_flags = res.green_flags
    vacancy.red_flags = res.red_flags
    vacancy.compat_flags = res.compat_flags


def _enrich_vacancy(
    vac: Vacancy,
    description: str,
    s_min: int | None,
    s_max: int | None,
    s_curr: str | None,
    s_text: str | None,
    skills: list[str],
    trusted: bool,
    pub_at: datetime | None,
    now: datetime,
) -> None:
    if len(description) > len(vac.description or ""):
        vac.description = description
        vac.summary = make_summary(vac.title, description)
    if not vac.salary_text and s_text:
        vac.salary_text = s_text
    if vac.salary_min is None and s_min is not None:
        vac.salary_min = s_min
    if vac.salary_max is None and s_max is not None:
        vac.salary_max = s_max
    if not vac.salary_currency and s_curr:
        vac.salary_currency = s_curr
    if skills:
        merged = list(dict.fromkeys([*(vac.skills or []), *skills]))
        vac.skills = merged[:20]
    if trusted:
        vac.source_trusted_employer = True
    if pub_at:
        old_pub = ensure_utc(vac.published_at)
        if old_pub is None or pub_at > old_pub:
            vac.published_at = pub_at
    vac.last_seen_at = now


def ingest_raw_vacancies(
    db: Session,
    items: list[RawVacancy],
    status_on_create: str = "new",
) -> IngestStats:
    stats = IngestStats()
    if not items:
        return stats

    now = utcnow()
    rules = list(db.scalars(select(FilterRule)).all())
    cutoff_dedup = now - timedelta(days=60)

    # Pre-cache recent vacancies for fast cross-source dedup
    recent_vacancies = list(
        db.scalars(select(Vacancy).where(Vacancy.last_seen_at >= cutoff_dedup)).all()
    )
    company_cache: dict[int, Company] = {}
    for c in db.scalars(select(Company)).all():
        company_cache[c.id] = c

    for raw in items:
        title = (raw.title or "").strip()
        if not title or not raw.url:
            continue

        desc = clean_html(raw.description)
        norm_title = normalize_title(title)
        if not norm_title:
            continue

        s_min, s_max, s_curr, s_text = parse_salary(
            raw.salary_text, raw.salary_min, raw.salary_max, raw.salary_currency
        )
        geo_tag = detect_geo(raw.geo_raw, f"{title} {desc}")
        emp_type, work_format = detect_employment_and_format(title, desc, raw.employment_type)
        domain = _extract_domain(raw.company_domain, raw.url)
        pub_at = ensure_utc(raw.published_at) or now
        clean_skills = [s.strip() for s in (raw.skills or []) if s and s.strip()][:20]

        company = _get_or_create_company(
            db, raw.company_name, domain, raw.is_hidden_company_placeholder
        )
        company_cache[company.id] = company

        # 1. Exact (source, external_id) match
        existing_src = db.scalar(
            select(VacancySource).where(
                VacancySource.source == raw.source,
                VacancySource.external_id == str(raw.external_id),
            )
        )
        if existing_src is not None:
            vac = existing_src.vacancy
            old_pub = ensure_utc(vac.published_at)
            if old_pub and pub_at and (pub_at - old_pub).days > 5:
                vac.repost_count += 1
            _enrich_vacancy(
                vac, desc, s_min, s_max, s_curr, s_text, clean_skills, raw.source_trusted_employer, pub_at, now
            )
            vac.employment_type = emp_type
            vac.work_format = work_format
            vac.geo_tag = geo_tag
            existing_src.scraped_at = now
            recent_cnt = _recent_company_count(db, company.id, now)
            _apply_scores(vac, company, rules, recent_cnt, now)
            stats.updated += 1
            stats.last_vacancy_id = vac.id
            continue

        # 2. Cross-source fuzzy deduplication
        duplicate: Vacancy | None = None
        for cand in recent_vacancies:
            if not company.is_hidden_placeholder and company.normalized_name not in ("__unknown__", "__hidden_hirify__"):
                if cand.company_id == company.id:
                    if fuzz.token_sort_ratio(norm_title, cand.normalized_title) >= 85:
                        duplicate = cand
                        break
            # Very specific long title fallback across boards
            if (
                len(norm_title) >= 28
                and not company.is_hidden_placeholder
                and fuzz.token_sort_ratio(norm_title, cand.normalized_title) >= 92
                and (not s_curr or not cand.salary_currency or s_curr == cand.salary_currency)
                and cand.geo_tag == geo_tag
            ):
                cand_company = company_cache.get(cand.company_id)
                if cand_company and not cand_company.is_hidden_placeholder:
                    duplicate = cand
                    break

        if duplicate is not None:
            _enrich_vacancy(
                duplicate,
                desc,
                s_min,
                s_max,
                s_curr,
                s_text,
                clean_skills,
                raw.source_trusted_employer,
                pub_at,
                now,
            )
            if duplicate.employment_type == "unknown" and emp_type != "unknown":
                duplicate.employment_type = emp_type
            if duplicate.work_format == "unknown" and work_format != "unknown":
                duplicate.work_format = work_format

            dup_src = VacancySource(
                vacancy_id=duplicate.id,
                source=raw.source,
                external_id=str(raw.external_id),
                url=raw.url,
                raw_company_name=raw.company_name or "",
                scraped_at=now,
            )
            db.add(dup_src)
            db.flush()

            dup_company = company_cache.get(duplicate.company_id, company)
            recent_cnt = _recent_company_count(db, dup_company.id, now)
            _apply_scores(duplicate, dup_company, rules, recent_cnt, now)
            stats.deduplicated += 1
            stats.last_vacancy_id = duplicate.id
            continue

        # 3. Create canonical Vacancy + VacancySource
        vac = Vacancy(
            title=title[:500],
            normalized_title=norm_title[:500],
            company_id=company.id,
            description=desc,
            summary=make_summary(title, desc),
            salary_min=s_min,
            salary_max=s_max,
            salary_currency=s_curr,
            salary_text=s_text,
            employment_type=emp_type,
            work_format=work_format,
            is_remote=raw.is_remote,
            geo_tag=geo_tag,
            skills=clean_skills,
            source_trusted_employer=raw.source_trusted_employer,
            first_seen_at=now,
            last_seen_at=now,
            published_at=pub_at,
            repost_count=1,
            status=status_on_create,
        )
        db.add(vac)
        db.flush()

        src = VacancySource(
            vacancy_id=vac.id,
            source=raw.source,
            external_id=str(raw.external_id),
            url=raw.url,
            raw_company_name=raw.company_name or "",
            scraped_at=now,
        )
        db.add(src)
        db.flush()

        recent_cnt = _recent_company_count(db, company.id, now)
        _apply_scores(vac, company, rules, recent_cnt, now)
        recent_vacancies.append(vac)
        stats.created += 1
        stats.last_vacancy_id = vac.id

    db.commit()
    return stats


def rescore_all(db: Session, company_id: int | None = None) -> int:
    now = utcnow()
    rules = list(db.scalars(select(FilterRule)).all())
    stmt = select(Vacancy)
    if company_id is not None:
        stmt = stmt.where(Vacancy.company_id == company_id)
    vacancies = list(db.scalars(stmt).all())

    count_cache: dict[int, int] = {}
    for vac in vacancies:
        company = vac.company
        if company.id not in count_cache:
            count_cache[company.id] = _recent_company_count(db, company.id, now)
        _, refreshed_fmt = detect_employment_and_format(vac.title, vac.description, vac.employment_type)
        vac.work_format = refreshed_fmt
        if vac.geo_tag == "USA" or "us-remote" in (vac.title or "").lower() or "us only" in (vac.title or "").lower():
            vac.geo_tag = detect_geo(vac.geo_tag, f"{vac.title}\n{vac.description}")
        _apply_scores(vac, company, rules, count_cache[company.id], now)

    db.commit()
    return len(vacancies)
