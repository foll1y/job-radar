import asyncio
import re

from bs4 import BeautifulSoup
import httpx

from app.collectors.base import BaseCollector, CollectResult, parse_iso_date
from app.models import SourceConfig
from app.pipeline.deduplicator import RawVacancy

DEFAULT_CHANNELS = [
    "theyseeku",         # Finder.work
    "call_rabota",       # IT Поддержка Работа Вакансии
    "normrabota",        # Норм работа
    "freelancetaverna",  # Фриланс Таверна
    "young_june",        # Young & Junior - вакансии IT
    "dddwork",           # Работа в медиа
    "careerspace",       # careerspace
    "remote_job_ru",     # Remote-job.ru TG
]

_AD_NOISE_RE = re.compile(
    r"(?:pinned a photo|#реклама\b|\berid[:=]|вебинар|мастер[- ]?класс|интенсив\b|марафон\b|подпишись на канал|курс со скидкой|собеседования,\s*но пока без оффера|открыт набор на поток|записывайся на курс)",
    re.I,
)

_SALARY_LINE_RE = re.compile(
    r"(?:(?:от|до)\s*)?\d[\d\s\u00a0,.]*(?:[kк]|тыс\.?)?(?:\s*(?:[-–—]|до)\s*\d[\d\s\u00a0,.]*(?:[kк]|тыс\.?)?)?\s*(?:₽|руб\.?|usd|\$|€|eur)",
    re.I,
)

_HASHTAG_ONLY_LINE = re.compile(r"^(?:#[\wа-яё+-]+\s*)+$", re.I)


def _strip_leading_decor(line: str) -> str:
    cleaned = re.sub(r"^(?:вакансия|ищем|требуется)\s*[:\-—–]?\s*", "", line.strip(), flags=re.I)
    cleaned = re.sub(r"^[^\wа-яёА-ЯЁ(«\"]+", "", cleaned).strip()
    return cleaned


def _extract_title_and_company(channel: str, lines: list[str], full_text: str) -> tuple[str, str]:
    content_lines = [
        ln.strip()
        for ln in lines
        if ln.strip() and not _HASHTAG_ONLY_LINE.match(ln.strip())
    ]
    if not content_lines:
        return "", f"Telegram @{channel}"

    first = _strip_leading_decor(content_lines[0])
    company = ""
    title = first

    # @call_rabota pipe format: "Интерлизинг | Специалист технической поддержки (L1)"
    if "|" in first:
        left, right = first.split("|", 1)
        left = left.strip()
        right = right.strip()
        if left and right and len(left) <= 55:
            company = left
            title = right

    # @theyseeku (Finder.work) 3-line header: Title / Salary / Company
    if not company and channel == "theyseeku" and len(content_lines) >= 3:
        maybe_sal = content_lines[1].strip()
        maybe_comp = content_lines[2].strip()
        if _SALARY_LINE_RE.search(maybe_sal) and 2 <= len(maybe_comp) <= 70 and not maybe_comp.lower().startswith("о компании"):
            company = maybe_comp

    # "Компания: XYZ" line anywhere near the top
    if not company:
        m_comp = re.search(r"компания\s*[:\-—–]\s*([^\n,;]{2,60})", full_text, re.I)
        if m_comp:
            company = m_comp.group(1).strip(" #«»\"'")

    # "X ищет Y" header format (common in @normrabota)
    if not company:
        m_seek = re.match(r"^([A-Za-zА-Яа-яЁё0-9._\-\s]{2,40}?)\s+ищет\s+(.+)$", first)
        if m_seek:
            company = m_seek.group(1).strip()
            title = m_seek.group(2).strip()

    if not company:
        company = f"Telegram @{channel}"

    return title[:180], company[:120]


def _pick_best_url(channel: str, post_id: str, links: list[str]) -> str:
    preferred_hosts = ("finder.work/vacancies", "hh.ru/vacancy", "career.habr.com", "remote-job.ru", "hirehi.ru", "hirify.me", "geekjob.ru")
    for href in links:
        low = href.lower()
        if any(h in low for h in preferred_hosts):
            return href.replace("&amp;", "&")
    for href in links:
        low = href.lower()
        if "t.me/" in low or "addlist" in low or "utm_medium=influence" in low:
            continue
        if href.startswith(("http://", "https://")):
            return href.replace("&amp;", "&")
    return f"https://t.me/{post_id}"


