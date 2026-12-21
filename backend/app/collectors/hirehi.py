import asyncio
import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup
import httpx

from app.collectors.base import BaseCollector, CollectResult, parse_iso_date, parse_relative_ru_date
from app.config import settings
from app.models import SourceConfig
from app.pipeline.deduplicator import RawVacancy


_RELEVANCE_RE = re.compile(
    r"(поддерж|саппорт|support|чат|chat|модера|qa|тестир|оператор|ассистент|assistant|part[- ]?time|частичн|проект|junior|джуниор|content|контент|helpdesk|service desk)",
    re.I,
)


class HireHiCollector(BaseCollector):
    source = "hirehi"
    display_name = "HireHi.ru"
    description = "Бесплатный режим: публичные каталоги удалённой техподдержки и РФ. API-режим: POST /api/v1/jobs/search (HireHi PRO)."
    supports_api = True

    LISTING_URLS = (
        ("https://hirehi.ru/remote-technical-support-specialist-jobs", False),
        ("https://hirehi.ru/remote-technical-support-engineer-jobs", False),
        ("https://hirehi.ru/remote-qa-jobs", False),
        ("https://hirehi.ru/remote-russia-jobs", True),
    )

    async def collect(self, config: SourceConfig) -> CollectResult:
        api_key = (config.api_key or settings.hirehi_api_key or "").strip()
        if config.mode == "api" and api_key:
            return await self._collect_api(api_key)
        return await self._collect_free()

    async def _collect_free(self) -> CollectResult:
        items: list[RawVacancy] = []
        seen_ids: set[str] = set()
        errors: list[str] = []

        async with self.make_client() as client:
            for idx, (url, filter_relevant) in enumerate(self.LISTING_URLS):
                if idx > 0:
                    await asyncio.sleep(0.8)
                try:
                    resp = await client.get(url)
                    if resp.status_code != 200:
                        errors.append(f"{url}: HTTP {resp.status_code}")
                        continue
                    parsed = self._parse_listing_html(resp.text, filter_relevant=filter_relevant)
                    for item in parsed:
                        if item.external_id not in seen_ids:
                            seen_ids.add(item.external_id)
                            items.append(item)
                except httpx.HTTPError as exc:
                    errors.append(f"{url}: {exc}")

        if not items and errors:
            return CollectResult(items=[], status="error", message="; ".join(errors))
        capped = items[:65]
        status = "partial" if errors else "ok"
        msg = f"Собрано {len(capped)} карточек (бесплатный SSR-каталог)."
        if errors:
            msg += f" Ошибки: {'; '.join(errors)}"
        return CollectResult(items=capped, status=status, message=msg)

    def _parse_listing_html(self, html_text: str, filter_relevant: bool = False) -> list[RawVacancy]:
        soup = BeautifulSoup(html_text, "lxml")
        cards = soup.select("a.job-card")
        results: list[RawVacancy] = []

        for card in cards:
            href = (card.get("href") or "").strip()
            ext_id = (card.get("data-id") or "").strip()
            if not href:
                continue
            if not ext_id:
                m = re.search(r"-(\d+)$", href)
                ext_id = m.group(1) if m else href

            title_el = card.select_one(".job-title")
            title = title_el.get_text(" ", strip=True) if title_el else ""
            if not title:
                continue

            comp_el = card.select_one(".job-company-name-text")
            company = comp_el.get_text(" ", strip=True) if comp_el else ""

            salary_el = card.select_one(".job-salary-value")
            salary_text = salary_el.get_text(" ", strip=True) if salary_el else None

            date_el = card.select_one(".job-published-date")
            pub_at = None
            if date_el:
                pub_at = parse_iso_date(date_el.get("data-date")) or parse_relative_ru_date(
                    date_el.get_text(" ", strip=True)
                )

            tags = [t.get_text(" ", strip=True) for t in card.select(".job-tag")]
            cat = (card.get("data-category") or "").strip()
            level_el = card.select_one(".job-level")
            format_el = card.select_one(".job-format")
            fmt_text = format_el.get_text(" ", strip=True) if format_el else "удалённо"
            lvl_text = level_el.get_text(" ", strip=True) if level_el else ""

            if filter_relevant and not _RELEVANCE_RE.search(f"{title} {cat} {lvl_text} {' '.join(tags)}"):
                continue

            skills = [s for s in (cat, lvl_text) if s]
            is_remote = any(
                w in fmt_text.lower() for w in ("удалён", "удален", "remote")
            ) or "remote-" in href.lower()
            desc_parts = [f"Формат: {fmt_text}."]
            if lvl_text:
                desc_parts.append(f"Уровень: {lvl_text}.")
            if cat:
                desc_parts.append(f"Категория на HireHi: {cat}.")
            desc_parts.append("Полное описание и контакты доступны по ссылке на HireHi.")

            results.append(
                RawVacancy(
                    source=self.source,
                    external_id=ext_id,
                    url=urljoin("https://hirehi.ru", href),
                    title=title.capitalize() if title.islower() else title,
                    company_name=company,
                    description=" ".join(desc_parts),
                    salary_text=salary_text,
                    is_remote=is_remote,
                    geo_raw=fmt_text,
                    skills=skills,
                    published_at=pub_at,
                )
            )
            if len(results) >= 30:
                break

        return results

    async def _collect_api(self, api_key: str) -> CollectResult:
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        items: list[RawVacancy] = []
        async with self.make_client(headers=headers) as client:
            try:
                resp = await client.post(
                    "https://hirehi.ru/api/v1/jobs/search",
                    json={"filters": {"search": "поддержка"}, "size": 20},
                )
                if resp.status_code in (401, 403):
                    return CollectResult(
                        items=[],
                        status="error",
                        message=f"HireHi API вернул {resp.status_code}: проверьте ключ HireHi PRO в настройках.",
                    )
                resp.raise_for_status()
                jobs = resp.json().get("jobs") or []
                ids = [j.get("id") for j in jobs if j.get("id") is not None]
                cards_map: dict[int, dict] = {}
                for i in range(0, min(len(ids), 20), 5):
                    batch = ids[i : i + 5]
                    c_resp = await client.post(
                        "https://hirehi.ru/api/v1/jobs/cards", json={"ids": batch}
                    )
                    if c_resp.status_code == 200:
                        for cj in c_resp.json().get("jobs") or []:
                            if cj.get("id") is not None:
                                cards_map[cj["id"]] = cj

                for j in jobs:
                    jid = j.get("id")
                    full = cards_map.get(jid, j)
                    item = map_hirehi_payload(full)
                    if item:
                        items.append(item)
            except httpx.HTTPError as exc:
                return CollectResult(items=[], status="error", message=f"Ошибка HireHi API: {exc}")

        return CollectResult(
            items=items,
            status="ok",
            message=f"Собрано {len(items)} вакансий через официальный HireHi API.",
        )


