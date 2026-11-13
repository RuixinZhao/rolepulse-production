"""掘金 technical evidence crawler."""


async def collect(service, client, payload, limit):
    records = []
    for query in service._queries(payload, "juejin_keywords"):
        response = await client.post(
            "https://api.juejin.cn/search_api/v1/search",
            params={"aid": "2608", "uuid": "0"},
            json={"key_word": query, "id_type": 0, "cursor": "0", "limit": min(20, int(payload.get("per_page") or 10)), "search_type": 0},
        )
        response.raise_for_status()
        for wrapper in response.json().get("data", []):
            item = wrapper.get("result_model") or wrapper
            article_id = item.get("article_id") or item.get("item_id")
            title = item.get("title") or item.get("article_info", {}).get("title")
            brief = item.get("brief_content") or item.get("article_info", {}).get("brief_content")
            records.append(service._raw("juejin", f"https://juejin.cn/post/{article_id}" if article_id else "https://juejin.cn/search", title, f"{title or ''}\n{brief or ''}", service._unix_date(item.get("ctime") or item.get("article_info", {}).get("ctime")), {"query": query, "article_id": article_id}))
            if len(records) >= limit:
                return service._dedupe(records)
        await service._delay(payload)
    return service._dedupe(records)[:limit]
