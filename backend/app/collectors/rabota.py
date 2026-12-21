import asyncio
import re
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup
import httpx

from app.collectors.base import BaseCollector, CollectResult
from app.models import SourceConfig
from app.pipeline.deduplicator import RawVacancy


class RabotaRuCollector(BaseCollector):
    source = "rabota"
    display_name = "Rabota.ru"
    description = "Удалённые вакансии техподдержки, операторов чата и модераторов с Rabota.ru."
    supports_api = False

    QUERIES = (
        "удаленно поддержка",
        "удаленно оператор чата",
        "удаленно модератор",
    )

    async def collect(self, config: SourceConfig) -> CollectResult:
        items: list[RawVacancy] = []
        seen_ids: set[str] = set()
        errors: list[str] = []

        async with self.make_client() as client:
            for idx, q in enumerate(self.QUERIES):
                if idx > 0:
                    await asyncio.sleep(0.6)
                try:
                    resp = await client.get(
                        "https://www.rabota.ru/vacancy/",
                        params={"query": q, "sort": "date"},
                    )
                    if resp.status_code != 200:
                        errors.append(f"q={q}: HTTP {resp.status_code}")
                        continue
                    for item in self._parse_html(resp.text):
                        if item.external_id not in seen_ids:
                            seen_ids.add(item.external_id)
                            items.append(item)
                except httpx.HTTPError as exc:
                    errors.append(f"q={q}: {exc}")

        if not items and errors:
            return CollectResult(items=[], status="error", message="; ".join(errors))
        capped = items[:40]
        status = "partial" if errors else "ok"
        msg = f"Собрано {len(capped)} удалённых вакансий с Rabota.ru."
        if errors:
            msg += f" Ошибки: {'; '.join(errors)}"
        return CollectResult(items=capped, status=status, message=msg)

    def _parse_html(self, html_text: str) -> list[RawVacancy]:
        soup = BeautifulSoup(html_text, "lxml")
        cards = soup.select("article.vacancy-preview-card")
        results: list[RawVacancy] = []

        for card in cards:
            full_text = card.get_text(" ", strip=True)
            low_text = full_text.lower()
            # Strict remote guard so office-only search results do not leak in
            if "удалён" not in low_text and "удален" not in low_text:
                continue

            link_el = card.select_one('a[href*="/vacancy/"]')
            if not link_el:
                continue
            raw_href = (link_el.get("href") or "").strip()
            clean_path = urlparse(raw_href).path
            m_id = re.search(r"/vacancy/(\d+)/?", clean_path)
            if not m_id:
                continue
            ext_id = m_id.group(1)
            url = urljoin("https://www.rabota.ru", clean_path)

            title_el = card.select_one("h3, .vacancy-preview-card__title")
            title = title_el.get_text(" ", strip=True) if title_el else link_el.get_text(" ", strip=True)
            if not title:
                continue

            sal_el = card.select_one(".vacancy-preview-card__salary")
            salary_text = sal_el.get_text(" ", strip=True) if sal_el else None
            if salary_text and "договор" in salary_text.lower():
                salary_text = None

            comp_el = card.select_one(".vacancy-preview-card__company-name")
            company_name = comp_el.get_text(" ", strip=True) if comp_el else ""

            desc_el = card.select_one(".vacancy-preview-card__short-description")
            desc_parts = [desc_el.get_text(" ", strip=True)] if desc_el else []

            trusted = (
                "проверено работой.ру" in low_text
                or "проверено сбербизнес" in low_text
            )
            if trusted:
                desc_parts.append("Компания проверена на Rabota.ru.")
            desc_parts.append("Удалённая работа.")

            results.append(
                RawVacancy(
                    source=self.source,
                    external_id=ext_id,
                    url=url,
                    title=title,
                    company_name=company_name,
                    description=" ".join(p for p in desc_parts if p),
                    salary_text=salary_text,
                    is_remote=True,
                    geo_raw="РФ / СНГ",
                    source_trusted_employer=trusted,
                )
            )
        return results
