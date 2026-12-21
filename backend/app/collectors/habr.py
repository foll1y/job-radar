import re
import xml.etree.ElementTree as ET

import httpx

from app.collectors.base import BaseCollector, CollectResult, parse_rss_date
from app.models import SourceConfig
from app.pipeline.deduplicator import RawVacancy


class HabrCareerCollector(BaseCollector):
    source = "habr"
    display_name = "Хабр Карьера"
    description = "Открытый RSS-фид удалённых вакансий (поддержка, модерация, тестирование)."
    supports_api = False

    QUERIES = ("поддержка", "саппорт", "модератор", "тестировщик", "оператор", "ассистент")

    async def collect(self, config: SourceConfig) -> CollectResult:
        items: list[RawVacancy] = []
        seen_ids: set[str] = set()
        errors: list[str] = []

        async with self.make_client() as client:
            for q in self.QUERIES:
                try:
                    resp = await client.get(
                        "https://career.habr.com/vacancies/rss",
                        params={"remote": "true", "q": q},
                    )
                    if resp.status_code != 200:
                        errors.append(f"q={q}: HTTP {resp.status_code}")
                        continue
                    for item in self._parse_rss(resp.text):
                        if item.external_id not in seen_ids:
                            seen_ids.add(item.external_id)
                            items.append(item)
                except (httpx.HTTPError, ET.ParseError) as exc:
                    errors.append(f"q={q}: {exc}")

        if not items and errors:
            return CollectResult(items=[], status="error", message="; ".join(errors))
        status = "partial" if errors else "ok"
        capped = items[:60]
        return CollectResult(
            items=capped,
            status=status,
            message=f"Собрано {len(capped)} вакансий из RSS Хабр Карьеры (всего в выдаче {len(items)}).",
        )

    def _parse_rss(self, xml_text: str) -> list[RawVacancy]:
        root = ET.fromstring(xml_text)
        results: list[RawVacancy] = []
        for node in root.findall("./channel/item"):
            raw_title = (node.findtext("title") or "").strip()
            link = (node.findtext("link") or "").strip()
            guid = (node.findtext("guid") or link).strip()
            author = (node.findtext("author") or "").strip()
            desc = (node.findtext("description") or "").strip()
            pub_at = parse_rss_date(node.findtext("pubDate"))

            # Strip boilerplate "Требуется «...»"
            m = re.match(r"Требуется\s+[«\"](.+)[»\"]$", raw_title)
            title = m.group(1).strip() if m else raw_title
            if not title or not link:
                continue

            results.append(
                RawVacancy(
                    source=self.source,
                    external_id=guid,
                    url=link,
                    title=title,
                    company_name=author,
                    description=desc,
                    is_remote=True,
                    geo_raw="РФ / СНГ",
                    published_at=pub_at,
                    source_trusted_employer=bool(author),
                )
            )
        return results
