from sqlalchemy.orm import Session

from app.collectors.base import BaseCollector
from app.collectors.geekjob import GeekJobCollector
from app.collectors.habr import HabrCareerCollector
from app.collectors.hh import HHCollector
from app.collectors.himalayas import HimalayasCollector
from app.collectors.hirehi import HireHiCollector
from app.collectors.hirify import HirifyCollector
from app.collectors.jobicy import JobicyCollector
from app.collectors.rabota import RabotaRuCollector
from app.collectors.remotejob import RemoteJobCollector
from app.collectors.remotive import RemotiveCollector
from app.collectors.telegram import TelegramPublicCollector
from app.collectors.wwr import WeWorkRemotelyCollector
from app.models import SourceConfig

COLLECTORS: list[BaseCollector] = [
    HireHiCollector(),
    HirifyCollector(),
    HabrCareerCollector(),
    GeekJobCollector(),
    RemoteJobCollector(),
    RabotaRuCollector(),
    TelegramPublicCollector(),
    RemotiveCollector(),
    HimalayasCollector(),
    JobicyCollector(),
    WeWorkRemotelyCollector(),
    HHCollector(),
]

COLLECTOR_MAP: dict[str, BaseCollector] = {c.source: c for c in COLLECTORS}


def seed_sources(db: Session) -> None:
    for collector in COLLECTORS:
        existing = db.get(SourceConfig, collector.source)
        if existing is None:
            db.add(
                SourceConfig(
                    source=collector.source,
                    display_name=collector.display_name,
                    description=collector.description,
                    enabled=collector.default_enabled,
                    mode="free",
                    supports_api=collector.supports_api,
                    api_key="",
                    extra_config={},
                    last_sync_status="never",
                    last_sync_message="Ещё не запускался",
                    last_sync_count=0,
                )
            )
        elif existing.description != collector.description:
            existing.description = collector.description
    db.commit()
