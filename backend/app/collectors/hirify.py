import asyncio
import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup
import httpx

from app.collectors.base import BaseCollector, CollectResult, parse_iso_date, parse_relative_ru_date
from app.config import settings
from app.models import SourceConfig
from app.pipeline.deduplicator import RawVacancy
from app.pipeline.normalizer import HIDDEN_COMPANY_PLACEHOLDER


class HirifyCollector(BaseCollector):
    source = "hirify"
    display_name = "Hirify.me"
    description = "Бесплатный режим: публичные подборки поддержки (у части Global-вакансий компания скрыта). API-режим: REST API Hirify Plus."
    supports_api = True

    LISTING_URLS = (
        "https://hirify.me/customer-support-remote-jobs",
        "https://hirify.me/en/customer-support-worldwide-remote-jobs",
    )

    async def collect(self, config: SourceConfig) -> CollectResult:
        api_key = (config.api_key or settings.hirify_api_key or "").strip()
        if config.mode == "api" and api_key:
            return await self._collect_api(api_key)
        return await self._collect_free()

    async def _collect_free(self) -> CollectResult:
        items: list[RawVacancy] = []
        seen_ids: set[str] = set()
        errors: list[str] = []

        async with self.make_client() as client:
            for idx, url in enumerate(self.LISTING_URLS):
                if idx > 0:
                    await asyncio.sleep(1.0)
                try:
                    resp = await client.get(url)
                    if resp.status_code != 200:
                        errors.append(f"{url}: HTTP {resp.status_code}")
                        continue
                    parsed = self._parse_listing_html(resp.text)
                    for item in parsed:
                        if item.external_id not in seen_ids:
                            seen_ids.add(item.external_id)
                            items.append(item)
                except httpx.HTTPError as exc:
                    errors.append(f"{url}: {exc}")

        if not items and errors:
            return CollectResult(items=[], status="error", message="; ".join(errors))
        status = "partial" if errors else "ok"
        msg = f"Собрано {len(items)} карточек (бесплатный SSR; часть компаний скрыта до Hirify Plus)."
        if errors:
            msg += f" Ошибки: {'; '.join(errors)}"
        return CollectResult(items=items[:40], status=status, message=msg)

    def _parse_listing_html(self, html_text: str) -> list[RawVacancy]:
        soup = BeautifulSoup(html_text, "lxml")
        cards = soup.select("a.vacancy-card-link")
        results: list[RawVacancy] = []

        for card in cards:
            href = (card.get("href") or "").strip()
            if not href:
                continue
            m = re.search(r"/jobs/(\d+)", href)
            ext_id = m.group(1) if m else href.strip("/").replace("/", "-")

            title_el = card.select_one("h3.title, .title")
            title = title_el.get_text(" ", strip=True) if title_el else ""
            if not title:
                continue

            blurred_el = card.select_one(".blurred-company")
            comp_el = card.select_one(".company")
            is_hidden = blurred_el is not None
            raw_company = comp_el.get_text(" ", strip=True) if comp_el else ""
            if is_hidden or "company hidden" in raw_company.lower():
                is_hidden = True
                company_name = HIDDEN_COMPANY_PLACEHOLDER
            else:
                company_name = raw_company

            common_tags = [t.get_text(" ", strip=True) for t in card.select(".common-tags .tag")]
            skill_tags = [
                t.get_text(" ", strip=True)
                for t in card.select(".vacancy-tags .tag")
                if "more-tags" not in (t.get("class") or [])
            ]

            date_el = card.select_one(".date-full, .date-short")
            pub_at = parse_relative_ru_date(date_el.get_text(" ", strip=True)) if date_el else None

            salary_el = card.select_one(".salary")
            salary_text = None
            if salary_el:
                raw_sal = "".join(s.get_text(strip=True) for s in salary_el.find_all("span")) or salary_el.get_text(" ", strip=True)
                raw_sal = raw_sal.strip()
                # Hirify free preview sometimes shows truncated values like "4€"; skip single-digit ambiguity
                digits = re.sub(r"\D", "", raw_sal)
                if len(digits) >= 2:
                    salary_text = raw_sal

            emp_type = ""
            geo_parts: list[str] = []
            is_remote = True
            for tag in common_tags:
                tl = tag.lower()
                if tl in ("parttime", "part-time", "fulltime", "full-time", "project", "contract"):
                    emp_type = tl
                elif "onsite" in tl and "remote" not in tl:
                    is_remote = False
                    geo_parts.append(tag)
                else:
                    geo_parts.append(tag)

            geo_raw = ", ".join(geo_parts) if geo_parts else "Worldwide"
            desc_parts = [f"Теги: {', '.join(common_tags)}."] if common_tags else []
            if skill_tags:
                desc_parts.append(f"Навыки: {', '.join(skill_tags)}.")
            if is_hidden:
                desc_parts.append("Название компании скрыто на бесплатном тарифе Hirify.Global.")
            desc_parts.append("Подробное описание и отклик доступны на hirify.me.")

            results.append(
                RawVacancy(
                    source=self.source,
                    external_id=ext_id,
                    url=urljoin("https://hirify.me", href),
                    title=title,
                    company_name=company_name,
                    description=" ".join(desc_parts),
                    salary_text=salary_text,
                    employment_type=emp_type,
                    is_remote=is_remote,
                    geo_raw=geo_raw,
                    skills=skill_tags[:12],
                    published_at=pub_at,
                    is_hidden_company_placeholder=is_hidden,
                )
            )
            if len(results) >= 25:
                break

        return results

    async def _collect_api(self, api_key: str) -> CollectResult:
        headers = {"Authorization": f"Bearer {api_key}"}
        items: list[RawVacancy] = []
        async with self.make_client(headers=headers) as client:
            try:
                resp = await client.get(
                    "https://api.hirify.me/api/agent/vacancies",
                    params={"per_page": 30, "page": 1},
                )
                if resp.status_code in (401, 403):
                    return CollectResult(
                        items=[],
                        status="error",
                        message=f"Hirify API вернул {resp.status_code}: проверьте персональный токен Hirify Plus.",
                    )
                resp.raise_for_status()
                payload = resp.json()
                raw_list = payload.get("data") or payload.get("vacancies") or payload.get("items") or []
                for entry in raw_list:
                    mapped = map_hirify_payload(entry)
                    if mapped:
                        items.append(mapped)
            except httpx.HTTPError as exc:
                return CollectResult(items=[], status="error", message=f"Ошибка Hirify API: {exc}")

        return CollectResult(
            items=items,
            status="ok",
            message=f"Собрано {len(items)} вакансий через официальный Hirify API.",
        )


