"""Stack Overflow technical evidence crawler."""

from html import unescape


async def collect(service, client, payload, limit):
    records = []
    for query in service._queries(payload, "stackoverflow_queries"):
        for page in range(1, int(payload.get("pages") or 1) + 1):
            response = await client.get(
                "https://api.stackexchange.com/2.3/search/advanced",
                params={"site": "stackoverflow", "order": "desc", "sort": "activity", "q": query, "filter": "withbody", "pagesize": payload.get("per_page", 10), "page": page},
            )
            response.raise_for_status()
            for item in response.json().get("items", []):
                content = f"{unescape(str(item.get('title') or ''))}\n{service._strip_html(str(item.get('body') or ''))}"
                records.append(service._raw("stackoverflow", item.get("link"), unescape(str(item.get("title") or "")), content, service._unix_date(item.get("creation_date")), {"query": query, "question_id": item.get("question_id"), "score": item.get("score"), "tags": item.get("tags", [])}))
                if len(records) >= limit:
                    return service._dedupe(records)
            await service._delay(payload)
    return service._dedupe(records)[:limit]
