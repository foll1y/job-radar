import httpx

from app.collectors.base import BaseCollector, CollectResult, parse_iso_date
from app.models import SourceConfig
from app.pipeline.deduplicator import RawVacancy


class RemotiveCollector(BaseCollector):
    source = "remotive"
    display_name = "Remotive"
    description = "Открытый JSON API удалённых вакансий категории Customer Support."
    supports_api = False

    async def collect(self, config: SourceConfig) -> CollectResult:
        items: list[RawVacancy] = []
        async with self.make_client() as client:
            try:
                resp = await client.get(
                    "https://remotive.com/api/remote-jobs",
                    params={"category": "customer-support", "limit": 25},
                )
                resp.raise_for_status()
                jobs = resp.json().get("jobs") or []
                for job in jobs:
                    title = (job.get("title") or "").strip()
                    url = (job.get("url") or "").strip()
                    if not title or not url:
                        continue
                    items.append(
                        RawVacancy(
                            source=self.source,
                            external_id=str(job.get("id") or url),
                            url=url,
                            title=title,
                            company_name=(job.get("company_name") or "").strip(),
                            description=job.get("description") or "",
                            salary_text=(job.get("salary") or "").strip() or None,
                            employment_type=(job.get("job_type") or "").strip(),
                            is_remote=True,
                            geo_raw=(job.get("candidate_required_location") or "Worldwide").strip(),
                            skills=[str(t) for t in (job.get("tags") or [])[:10]],
                            published_at=parse_iso_date(job.get("publication_date")),
                        )
                    )
            except httpx.HTTPError as exc:
                return CollectResult(items=[], status="error", message=f"Ошибка Remotive API: {exc}")

        return CollectResult(
            items=items,
            status="ok",
            message=f"Собрано {len(items)} вакансий из Remotive API.",
        )
