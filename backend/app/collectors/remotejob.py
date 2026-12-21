import asyncio
from datetime import datetime, timezone
import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup
import httpx

from app.collectors.base import BaseCollector, CollectResult
from app.models import SourceConfig
from app.pipeline.deduplicator import RawVacancy

_RU_MONTHS = {
    "январ": 1,
    "феврал": 2,
    "март": 3,
    "апрел": 4,
    "ма": 5,
    "июн": 6,
    "июл": 7,
    "август": 8,
    "сентябр": 9,
    "октябр": 10,
    "ноябр": 11,
    "декабр": 12,
}


def _parse_ru_full_date(text: str) -> datetime | None:
    m = re.search(r"(\d{1,2})\s+([а-яё]+)\s+(\d{4})", text.lower())
    if not m:
        return None
    day = int(m.group(1))
    month_word = m.group(2)
    year = int(m.group(3))
    month = None
    for prefix, num in _RU_MONTHS.items():
        if month_word.startswith(prefix):
            month = num
            break
    if not month:
        return None
    try:
        return datetime(year, month, day, tzinfo=timezone.utc)
    except ValueError:
        return None


class RemoteJobCollector(BaseCollector):
    source = "remotejob"
    display_name = "Remote-job.ru"
    description = "Российская доска удалённых вакансий и проектных заданий (SSR)."
    supports_api = False

    SEARCH_MODES = ("vacancy", "project")

    async def collect(self, config: SourceConfig) -> CollectResult:
        items: list[RawVacancy] = []
        seen_ids: set[str] = set()
        errors: list[str] = []

        async with self.make_client() as client:
            for idx, mode in enumerate(self.SEARCH_MODES):
                if idx > 0:
                    await asyncio.sleep(0.6)
                try:
                    resp = await client.get(
                        "https://remote-job.ru/search",
                        params={"search[searchType]": mode},
                    )
                    if resp.status_code != 200:
                        errors.append(f"mode={mode}: HTTP {resp.status_code}")
                        continue
                    for item in self._parse_html(resp.text, search_type=mode):
                        if item.external_id not in seen_ids:
                            seen_ids.add(item.external_id)
                            items.append(item)
                except httpx.HTTPError as exc:
                    errors.append(f"mode={mode}: {exc}")

        if not items and errors:
            return CollectResult(items=[], status="error", message="; ".join(errors))
        capped = items[:40]
        status = "partial" if errors else "ok"
        msg = f"Собрано {len(capped)} вакансий/заданий с Remote-job.ru."
        if errors:
            msg += f" Ошибки: {'; '.join(errors)}"
        return CollectResult(items=capped, status=status, message=msg)

    def _parse_html(self, html_text: str, search_type: str = "vacancy") -> list[RawVacancy]:
        soup = BeautifulSoup(html_text, "lxml")
        cards = soup.select(".vacancy_item")
        results: list[RawVacancy] = []

        for card in cards:
            link_el = card.select_one("h2 a[href]")
            if not link_el:
                continue
            href = (link_el.get("href") or "").strip()
            title = re.sub(r"\s+", " ", link_el.get_text(" ", strip=True)).strip()
            if not href or not title:
                continue

            m_id = re.search(r"/(?:show|project_show)/(\d+)/", href)
            ext_id = f"{search_type}-{m_id.group(1)}" if m_id else href

            comp_el = card.select_one('a[href*="companyName="]')
            company_name = comp_el.get_text(" ", strip=True) if comp_el else ""

            ogrn_el = card.select_one('i[title*="ОГРН"]')
            trusted = ogrn_el is not None

            sal_el = card.select_one("h3")
            salary_text = None
            if sal_el:
                raw_sal = sal_el.get_text(" ", strip=True)
                low_sal = raw_sal.lower()
                if raw_sal and "не указан" not in low_sal and "по договорен" not in low_sal and "по договорён" not in low_sal:
                    salary_text = raw_sal

            pub_at = None
            for sm in card.select("small"):
                dt = _parse_ru_full_date(sm.get_text(" ", strip=True))
                if dt:
                    pub_at = dt
                    break

            # Extract body description excluding header/buttons
            desc_chunks: list[str] = []
            for p_el in card.select("p"):
                txt = p_el.get_text(" ", strip=True)
                if txt and len(txt) > 15:
                    desc_chunks.append(txt)
            if not desc_chunks:
                raw_lines = [
                    line.strip()
                    for line in card.get_text("\n", strip=True).splitlines()
                    if line.strip()
                ]
                skip_set = {title, company_name, salary_text or "", "Сообщить о нарушении"}
                desc_chunks = [ln for ln in raw_lines if ln not in skip_set and len(ln) > 25][:4]

            if trusted:
                desc_chunks.append("Работодатель подтвердил ОГРН / ОГРНИП.")

            results.append(
                RawVacancy(
                    source=self.source,
                    external_id=ext_id,
                    url=urljoin("https://remote-job.ru", href),
                    title=title,
                    company_name=company_name,
                    description=" ".join(desc_chunks).strip(),
                    salary_text=salary_text,
                    employment_type="project" if search_type == "project" else "",
                    is_remote=True,
                    geo_raw="РФ / СНГ",
                    published_at=pub_at,
                    source_trusted_employer=trusted,
                )
            )
        return results
