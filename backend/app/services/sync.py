import asyncio
import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.collectors.base import CollectResult
from app.collectors.registry import COLLECTOR_MAP
from app.models import SourceConfig, utcnow
from app.pipeline.deduplicator import ingest_raw_vacancies
from app.schemas import SourceSyncResult, SyncResponse

logger = logging.getLogger(__name__)


async def run_sync(db: Session, source_name: str | None = None) -> SyncResponse:
    stmt = select(SourceConfig)
    if source_name:
        stmt = stmt.where(SourceConfig.source == source_name)
    else:
        stmt = stmt.where(SourceConfig.enabled.is_(True))

    configs = list(db.scalars(stmt).all())
    if source_name and not configs:
        raise KeyError(f"Unknown source: {source_name}")

    async def _run_one(cfg: SourceConfig) -> tuple[SourceConfig, CollectResult]:
        collector = COLLECTOR_MAP.get(cfg.source)
        if collector is None:
            return cfg, CollectResult(items=[], status="error", message="Коллектор не найден")
        try:
            res = await collector.collect(cfg)
            return cfg, res
        except Exception as exc:
            logger.exception("Collector %s failed", cfg.source)
            return cfg, CollectResult(items=[], status="error", message=f"Неожиданная ошибка: {exc}")

    collected = await asyncio.gather(*[_run_one(cfg) for cfg in configs])

    results: list[SourceSyncResult] = []
    total_fetched = 0
    total_created = 0
    total_deduplicated = 0

    for cfg, res in collected:
        stats = ingest_raw_vacancies(db, res.items) if res.items else None
        created = stats.created if stats else 0
        updated = stats.updated if stats else 0
        deduped = stats.deduplicated if stats else 0
        fetched = len(res.items)

        cfg.last_sync_at = utcnow()
        cfg.last_sync_status = res.status
        cfg.last_sync_message = res.message
        cfg.last_sync_count = fetched
        db.commit()

        total_fetched += fetched
        total_created += created
        total_deduplicated += deduped

        results.append(
            SourceSyncResult(
                source=cfg.source,
                status=res.status,
                fetched=fetched,
                created=created,
                updated=updated,
                deduplicated=deduped,
                message=res.message,
            )
        )

    return SyncResponse(
        total_fetched=total_fetched,
        total_created=total_created,
        total_deduplicated=total_deduplicated,
        results=results,
    )
