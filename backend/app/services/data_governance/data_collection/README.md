# 4.1.1 Multi-Source Data Collection

This module owns the backend code for data collection.

- `service.py`: task orchestration for the current crawl -> normalize update flow.
- `crawlers/`: website-specific raw data crawlers. Add one script per source site.
- `normalizers/`: scripts that convert raw collected data into backend-consumable JD records.

Crawler architecture:

- `crawlers/JD/<source>/crawl_<source>_jobs.*`: one executable entry per source. Entries contain only source-specific URLs, identifiers, selectors, field mappings, and exceptions.
- `crawlers/JD/common/providers/`: provider-facing entry points for Feishu ATS, Moka, JSON APIs, browser DOM/API collection, and company-specific ATS protocols. Node company entries must import one of these modules instead of selecting a provider with a string.
- `crawlers/JD/common/runtime/`: provider-neutral CLI parsing, keyword planning, and raw output formatting.
- `crawlers/JD/common/enterprise_job_crawler.mjs`: shared Node orchestration and compatibility engine. Provider selection is owned by `providers/`.
- `crawlers/JD/common/enterprise_job_crawler.py`: shared Python crawl contract used by Python source entries.

Crawler example:

- `crawlers/JD/ncss/crawl_ncss_jobs.mjs`: preferred NCSS public API/detail crawler; the Python entry remains as a compatibility fallback.

Current normalizer:

- `normalizers/normalize_ncss_jobs_with_spark.py`: Spark X2 OpenAI-compatible NCSS raw JD normalizer.
