"""博客园 technical evidence crawler."""


async def collect(service, client, payload, limit):
    response = await client.get("https://feed.cnblogs.com/blog/sitehome/rss")
    response.raise_for_status()
    return service._rss_records(
        "cnblogs", response.text, service._queries(payload, "cnblogs_keywords"), limit
    )
