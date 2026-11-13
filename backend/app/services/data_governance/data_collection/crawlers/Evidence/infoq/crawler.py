"""InfoQ technical evidence crawler."""

import httpx
import xml.etree.ElementTree as ET


async def collect(service, client, payload, limit):
    errors: list[str] = []
    for feed_url in ("https://www.infoq.cn/feed", "https://www.infoq.com/feed/"):
        try:
            response = await client.get(feed_url)
            response.raise_for_status()
            records = service._rss_records(
                "infoq", response.text, service._queries(payload, "infoq_keywords"), limit
            )
            if records:
                return records
        except (httpx.HTTPError, ET.ParseError) as exc:
            errors.append(f"{feed_url}: {type(exc).__name__}: {exc}")
    raise RuntimeError("; ".join(errors) or "InfoQ feeds returned no matching records.")
