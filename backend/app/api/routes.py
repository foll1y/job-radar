from datetime import datetime, timedelta, timezone
import hashlib
import re
from typing import Any

from bs4 import BeautifulSoup
from fastapi import APIRouter, Depends, HTTPException, Query
import httpx
from sqlalchemy import and_, case, desc, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.collectors.hirehi import map_hirehi_payload
from app.collectors.hirify import map_hirify_payload
from app.config import settings
from app.database import get_db
from app.models import Company, FilterRule, SourceConfig, Vacancy, VacancySource, utcnow
from app.pipeline.deduplicator import RawVacancy, ingest_raw_vacancies, rescore_all
from app.pipeline.normalizer import ensure_utc
from app.schemas import (
    CompanyOut,
    CompanyUpdateRequest,
    FilterRuleCreate,
    FilterRuleOut,
    ManualImportRequest,
    SourceConfigOut,
    SourceConfigUpdate,
    StatusUpdateRequest,
    SyncResponse,
    TrackerItem,
    TrackerResponse,
    VacancyDetail,
    VacancyListItem,
    VacancyListResponse,
    WebhookResponse,
)
from app.services.sync import run_sync

router = APIRouter(prefix="/api")

TRACKER_STATUSES = ("saved", "applied", "interview", "offer", "rejected", "ghosted")


def _mask_key(key: str) -> str:
    if not key:
        return ""
    if len(key) <= 6:
        return "•" * len(key)
    return f"{key[:3]}…{key[-3:]}"


def _source_out(cfg: SourceConfig) -> SourceConfigOut:
    return SourceConfigOut(
        source=cfg.source,
        display_name=cfg.display_name,
        description=cfg.description,
        enabled=cfg.enabled,
        mode=cfg.mode,
        supports_api=cfg.supports_api,
        has_api_key=bool(cfg.api_key),
        masked_api_key=_mask_key(cfg.api_key),
        extra_config=cfg.extra_config or {},
        last_sync_at=cfg.last_sync_at,
        last_sync_status=cfg.last_sync_status,
        last_sync_message=cfg.last_sync_message,
        last_sync_count=cfg.last_sync_count,
    )


def _has_flag(flags: list[dict[str, Any]] | None, code: str) -> bool:
    return any(isinstance(f, dict) and f.get("code") == code for f in (flags or []))


@router.get("/health")
def health(db: Session = Depends(get_db)) -> dict[str, Any]:
    vac_count = int(db.scalar(select(func.count(Vacancy.id))) or 0)
    comp_count = int(db.scalar(select(func.count(Company.id))) or 0)
    return {"status": "ok", "vacancies": vac_count, "companies": comp_count}