def map_hirehi_payload(data: dict) -> RawVacancy | None:
    title = (data.get("title") or data.get("name") or "").strip()
    if not title:
        return None
    ext_id = str(data.get("id") or data.get("slug") or title)
    url = data.get("url") or data.get("link") or f"https://hirehi.ru/vacancies/{ext_id}"
    if url.startswith("/"):
        url = urljoin("https://hirehi.ru", url)
    company = data.get("company") or data.get("company_name") or ""
    if isinstance(company, dict):
        company = company.get("name") or ""
    desc = data.get("description") or data.get("text") or data.get("summary") or ""
    salary_raw = data.get("salary")
    salary_text = salary_raw if isinstance(salary_raw, str) else None
    s_min = data.get("salary_min") or (salary_raw.get("from") if isinstance(salary_raw, dict) else None)
    s_max = data.get("salary_max") or (salary_raw.get("to") if isinstance(salary_raw, dict) else None)
    s_curr = data.get("currency") or (salary_raw.get("currency") if isinstance(salary_raw, dict) else None)
    geo = data.get("location") or data.get("format") or "РФ / СНГ"
    skills = data.get("skills") or data.get("tags") or []
    if not isinstance(skills, list):
        skills = []
    pub = parse_iso_date(data.get("published_at") or data.get("created_at"))
    return RawVacancy(
        source="hirehi",
        external_id=ext_id,
        url=url,
        title=title,
        company_name=str(company),
        description=str(desc),
        salary_text=salary_text,
        salary_min=s_min,
        salary_max=s_max,
        salary_currency=s_curr,
        employment_type=str(data.get("employment_type") or data.get("work_type") or ""),
        is_remote=bool(data.get("is_remote", True)),
        geo_raw=str(geo),
        skills=[str(s) for s in skills[:15]],
        published_at=pub,
    )
