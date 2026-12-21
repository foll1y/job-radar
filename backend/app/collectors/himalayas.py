from datetime import datetime, timezone
import re

import httpx

from app.collectors.base import BaseCollector, CollectResult, parse_iso_date
from app.models import SourceConfig
from app.pipeline.deduplicator import RawVacancy

_SUPPORT_HINT = re.compile(
    r"(support|customer|helpdesk|moderator|trust|safety|qa|test|assistant|operations|ops|community|part[- ]?time|data entry|analyst)",
    re.I,
)


class HimalayasCollector(BaseCollector):
    source = "himalayas"
    display_name = "Himalayas"
    description = "Открытый JSON API международных удалённых вакансий с зарплатами и таймзонами."
    supports_api = False

    async def collect(self, config: SourceConfig) -> CollectResult:
        items: list[RawVacancy] = []
        async with self.make_client() as client:
            try:
                resp = await client.get(
                    "https://himalayas.app/jobs/api",
                    params={"limit": 30},
                )
                resp.raise_for_status()
                jobs = resp.json().get("jobs") or []
                for job in jobs:
                    title = (job.get("title") or "").strip()
                    url = (job.get("applicationLink") or job.get("guid") or "").strip()
                    if not title or not url:
                        continue

                    cats = job.get("categories") or []
                    blob = f"{title} {' '.join(str(c) for c in cats)}"
                    # Prefer support/ops/QA/part-time roles, keep fallback if feed yields few matches
                    if len(jobs) > 15 and not _SUPPORT_HINT.search(blob):
                        continue

                    loc_list = job.get("locationRestrictions") or []
                    geo_raw = ", ".join(str(x) for x in loc_list[:3]) if loc_list else "Worldwide"
                    pub_raw = job.get("pubDate")
                    pub_at = None
                    if isinstance(pub_raw, (int, float)):
                        pub_at = datetime.fromtimestamp(pub_raw, tz=timezone.utc)
                    elif isinstance(pub_raw, str):
                        pub_at = parse_iso_date(pub_raw)

                    items.append(
                        RawVacancy(
                            source=self.source,
                            external_id=str(job.get("guid") or url),
                            url=url,
                            title=title,
                            company_name=(job.get("companyName") or "").strip(),
                            description=job.get("description") or job.get("excerpt") or "",
                            salary_min=job.get("minSalary"),
                            salary_max=job.get("maxSalary"),
                            salary_currency=job.get("currency"),
                            employment_type=(job.get("employmentType") or "").strip(),
                            is_remote=True,
                            geo_raw=geo_raw,
                            skills=[str(c) for c in cats[:10]],
                            published_at=pub_at,
                        )
                    )
                # If filtering was too strict, grab first 12 items so user sees live feed
                if not items and jobs:
                    for job in jobs[:12]:
                        title = (job.get("title") or "").strip()
                        url = (job.get("applicationLink") or job.get("guid") or "").strip()
                        if not title or not url:
                            continue
                        loc_list = job.get("locationRestrictions") or []
                        geo_raw = ", ".join(str(x) for x in loc_list[:3]) if loc_list else "Worldwide"
                        pub_raw = job.get("pubDate")
                        pub_at = (
                            datetime.fromtimestamp(pub_raw, tz=timezone.utc)
                            if isinstance(pub_raw, (int, float))
                            else parse_iso_date(str(pub_raw)) if pub_raw else None
                        )
                        items.append(
                            RawVacancy(
                                source=self.source,
                                external_id=str(job.get("guid") or url),
                                url=url,
                                title=title,
                                company_name=(job.get("companyName") or "").strip(),
                                description=job.get("description") or job.get("excerpt") or "",
                                salary_min=job.get("minSalary"),
                                salary_max=job.get("maxSalary"),
                                salary_currency=job.get("currency"),
                                employment_type=(job.get("employmentType") or "").strip(),
                                is_remote=True,
                                geo_raw=geo_raw,
                                skills=[str(c) for c in (job.get("categories") or [])[:10]],
                                published_at=pub_at,
                            )
                        )
            except httpx.HTTPError as exc:
                return CollectResult(items=[], status="error", message=f"Ошибка Himalayas API: {exc}")

        return CollectResult(
            items=items,
            status="ok",
            message=f"Собрано {len(items)} вакансий из Himalayas API.",
        )