def parse_telegram_channel_html(channel: str, html_text: str, limit: int = 10) -> list[RawVacancy]:
    soup = BeautifulSoup(html_text, "lxml")
    wraps = soup.select(".tgme_widget_message_wrap")
    results: list[RawVacancy] = []

    for wrap in reversed(wraps):
        if len(results) >= limit:
            break
        msg = wrap.select_one(".tgme_widget_message")
        post_id = (msg.get("data-post") or "").strip() if msg else ""
        if not post_id:
            continue

        txt_el = wrap.select_one(".tgme_widget_message_text")
        if not txt_el:
            continue

        for br in txt_el.find_all("br"):
            br.replace_with("\n")
        raw_text = txt_el.get_text("", strip=False).strip()
        if len(raw_text) < 75:
            continue
        if _AD_NOISE_RE.search(raw_text):
            continue

        lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip()]
        title, company = _extract_title_and_company(channel, lines, raw_text)
        if not title or len(title) < 4:
            continue

        sal_match = _SALARY_LINE_RE.search(raw_text)
        salary_text = sal_match.group(0).strip() if sal_match else None

        links = [
            a.get("href") or ""
            for a in txt_el.select("a")
            if a.get("href") and not (a.get("href") or "").startswith("?q=")
        ]
        url = _pick_best_url(channel, post_id, links)

        time_el = wrap.select_one("time[datetime]")
        pub_at = parse_iso_date(time_el.get("datetime")) if time_el else None

        low = raw_text.lower()
        has_office_only = any(
            k in low for k in ("#офис", "#гибрид", "формат работы: офис", "формат работы: гибрид")
        )
        has_remote_hint = any(k in low for k in ("удалён", "удален", "remote", "онлайн"))
        is_remote = has_remote_hint or not has_office_only

        results.append(
            RawVacancy(
                source="telegram",
                external_id=post_id,
                url=url,
                title=title,
                company_name=company,
                description=raw_text[:3500],
                salary_text=salary_text,
                is_remote=is_remote,
                geo_raw="РФ / СНГ",
                published_at=pub_at,
            )
        )

    return results


class TelegramPublicCollector(BaseCollector):
    source = "telegram"
    display_name = "Telegram-каналы РФ"
    description = "Публичные ленты активных каналов (Finder.work, IT Поддержка, Норм работа, Фриланс Таверна, Young & Junior, dddwork, careerspace, Remote-job TG)."
    supports_api = False

    async def collect(self, config: SourceConfig) -> CollectResult:
        extra = config.extra_config or {}
        channels = extra.get("channels") or DEFAULT_CHANNELS
        if not isinstance(channels, list) or not channels:
            channels = DEFAULT_CHANNELS

        items: list[RawVacancy] = []
        seen_ids: set[str] = set()
        errors: list[str] = []

        async with self.make_client() as client:
            for idx, ch in enumerate(channels):
                ch_name = str(ch).lstrip("@").strip()
                if not ch_name:
                    continue
                if idx > 0:
                    await asyncio.sleep(0.3)
                try:
                    resp = await client.get(f"https://t.me/s/{ch_name}")
                    if resp.status_code != 200:
                        errors.append(f"@{ch_name}: HTTP {resp.status_code}")
                        continue
                    parsed = parse_telegram_channel_html(ch_name, resp.text, limit=10)
                    for item in parsed:
                        if item.external_id not in seen_ids:
                            seen_ids.add(item.external_id)
                            items.append(item)
                except httpx.HTTPError as exc:
                    errors.append(f"@{ch_name}: {exc}")

        if not items and errors:
            return CollectResult(items=[], status="error", message="; ".join(errors))
        capped = items[:65]
        status = "partial" if errors else "ok"
        msg = f"Собрано {len(capped)} постов из {len(channels)} публичных Telegram-каналов."
        if errors:
            msg += f" Ошибки: {'; '.join(errors)}"
        return CollectResult(items=capped, status=status, message=msg)
