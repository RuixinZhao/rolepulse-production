"""GitHub technical evidence crawler."""

import os


async def collect(service, client, payload, limit):
    queries = service._queries(payload, "github_queries")
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    token = os.getenv(str(payload.get("github_token_env") or "GITHUB_TOKEN"), "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    records = []
    for query in queries:
        for page in range(1, int(payload.get("pages") or 1) + 1):
            response = await client.get(
                "https://api.github.com/search/repositories",
                params={"q": query, "sort": "updated", "order": "desc", "per_page": payload.get("per_page", 10), "page": page},
                headers=headers,
            )
            response.raise_for_status()
            for item in response.json().get("items", []):
                content = "\n".join(filter(None, [item.get("full_name"), item.get("description"), " ".join(item.get("topics") or [])]))
                records.append(service._raw("github", item.get("html_url"), item.get("full_name"), content, item.get("updated_at"), {"query": query, "stars": item.get("stargazers_count"), "forks": item.get("forks_count"), "language": item.get("language")}))
                if len(records) >= limit:
                    return service._dedupe(records)
            await service._delay(payload)
    return service._dedupe(records)[:limit]
