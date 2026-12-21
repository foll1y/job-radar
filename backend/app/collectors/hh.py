import httpx

from app.collectors.base import BaseCollector, CollectResult, parse_iso_date
from app.config import settings
from app.models import SourceConfig
from app.pipeline.deduplicator import RawVacancy


class HHCollector(BaseCollector):
    source = "hh"
    display_name = "hh.ru"
    description = "Официальное API hh.ru (удалёнка, частичная/проектная занятость). С IP дата-центра может требовать OAuth-токен."
    supports_api = True

    async def collect(self, config: SourceConfig) -> CollectResult:
        token = (config.api_key or settings.hh_access_token or "").strip()
        headers = {
            "HH-User-Agent": settings.hh_user_agent,
            "User-Agent": settings.hh_user_agent,
        }
        if token:
            headers["Authorization"] = f"Bearer {token}"

        items: list[RawVacancy] = []
        async with self.make_client(headers=headers) as client:
            try:
                resp = await client.get(
                    "https://api.hh.ru/vacancies",
                    params=[
                        ("text", "техподдержка OR саппорт OR модератор OR чат"),
                        ("schedule", "remote"),
                        ("employment", "part"),
                        ("employment", "project"),
                        ("per_page", "25"),
                        ("order_by", "publication_time"),
                    ],
                )
                if resp.status_code == 403:
                    return CollectResult(
                        items=[],
                        status="error",
                        message=(
                            "hh.ru ограничил запрос с текущего IP или требует HH_ACCESS_TOKEN; "
                            "при запуске с домашнего IP заработает напрямую."
                        ),
                    )
                if resp.status_code in (400, 401):
                    return CollectResult(
                        items=[],
                        status="error",
                        message=f"hh.ru API вернул HTTP {resp.status_code}: проверьте HH_ACCESS_TOKEN или User-Agent.",
                    )
                resp.raise_for_status()
                data = resp.json()
                for entry in data.get("items") or []:
                    title = (entry.get("name") or "").strip()
                    url = (entry.get("alternate_url") or "").strip()
                    ext_id = str(entry.get("id") or "")
                    if not title or not url or not ext_id:
                        continue
                    emp = entry.get("employer") or {}
                    sal = entry.get("salary") or {}
                    snip = entry.get("snippet") or {}
                    desc_parts = [
                        snip.get("requirement") or "",
                        snip.get("responsibility") or "",
                    ]
                    employment_name = (entry.get("employment") or {}).get("name") or ""
                    items.append(
                        RawVacancy(
                            source=self.source,
                            external_id=ext_id,
                            url=url,
                            title=title,
                            company_name=(emp.get("name") or "").strip(),
                            description="\n".join(p for p in desc_parts if p),
                            salary_min=sal.get("from"),
                            salary_max=sal.get("to"),
                            salary_currency=sal.get("currency"),
                            employment_type=employment_name,
                            is_remote=True,
                            geo_raw=(entry.get("area") or {}).get("name") or "РФ / СНГ",
                            published_at=parse_iso_date(entry.get("published_at")),
                            source_trusted_employer=bool(emp.get("trusted")),
                        )
                    )
            except httpx.HTTPError as exc:
                return CollectResult(items=[], status="error", message=f"Ошибка hh.ru API: {exc}")

        return CollectResult(
            items=items,
            status="ok",
            message=f"Собрано {len(items)} вакансий из hh.ru API.",
        )