def map_hirify_payload(data: dict) -> RawVacancy | None:
    title = (data.get("title") or data.get("position") or "").strip()
    if not title:
        return None
    ext_id = str(data.get("id") or data.get("slug") or title)
    slug = data.get("slug") or ext_id
    url = data.get("url") or data.get("link") or f"https://hirify.me/jobs/{slug}"
    if url.startswith("/"):
        url = urljoin("https://hirify.me", url)
    company = data.get("company") or data.get("company_name") or ""
    if isinstance(company, dict):
        company = company.get("name") or ""
    is_hidden = not company or "company hidden" in str(company).lower()
    if is_hidden:
        company = HIDDEN_COMPANY_PLACEHOLDER
    desc = data.get("description") or data.get("body") or data.get("text") or ""
    s_min = data.get("salary_min") or data.get("salary_from")
    s_max = data.get("salary_max") or data.get("salary_to")
    s_curr = data.get("salary_currency") or data.get("currency")
    s_text = data.get("salary") if isinstance(data.get("salary"), str) else None
    skills = data.get("skills") or data.get("tags") or []
    if not isinstance(skills, list):
        skills = []
    norm_skills = [s.get("name", "") if isinstance(s, dict) else str(s) for s in skills]
    geo = data.get("location") or data.get("country") or ("Worldwide" if data.get("global_remote") else "")
    pub = parse_iso_date(data.get("published_at") or data.get("updated_at") or data.get("created_at"))
    return RawVacancy(
        source="hirify",
        external_id=ext_id,
        url=url,
        title=title,
        company_name=str(company),
        description=str(desc),
        salary_text=s_text,
        salary_min=s_min,
        salary_max=s_max,
        salary_currency=s_curr,
        employment_type=str(data.get("job_type") or data.get("work_type") or data.get("employment_type") or ""),
        is_remote="onsite" not in str(data.get("format") or "").lower(),
        geo_raw=str(geo),
        skills=[s for s in norm_skills if s][:15],
        published_at=pub,
        is_hidden_company_placeholder=is_hidden,
    )
