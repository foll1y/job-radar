import xml.etree.ElementTree as ET

import httpx

from app.collectors.base import BaseCollector, CollectResult, parse_rss_date
from app.models import SourceConfig
from app.pipeline.deduplicator import RawVacancy


class WeWorkRemotelyCollector(BaseCollector):
    source = "wwr"
    display_name = "WeWorkRemotely"
    description = "Открытый RSS-фид категории Customer Support (международная удалёнка)."
    supports_api = False

    FEED_URL = "https://weworkremotely.com/categories/remote-customer-support-jobs.rss"

    async def collect(self, config: SourceConfig) -> CollectResult:
        items: list[RawVacancy] = []
        async with self.make_client() as client:
            try:
                resp = await client.get(self.FEED_URL)
                resp.raise_for_status()
                root = ET.fromstring(resp.text)
                for node in root.findall("./channel/item")[:25]:
                    raw_title = (node.findtext("title") or "").strip()
                    link = (node.findtext("link") or "").strip()
                    guid = (node.findtext("guid") or link).strip()
                    desc = (node.findtext("description") or "").strip()
                    region = (node.findtext("region") or "").strip()
                    pub_at = parse_rss_date(node.findtext("pubDate"))

                    company = ""
                    title = raw_title
                    if ":" in raw_title:
                        left, right = raw_title.split(":", 1)
                        if left.strip() and right.strip():
                            company = left.strip()
                            title = right.strip()
                    if not title or not link:
                        continue

                    items.append(
                        RawVacancy(
                            source=self.source,
                            external_id=guid,
                            url=link,
                            title=title,
                            company_name=company,
                            description=desc,
                            is_remote=True,
                            geo_raw=region or "Worldwide",
                            published_at=pub_at,
                        )
                    )
            except (httpx.HTTPError, ET.ParseError) as exc:
                return CollectResult(items=[], status="error", message=f"Ошибка WWR RSS: {exc}")

        return CollectResult(
            items=items,
            status="ok",
            message=f"Собрано {len(items)} вакансий из WeWorkRemotely RSS.",
        )
