import httpx

from app.collectors.base import BaseCollector, CollectResult, parse_iso_date
from app.models import SourceConfig
from app.pipeline.deduplicator import RawVacancy


class JobicyCollector(BaseCollector):
    source = "jobicy"
    display_name = "Jobicy"
    description = "Открытый JSON API удалённых вакансий с фильтром по тегу support."
    supports_api = False

    async def collect(self, config: SourceConfig) -> CollectResult:
        items: list[RawVacancy] = []
        async with self.make_client() as client:
            try:
                resp = await client.get(
                    "https://jobicy.com/api/v2/remote-jobs",
                    params={"count": 25, "tag": "support"},
                )
                resp.raise_for_status()
                jobs = resp.json().get("jobs") or []
                for job in jobs:
                    title = (job.get("jobTitle") or "").strip()
                    url = (job.get("url") or "").strip()
                    if not title or not url:
                        continue
                    job_types = job.get("jobType") or []
                    emp = ", ".join(job_types) if isinstance(job_types, list) else str(job_types)
                    industries = job.get("jobIndustry") or []
                    skills = [str(i) for i in industries[:8]] if isinstance(industries, list) else []
                    level = (job.get("jobLevel") or "").strip()
                    if level:
                        skills.append(level)

                    items.append(
                        RawVacancy(
                            source=self.source,
                            external_id=str(job.get("id") or url),
                            url=url,
                            title=title,
                            company_name=(job.get("companyName") or "").strip(),
                            description=job.get("jobDescription") or job.get("jobExcerpt") or "",
                            employment_type=emp,
                            is_remote=True,
                            geo_raw=(job.get("jobGeo") or "Worldwide").strip(),
                            skills=skills,
                            published_at=parse_iso_date(job.get("pubDate")),
                        )
                    )
            except httpx.HTTPError as exc:
                return CollectResult(items=[], status="error", message=f"Ошибка Jobicy API: {exc}")

        return CollectResult(
            items=items,
            status="ok",
            message=f"Собрано {len(items)} вакансий из Jobicy API.",
        )