@router.get("/vacancies", response_model=VacancyListResponse)
def list_vacancies(
    q: str | None = Query(default=None),
    sources: str | None = Query(default=None),
    min_trust: float = Query(default=0.0, ge=0.0, le=10.0),
    min_compat: float = Query(default=0.0, ge=0.0, le=10.0),
    with_salary_only: bool = Query(default=False),
    no_calls_only: bool = Query(default=False),
    part_time_only: bool = Query(default=False),
    fresh_days: int | None = Query(default=None, ge=1, le=365),
    geo: str | None = Query(default=None),
    include_hidden: bool = Query(default=False),
    include_blacklisted: bool = Query(default=False),
    status: str | None = Query(default=None),
    company_id: int | None = Query(default=None),
    sort: str = Query(default="best"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> VacancyListResponse:
    stmt = (
        select(Vacancy)
        .join(Company, Vacancy.company_id == Company.id)
        .options(selectinload(Vacancy.company), selectinload(Vacancy.sources))
    )

    conditions = [
        Vacancy.trust_score >= min_trust,
        Vacancy.compat_score >= min_compat,
    ]

    if status:
        conditions.append(Vacancy.status == status)
    elif not include_hidden:
        conditions.append(Vacancy.status.notin_(["hidden", "scam"]))

    if not include_blacklisted and status != "scam":
        conditions.append(Company.is_blacklisted.is_(False))

    if company_id is not None:
        conditions.append(Vacancy.company_id == company_id)

    if with_salary_only:
        conditions.append(
            or_(
                Vacancy.salary_min.is_not(None),
                Vacancy.salary_max.is_not(None),
                and_(Vacancy.salary_text.is_not(None), Vacancy.salary_text != ""),
            )
        )

    if fresh_days is not None:
        cutoff = utcnow() - timedelta(days=fresh_days)
        conditions.append(or_(Vacancy.published_at >= cutoff, Vacancy.first_seen_at >= cutoff))

    if geo and geo != "all":
        conditions.append(Vacancy.geo_tag == geo)

    if q and q.strip():
        needle = f"%{q.strip().lower()}%"
        conditions.append(
            or_(
                func.lower(Vacancy.title).like(needle),
                func.lower(Vacancy.description).like(needle),
                func.lower(Company.name).like(needle),
                func.lower(Vacancy.summary).like(needle),
            )
        )

    if sources and sources.strip():
        src_list = [s.strip() for s in sources.split(",") if s.strip()]
        if src_list:
            subq = (
                select(VacancySource.vacancy_id)
                .where(VacancySource.source.in_(src_list))
                .subquery()
            )
            conditions.append(Vacancy.id.in_(select(subq.c.vacancy_id)))

    stmt = stmt.where(and_(*conditions))

    if sort == "newest":
        stmt = stmt.order_by(desc(func.coalesce(Vacancy.published_at, Vacancy.first_seen_at)), desc(Vacancy.id))
    elif sort == "trust":
        stmt = stmt.order_by(desc(Vacancy.trust_score), desc(Vacancy.compat_score), desc(Vacancy.id))
    elif sort == "compat":
        stmt = stmt.order_by(desc(Vacancy.compat_score), desc(Vacancy.trust_score), desc(Vacancy.id))
    elif sort == "salary":
        sal_val = func.coalesce(Vacancy.salary_max, Vacancy.salary_min, -1)
        stmt = stmt.order_by(desc(case((sal_val > 0, sal_val), else_=-1)), desc(Vacancy.compat_score))
    else:
        combined = Vacancy.compat_score * 0.55 + Vacancy.trust_score * 0.45
        stmt = stmt.order_by(
            desc(combined),
            desc(func.coalesce(Vacancy.published_at, Vacancy.first_seen_at)),
            desc(Vacancy.id),
        )

    rows = list(db.scalars(stmt).all())

    # Apply JSON-flag filters safely in Python for SQLite portability
    if no_calls_only:
        rows = [v for v in rows if not _has_flag(v.compat_flags, "calls_or_tracker")]
    if part_time_only:
        rows = [
            v
            for v in rows
            if v.employment_type in ("part_time", "project", "contract")
            or _has_flag(v.compat_flags, "part_time")
            or _has_flag(v.compat_flags, "flexible_shifts")
            or _has_flag(v.compat_flags, "async_chat")
        ]

    total = len(rows)
    page = rows[offset : offset + limit]
    return VacancyListResponse(
        total=total,
        items=[VacancyListItem.model_validate(v) for v in page],
    )


@router.get("/vacancies/{vacancy_id}", response_model=VacancyDetail)
def get_vacancy(vacancy_id: int, db: Session = Depends(get_db)) -> VacancyDetail:
    vac = db.scalar(
        select(Vacancy)
        .options(selectinload(Vacancy.company), selectinload(Vacancy.sources))
        .where(Vacancy.id == vacancy_id)
    )
    if vac is None:
        raise HTTPException(status_code=404, detail="Вакансия не найдена")
    return VacancyDetail.model_validate(vac)


@router.patch("/vacancies/{vacancy_id}/status", response_model=VacancyDetail)
def update_vacancy_status(
    vacancy_id: int,
    payload: StatusUpdateRequest,
    db: Session = Depends(get_db),
) -> VacancyDetail:
    vac = db.scalar(
        select(Vacancy)
        .options(selectinload(Vacancy.company), selectinload(Vacancy.sources))
        .where(Vacancy.id == vacancy_id)
    )
    if vac is None:
        raise HTTPException(status_code=404, detail="Вакансия не найдена")

    prev_status = vac.status
    new_status = payload.status
    now = utcnow()
    need_rescore = False

    vac.status = new_status
    if payload.user_notes is not None:
        vac.user_notes = payload.user_notes

    if new_status == "applied" and prev_status != "applied":
        vac.applied_at = now
        vac.followup_at = now + timedelta(days=7)

    if new_status == "ghosted" and prev_status != "ghosted":
        if not vac.company.is_hidden_placeholder:
            vac.company.ghost_count += 1
            need_rescore = True

    if new_status == "scam" and prev_status != "scam":
        if not vac.company.is_hidden_placeholder:
            vac.company.scam_reports += 1
            if payload.blacklist_company is not False:
                vac.company.is_blacklisted = True
            need_rescore = True

    if payload.blacklist_company is True and not vac.company.is_hidden_placeholder:
        vac.company.is_blacklisted = True
        need_rescore = True

    db.commit()

    if need_rescore:
        rescore_all(db, company_id=vac.company_id)

    db.refresh(vac)
    vac = db.scalar(
        select(Vacancy)
        .options(selectinload(Vacancy.company), selectinload(Vacancy.sources))
        .where(Vacancy.id == vacancy_id)
    )
    return VacancyDetail.model_validate(vac)


@router.post("/vacancies/import", response_model=VacancyDetail)
async def import_vacancy(
    payload: ManualImportRequest,
    db: Session = Depends(get_db),
) -> VacancyDetail:
    url = (payload.url or "").strip()
    title = (payload.title or "").strip()
    company = (payload.company_name or "").strip()
    description = (payload.description or "").strip()
    salary_text = (payload.salary_text or "").strip() or None

    if not url and not title and not description:
        raise HTTPException(
            status_code=400,
            detail="Укажите ссылку на вакансию или вставьте заголовок/текст.",
        )

    # Best-effort polite metadata fetch when URL is provided without title/description
    if url and (not title or not description):
        try:
            async with httpx.AsyncClient(
                headers={"User-Agent": settings.browser_user_agent},
                timeout=httpx.Timeout(10.0),
                follow_redirects=True,
            ) as client:
                resp = await client.get(url)
                if resp.status_code == 200 and "html" in (resp.headers.get("content-type") or "").lower():
                    soup = BeautifulSoup(resp.text, "lxml")
                    if not title:
                        og_title = soup.find("meta", attrs={"property": "og:title"})
                        h1 = soup.find("h1")
                        t_tag = soup.find("title")
                        candidate = (
                            (og_title.get("content") if og_title else None)
                            or (h1.get_text(" ", strip=True) if h1 else None)
                            or (t_tag.get_text(" ", strip=True) if t_tag else None)
                            or ""
                        )
                        title = re.sub(r"\s+", " ", candidate).strip()[:200]
                    if not description:
                        og_desc = soup.find("meta", attrs={"property": "og:description"}) or soup.find(
                            "meta", attrs={"name": "description"}
                        )
                        desc_parts = []
                        if og_desc and og_desc.get("content"):
                            desc_parts.append(str(og_desc.get("content")))
                        main = soup.find("main") or soup.find("article") or soup.body
                        if main:
                            body_text = main.get_text(" ", strip=True)
                            if len(body_text) > 100:
                                desc_parts.append(body_text[:4000])
                        description = "\n".join(desc_parts).strip()
        except httpx.HTTPError:
            pass

    if not title:
        if description:
            title = description.splitlines()[0][:110].strip()
        else:
            title = url

    ext_seed = url or f"{title}|{company}|{description[:120]}"
    ext_id = hashlib.sha256(ext_seed.encode("utf-8")).hexdigest()[:20]
    if not url:
        url = f"manual://{ext_id}"

    raw = RawVacancy(
        source="manual",
        external_id=ext_id,
        url=url,
        title=title,
        company_name=company,
        description=description,
        salary_text=salary_text,
        is_remote=True,
        geo_raw="",
        published_at=utcnow(),
    )
    stats = ingest_raw_vacancies(db, [raw], status_on_create=payload.status)
    if stats.last_vacancy_id is None:
        raise HTTPException(status_code=400, detail="Не удалось импортировать вакансию.")

    vac = db.scalar(
        select(Vacancy)
        .options(selectinload(Vacancy.company), selectinload(Vacancy.sources))
        .where(Vacancy.id == stats.last_vacancy_id)
    )
    return VacancyDetail.model_validate(vac)


@router.get("/tracker", response_model=TrackerResponse)
def get_tracker(db: Session = Depends(get_db)) -> TrackerResponse:
    rows = list(
        db.scalars(
            select(Vacancy)
            .options(selectinload(Vacancy.company), selectinload(Vacancy.sources))
            .where(Vacancy.status.in_(TRACKER_STATUSES))
            .order_by(desc(func.coalesce(Vacancy.applied_at, Vacancy.last_seen_at)), desc(Vacancy.id))
        ).all()
    )

    counts = {s: 0 for s in TRACKER_STATUSES}
    now = utcnow()
    needs_followup_count = 0
    items: list[TrackerItem] = []

    for vac in rows:
        counts[vac.status] = counts.get(vac.status, 0) + 1
        applied = ensure_utc(vac.applied_at)
        followup = ensure_utc(vac.followup_at)
        days_since = (now - applied).days if applied else None
        needs_followup = vac.status == "applied" and followup is not None and followup <= now
        if needs_followup:
            needs_followup_count += 1

        base_data = VacancyListItem.model_validate(vac).model_dump()
        items.append(
            TrackerItem(
                **base_data,
                days_since_applied=days_since,
                needs_followup=needs_followup,
            )
        )

    return TrackerResponse(
        counts=counts,
        needs_followup_count=needs_followup_count,
        items=items,
    )


@router.get("/companies", response_model=list[CompanyOut])
def list_companies(
    q: str | None = Query(default=None),
    blacklisted_only: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> list[CompanyOut]:
    stmt = (
        select(
            Company,
            func.count(Vacancy.id).label("vacancy_count"),
            func.avg(Vacancy.trust_score).label("avg_trust"),
            func.avg(Vacancy.compat_score).label("avg_compat"),
            func.max(Vacancy.last_seen_at).label("last_seen"),
        )
        .outerjoin(Vacancy, Vacancy.company_id == Company.id)
        .group_by(Company.id)
        .order_by(desc(Company.is_blacklisted), desc(func.count(Vacancy.id)), Company.name)
    )
    if blacklisted_only:
        stmt = stmt.where(Company.is_blacklisted.is_(True))
    if q and q.strip():
        needle = f"%{q.strip().lower()}%"
        stmt = stmt.where(func.lower(Company.name).like(needle))

    rows = db.execute(stmt).all()
    out: list[CompanyOut] = []
    for comp, vac_cnt, avg_trust, avg_compat, last_seen in rows:
        out.append(
            CompanyOut(
                id=comp.id,
                name=comp.name,
                domain=comp.domain,
                is_blacklisted=comp.is_blacklisted,
                ghost_count=comp.ghost_count,
                scam_reports=comp.scam_reports,
                notes=comp.notes,
                manual_trust_delta=comp.manual_trust_delta,
                is_hidden_placeholder=comp.is_hidden_placeholder,
                vacancy_count=int(vac_cnt or 0),
                avg_trust_score=round(float(avg_trust or 0.0), 1),
                avg_compat_score=round(float(avg_compat or 0.0), 1),
                last_seen_at=last_seen,
            )
        )
    return out


@router.patch("/companies/{company_id}", response_model=CompanyOut)
def update_company(
    company_id: int,
    payload: CompanyUpdateRequest,
    db: Session = Depends(get_db),
) -> CompanyOut:
    comp = db.get(Company, company_id)
    if comp is None:
        raise HTTPException(status_code=404, detail="Компания не найдена")

    if payload.is_blacklisted is not None:
        comp.is_blacklisted = payload.is_blacklisted
    if payload.notes is not None:
        comp.notes = payload.notes
    if payload.manual_trust_delta is not None:
        comp.manual_trust_delta = payload.manual_trust_delta

    db.commit()
    rescore_all(db, company_id=comp.id)

    agg = db.execute(
        select(
            func.count(Vacancy.id),
            func.avg(Vacancy.trust_score),
            func.avg(Vacancy.compat_score),
            func.max(Vacancy.last_seen_at),
        ).where(Vacancy.company_id == comp.id)
    ).one()

    return CompanyOut(
        id=comp.id,
        name=comp.name,
        domain=comp.domain,
        is_blacklisted=comp.is_blacklisted,
        ghost_count=comp.ghost_count,
        scam_reports=comp.scam_reports,
        notes=comp.notes,
        manual_trust_delta=comp.manual_trust_delta,
        is_hidden_placeholder=comp.is_hidden_placeholder,
        vacancy_count=int(agg[0] or 0),
        avg_trust_score=round(float(agg[1] or 0.0), 1),
        avg_compat_score=round(float(agg[2] or 0.0), 1),
        last_seen_at=agg[3],
    )


@router.get("/sources", response_model=list[SourceConfigOut])
def list_sources(db: Session = Depends(get_db)) -> list[SourceConfigOut]:
    configs = list(db.scalars(select(SourceConfig).order_by(SourceConfig.source)).all())
    return [_source_out(c) for c in configs]


@router.patch("/sources/{source_name}", response_model=SourceConfigOut)
def update_source(
    source_name: str,
    payload: SourceConfigUpdate,
    db: Session = Depends(get_db),
) -> SourceConfigOut:
    cfg = db.get(SourceConfig, source_name)
    if cfg is None:
        raise HTTPException(status_code=404, detail="Источник не найден")

    if payload.enabled is not None:
        cfg.enabled = payload.enabled
    if payload.mode is not None:
        if payload.mode == "api" and not cfg.supports_api:
            raise HTTPException(status_code=400, detail="Этот источник не поддерживает API-режим.")
        cfg.mode = payload.mode
    if payload.api_key is not None:
        cfg.api_key = payload.api_key.strip()
    if payload.extra_config is not None:
        cfg.extra_config = payload.extra_config

    db.commit()
    db.refresh(cfg)
    return _source_out(cfg)


@router.post("/sync", response_model=SyncResponse)
async def trigger_sync(
    source: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> SyncResponse:
    try:
        return await run_sync(db, source_name=source)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"Неизвестный источник: {source}")


@router.post("/webhooks/{source_name}", response_model=WebhookResponse)
def receive_webhook(
    source_name: str,
    body: dict[str, Any] | list[dict[str, Any]],
    db: Session = Depends(get_db),
) -> WebhookResponse:
    if source_name not in ("hirify", "hirehi"):
        raise HTTPException(status_code=404, detail="Вебхуки поддерживаются для hirify и hirehi.")

    entries: list[dict[str, Any]]
    if isinstance(body, list):
        entries = [x for x in body if isinstance(x, dict)]
    else:
        nested = body.get("vacancies") or body.get("jobs") or body.get("data") or body.get("items")
        if isinstance(nested, list):
            entries = [x for x in nested if isinstance(x, dict)]
        elif isinstance(nested, dict):
            entries = [nested]
        elif isinstance(body.get("vacancy"), dict):
            entries = [body["vacancy"]]
        elif isinstance(body.get("job"), dict):
            entries = [body["job"]]
        else:
            entries = [body]

    mapper = map_hirify_payload if source_name == "hirify" else map_hirehi_payload
    raw_items: list[RawVacancy] = []
    for entry in entries:
        mapped = mapper(entry)
        if mapped:
            raw_items.append(mapped)

    stats = ingest_raw_vacancies(db, raw_items)
    return WebhookResponse(
        source=source_name,
        received=len(raw_items),
        created=stats.created,
        updated=stats.updated,
        deduplicated=stats.deduplicated,
    )


@router.get("/rules", response_model=list[FilterRuleOut])
def list_rules(db: Session = Depends(get_db)) -> list[FilterRuleOut]:
    rules = list(db.scalars(select(FilterRule).order_by(FilterRule.kind, FilterRule.id)).all())
    return [FilterRuleOut.model_validate(r) for r in rules]


@router.post("/rules", response_model=FilterRuleOut)
def create_rule(payload: FilterRuleCreate, db: Session = Depends(get_db)) -> FilterRuleOut:
    clean = payload.value.strip().lower()
    if not clean:
        raise HTTPException(status_code=400, detail="Пустое правило")
    existing = db.scalar(
        select(FilterRule).where(FilterRule.kind == payload.kind, func.lower(FilterRule.value) == clean)
    )
    if existing:
        return FilterRuleOut.model_validate(existing)
    rule = FilterRule(kind=payload.kind, value=payload.value.strip())
    db.add(rule)
    db.commit()
    db.refresh(rule)
    rescore_all(db)
    return FilterRuleOut.model_validate(rule)


@router.delete("/rules/{rule_id}")
def delete_rule(rule_id: int, db: Session = Depends(get_db)) -> dict[str, bool]:
    rule = db.get(FilterRule, rule_id)
    if rule is None:
        raise HTTPException(status_code=404, detail="Правило не найдено")
    db.delete(rule)
    db.commit()
    rescore_all(db)
    return {"deleted": True}
