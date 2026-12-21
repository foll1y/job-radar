from datetime import datetime, timezone

import httpx

from app.collectors.base import BaseCollector, CollectResult
from app.models import SourceConfig
from app.pipeline.deduplicator import RawVacancy


def _parse_sort_order_date(raw: str | None) -> datetime | None:
    if not raw or len(raw) < 8 or not raw[:8].isdigit():
        return None
    try:
        return datetime.strptime(raw[:8], "%Y%m%d").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


class GeekJobCollector(BaseCollector):
    source = "geekjob"
    display_name = "GeekJob.ru"
    description = "Открытый JSON API IT/Digital-вакансий (удалёнка и частичная занятость)."
    supports_api = False

    QUERIES = ({"page": 1}, {"page": 1, "qs": "поддержка"})

    async def collect(self, config: SourceConfig) -> CollectResult:
        items: list[RawVacancy] = []
        seen_ids: set[str] = set()
        errors: list[str] = []

        async with self.make_client() as client:
            for params in self.QUERIES:
                try:
                    resp = await client.get(
                        "https://geekjob.ru/json/find/vacancy",
                        params=params,
                    )
                    if resp.status_code != 200:
                        errors.append(f"params={params}: HTTP {resp.status_code}")
                        continue
                    payload = resp.json()
                    for item in self._parse_items(payload.get("data") or []):
                        if item.external_id not in seen_ids:
                            seen_ids.add(item.external_id)
                            items.append(item)
                except (httpx.HTTPError, ValueError) as exc:
                    errors.append(f"params={params}: {exc}")

        if not items and errors:
            return CollectResult(items=[], status="error", message="; ".join(errors))
        capped = items[:45]
        status = "partial" if errors else "ok"
        msg = f"Собрано {len(capped)} удалённых/part-time вакансий из GeekJob JSON API."
        if errors:
            msg += f" Ошибки: {'; '.join(errors)}"
        return CollectResult(items=capped, status=status, message=msg)

    def _parse_items(self, raw_items: list[dict]) -> list[RawVacancy]:
        results: list[RawVacancy] = []
        for entry in raw_items:
            log = entry.get("log") or {}
            if log.get("archived"):
                continue

            jf = entry.get("jobFormat") or {}
            is_remote = bool(jf.get("remote"))
            is_parttime = bool(jf.get("parttime"))
            if not is_remote and not is_parttime:
                continue

            ext_id = str(entry.get("id") or "").strip()
            title = str(entry.get("position") or "").strip()
            if not ext_id or not title:
                continue

            comp = entry.get("company") or {}
            company_name = str(comp.get("name") or "").strip()
            comp_type = str(comp.get("type") or "")
            is_direct = comp_type == "1"

            salary_text = str(entry.get("salary") or "").strip() or None
            country = str(entry.get("country") or "").strip()
            city = str(entry.get("city") or "").strip()
            location = ", ".join(p for p in (country, city) if p)

            desc_parts: list[str] = []
            if is_remote:
                desc_parts.append("Удалённая работа.")
            if is_parttime:
                desc_parts.append("Частичная занятость.")
            if location:
                desc_parts.append(f"Локация: {location}.")
            if is_direct:
                desc_parts.append("Прямой работодатель на GeekJob.")
            elif comp_type == "3":
                desc_parts.append("Размещено рекрутером / частным агентством.")
            if log.get("modify"):
                desc_parts.append(f"Обновлено: {log['modify']}.")

            pub_at = _parse_sort_order_date(str(entry.get("sortOrder") or ""))

            results.append(
                RawVacancy(
                    source=self.source,
                    external_id=ext_id,
                    url=f"https://geekjob.ru/vacancy/{ext_id}",
                    title=title,
                    company_name=company_name,
                    description=" ".join(desc_parts),
                    salary_text=salary_text,
                    employment_type="part_time" if is_parttime else "",
                    is_remote=is_remote,
                    geo_raw=location or "РФ / СНГ",
                    published_at=pub_at,
                    source_trusted_employer=is_direct,
                )
            )
        return results
