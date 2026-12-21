from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import re

import httpx

from app.config import settings
from app.models import SourceConfig
from app.pipeline.deduplicator import RawVacancy


@dataclass
class CollectResult:
    items: list[RawVacancy] = field(default_factory=list)
    status: str = "ok"  # ok | partial | error
    message: str = ""


class BaseCollector(ABC):
    source: str
    display_name: str
    description: str
    supports_api: bool = False
    default_enabled: bool = True

    def make_client(self, headers: dict[str, str] | None = None) -> httpx.AsyncClient:
        base_headers = {
            "User-Agent": settings.browser_user_agent,
            "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
        }
        if headers:
            base_headers.update(headers)
        return httpx.AsyncClient(
            headers=base_headers,
            timeout=httpx.Timeout(settings.http_timeout_sec),
            follow_redirects=True,
        )

    @abstractmethod
    async def collect(self, config: SourceConfig) -> CollectResult:
        raise NotImplementedError


def parse_rss_date(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        dt = parsedate_to_datetime(raw.strip())
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None


def parse_iso_date(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        val = raw.strip().replace("Z", "+00:00")
        dt = datetime.fromisoformat(val)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None


def parse_relative_ru_date(text: str | None) -> datetime | None:
    if not text:
        return None
    low = text.lower().strip()
    now = datetime.now(timezone.utc)
    if "сегодня" in low or "только что" in low or "less than" in low:
        return now
    if "вчера" in low or "yesterday" in low:
        return now - timedelta(days=1)
    m = re.search(r"(\d+)\s*(мин|час|дн|ден|нед|мес|hour|day|week|month|min)", low)
    if not m:
        return None
    num = int(m.group(1))
    unit = m.group(2)
    if unit.startswith(("мин", "min")):
        return now - timedelta(minutes=num)
    if unit.startswith(("час", "hour")):
        return now - timedelta(hours=num)
    if unit.startswith(("дн", "ден", "day")):
        return now - timedelta(days=num)
    if unit.startswith(("нед", "week")):
        return now - timedelta(weeks=num)
    if unit.startswith(("мес", "month")):
        return now - timedelta(days=num * 30)
    return None
