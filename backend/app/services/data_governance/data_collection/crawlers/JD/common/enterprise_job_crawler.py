#!/usr/bin/env python
"""Shared conservative crawler for public enterprise JD pages.

The crawler is intentionally small-scale and defensive:
- no login, cookies, captcha bypassing, or private endpoints;
- robots.txt is checked before fetching list/detail URLs;
- outputs the same raw JD block format consumed by the Spark normalizer.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import sys
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urljoin, urlparse
from urllib.request import Request, urlopen
from urllib.robotparser import RobotFileParser


DEFAULT_USER_AGENT = (
    "JobGraphKGResearchBot/0.1 "
    "(educational research; contact: configure-before-production)"
)


@dataclass(frozen=True)
class SearchEndpoint:
    url: str
    method: str = "GET"
    body: dict[str, Any] | None = None
    headers: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class EnterpriseCrawlerConfig:
    source_name: str
    source_domain: str
    allowed_domains: tuple[str, ...]
    search_urls: tuple[str, ...] = ()
    search_endpoints: tuple[SearchEndpoint, ...] = ()
    detail_url_patterns: tuple[str, ...] = ()
    detail_url_template: str | None = None
    job_id_keys: tuple[str, ...] = (
        "jobId",
        "job_id",
        "positionId",
        "jobUnionId",
        "postId",
        "recruitPostId",
        "requirementId",
        "requementId",
        "reqId",
        "code",
        "id",
    )
    job_url_prefix: str | None = None
    default_referer: str | None = None
    allow_list_only_records: bool = False
    keyword_aliases: dict[str, tuple[str, ...]] = field(default_factory=dict)
    ocr_enabled: bool = False
    ocr_source_url: str | None = None
    ocr_page_wait_ms: int = 2500


@dataclass
class CrawlIssue:
    url: str
    error: str


@dataclass
class JobSeed:
    detail_url: str
    job_id: str
    metadata: dict[str, Any]
    detail_text: str = ""


@dataclass
class RawJobPage:
    record_type: str
    source_name: str
    source_domain: str
    detail_url: str
    job_id: str
    crawled_at: str
    list_item_raw: dict[str, Any]
    detail_jd_text_raw: str


class VisibleTextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip_depth = 0
        self._parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style", "noscript", "svg"}:
            self._skip_depth += 1
        if tag in {"br", "p", "div", "li", "tr", "h1", "h2", "h3", "section", "pre"}:
            self._parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "noscript", "svg"} and self._skip_depth:
            self._skip_depth -= 1
        if tag in {"p", "div", "li", "tr", "h1", "h2", "h3", "section", "pre"}:
            self._parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._skip_depth:
            return
        value = data.strip()
        if value:
            self._parts.append(value)

    def text(self) -> str:
        text = "\n".join(self._parts)
        text = re.sub(r"[ \t\r\f\v]+", " ", text)
        text = re.sub(r"\n{3,}", "\n\n", text)
        return text.strip()


def run(config: EnterpriseCrawlerConfig) -> int:
    args = parse_args(config)
    issues: list[CrawlIssue] = []
    robots = RobotsCache(args.user_agent, strict=args.strict_robots)
    seeds = collect_input_seeds(args, config)

    for keyword in args.keyword:
        for page in range(1, args.pages + 1):
            try:
                seeds.extend(discover_from_keyword(config, keyword, page, args, robots))
            except Exception as exc:  # noqa: BLE001 - CLI should report and continue.
                issues.append(CrawlIssue(url=f"{config.source_domain}:{keyword}:{page}", error=str(exc)))

    should_run_ocr = (
        args.enable_ocr
        or args.ocr_image
        or args.ocr_image_dir
        or (config.ocr_enabled and not seeds)
    )
    if should_run_ocr:
        ocr_seeds, ocr_issues = discover_from_ocr_inputs(config, args)
        seeds.extend(ocr_seeds)
        issues.extend(ocr_issues)

    seeds = dedupe_seeds(seeds)
    if args.limit:
        seeds = seeds[: args.limit]

    if not seeds:
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        write_raw_text_blocks(output_path, [], issues, config)
        for issue in issues:
            print(f"Warning: {issue.url}: {issue.error}", file=sys.stderr, flush=True)
        empty_message = "No public JD detail URLs found for the requested keywords."
        print(empty_message if issues else f"[crawler-debug] {empty_message}", file=sys.stderr)
        return 2

    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text("", encoding="utf-8")
    records: list[RawJobPage] = []
    for index, seed in enumerate(seeds, start=1):
        try:
            validate_domain(seed.detail_url, config)
            detail_text = seed.detail_text
            if not detail_text:
                if not robots.can_fetch(seed.detail_url):
                    issues.append(CrawlIssue(url=seed.detail_url, error="Blocked by robots.txt"))
                    continue
                sleep(args.delay, args.jitter)
                detail_response = fetch_text(seed.detail_url, args.user_agent, referer=config.default_referer)
                detail_text = extract_text(detail_response)
            records.append(
                RawJobPage(
                    record_type="enterprise_job_detail_raw",
                    source_name=config.source_name,
                    source_domain=urlparse(seed.detail_url).netloc or config.source_domain,
                    detail_url=seed.detail_url,
                    job_id=seed.job_id or pick_job_id(seed.detail_url),
                    crawled_at=datetime.now(timezone.utc).isoformat(),
                    list_item_raw=seed.metadata,
                    detail_jd_text_raw=detail_text,
                )
            )
            append_raw_text_block(output_path, records[-1], len(records))
            print(f"[{index}/{len(seeds)}] collected raw page {seed.job_id or seed.detail_url}", flush=True)
        except Exception as exc:  # noqa: BLE001 - CLI should report and continue.
            issues.append(CrawlIssue(url=seed.detail_url, error=str(exc)))
            print(f"[{index}/{len(seeds)}] failed {seed.detail_url}: {exc}", file=sys.stderr, flush=True)

    # Rewrite once to append crawl issues and leave a canonical, complete file.
    write_raw_text_blocks(output_path, records, issues, config)
    print(f"Saved {len(records)} raw records to {output_path}", flush=True)
    if issues:
        print(f"{len(issues)} issues were recorded in the output file.", file=sys.stderr, flush=True)
    return 0 if records else 2


def parse_args(config: EnterpriseCrawlerConfig) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=f"Crawl public JD pages from {config.source_name}.")
    parser.add_argument("--detail-url", action="append", default=[], help="One public job detail URL.")
    parser.add_argument("--detail-urls-file", help="Text file containing one job detail URL per line.")
    parser.add_argument("--keyword", action="append", default=[], help="Search keyword. Can be repeated.")
    parser.add_argument("--pages", type=int, default=1, help="Pages per keyword.")
    parser.add_argument("--page-size", type=int, default=10, help="Records per page.")
    parser.add_argument("--output", default=f"Data/{config.source_domain}_raw_jobs.txt", help="Output raw text path.")
    parser.add_argument("--limit", type=int, default=100, help="Max detail pages to crawl.")
    parser.add_argument("--delay", type=float, default=3.0, help="Base delay between requests.")
    parser.add_argument("--jitter", type=float, default=1.5, help="Random extra delay.")
    parser.add_argument("--user-agent", default=DEFAULT_USER_AGENT, help="HTTP User-Agent.")
    parser.add_argument("--strict-robots", action="store_true", help="Fail closed if robots.txt cannot be read.")
    parser.add_argument("--enable-ocr", action="store_true", help="Enable screenshot/image OCR fallback.")
    parser.add_argument("--ocr-image", action="append", default=[], help="Local screenshot/image path to OCR.")
    parser.add_argument("--ocr-image-dir", help="Directory containing screenshots/images to OCR.")
    parser.add_argument("--ocr-screenshot-url", help="Page URL to screenshot before OCR.")
    parser.add_argument("--ocr-wait-ms", type=int, default=config.ocr_page_wait_ms, help="Wait after page load before screenshot.")
    return parser.parse_args()


def collect_input_seeds(args: argparse.Namespace, config: EnterpriseCrawlerConfig) -> list[JobSeed]:
    urls = list(args.detail_url)
    if args.detail_urls_file:
        path = Path(args.detail_urls_file)
        urls.extend(
            line.strip()
            for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.strip().startswith("#")
        )
    return [
        JobSeed(detail_url=url, job_id=pick_job_id(url), metadata={"input_type": "detail_url"})
        for url in urls
        if is_allowed_domain(url, config)
    ]


def discover_from_keyword(
    config: EnterpriseCrawlerConfig,
    keyword: str,
    page: int,
    args: argparse.Namespace,
    robots: "RobotsCache",
) -> list[JobSeed]:
    seeds: list[JobSeed] = []
    search_terms = [keyword, *config.keyword_aliases.get(keyword, ())]
    for search_term in search_terms:
        seeds.extend(discover_from_search_term(config, search_term, page, args, robots))
        if seeds:
            break
    return seeds


def discover_from_search_term(
    config: EnterpriseCrawlerConfig,
    keyword: str,
    page: int,
    args: argparse.Namespace,
    robots: "RobotsCache",
) -> list[JobSeed]:
    seeds: list[JobSeed] = []
    offset = max(0, page - 1) * max(args.page_size, 1)
    format_values = {
        "keyword": quote(keyword),
        "keyword_raw": keyword,
        "page": page,
        "page_size": args.page_size,
        "offset": offset,
    }

    for template in config.search_urls:
        try:
            url = template.format(**format_values)
            validate_domain(url, config)
            if not robots.can_fetch(url):
                continue
            sleep(args.delay, args.jitter)
            text = fetch_text(url, args.user_agent, referer=config.default_referer)
            seeds.extend(discover_seeds(url, text, config))
        except Exception as exc:  # noqa: BLE001 - try the next public entrypoint.
            print(f"Warning: search URL failed {template}: {exc}", file=sys.stderr, flush=True)

    for endpoint in config.search_endpoints:
        try:
            url = endpoint.url.format(**format_values)
            validate_domain(url, config)
            if not robots.can_fetch(url):
                continue
            sleep(args.delay, args.jitter)
            body = format_body(endpoint.body, format_values) if endpoint.body else None
            text = fetch_text(
                url,
                args.user_agent,
                method=endpoint.method,
                json_body=body,
                headers=endpoint.headers,
                referer=config.default_referer,
            )
            seeds.extend(discover_seeds(url, text, config))
        except Exception as exc:  # noqa: BLE001 - try the next public entrypoint.
            print(f"Warning: search endpoint failed {endpoint.url}: {exc}", file=sys.stderr, flush=True)

    return seeds


def discover_seeds(base_url: str, text: str, config: EnterpriseCrawlerConfig) -> list[JobSeed]:
    stripped = text.lstrip()
    if stripped.startswith("{") or stripped.startswith("["):
        return discover_seeds_from_json(base_url, json.loads(stripped), config)
    return discover_seeds_from_html(base_url, text, config)


def discover_seeds_from_html(base_url: str, html_text: str, config: EnterpriseCrawlerConfig) -> list[JobSeed]:
    html_text = html_text.replace("\\/", "/")
    seeds: list[JobSeed] = []
    for pattern in config.detail_url_patterns:
        for match in re.findall(pattern, html_text):
            value = match[0] if isinstance(match, tuple) else match
            detail_url = urljoin(base_url, value)
            if is_allowed_domain(detail_url, config):
                seeds.append(JobSeed(detail_url=detail_url, job_id=pick_job_id(detail_url), metadata={}))
    seeds.extend(discover_embedded_list_detail_seeds(base_url, html_text, config))
    if not seeds and config.allow_list_only_records:
        seeds.extend(discover_list_only_seeds(base_url, html_text, config))
    return seeds


def discover_embedded_list_detail_seeds(
    base_url: str,
    html_text: str,
    config: EnterpriseCrawlerConfig,
) -> list[JobSeed]:
    seeds: list[JobSeed] = []
    for key in ('"listDetailData":', '"jobList":', '"positionList":'):
        start = html_text.find(key)
        if start == -1:
            continue
        array_start = html_text.find("[", start + len(key))
        if array_start == -1:
            continue
        array_text = extract_balanced_json_array(html_text, array_start)
        if not array_text:
            continue
        try:
            payload = json.loads(array_text)
        except json.JSONDecodeError:
            continue
        if isinstance(payload, list):
            seeds.extend(
                seed
                for item in payload
                if isinstance(item, dict)
                for seed in [seed_from_mapping(base_url, item, config)]
                if seed is not None
            )
    return seeds


def extract_balanced_json_array(text: str, start: int) -> str:
    depth = 0
    in_string = False
    escaped = False
    for index in range(start, len(text)):
        char = text[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "[":
            depth += 1
        elif char == "]":
            depth -= 1
            if depth == 0:
                return text[start : index + 1]
    return ""


def discover_list_only_seeds(
    base_url: str,
    html_text: str,
    config: EnterpriseCrawlerConfig,
) -> list[JobSeed]:
    lines = [
        line
        for line in normalize_text_lines(extract_text(html_text))
        if line not in {"收藏", "操作", "职位名称", "发布时间", "热门搜索："}
        and not line.startswith("[Input")
    ]
    start = 0
    for marker in ("热招职位", "社会招聘"):
        if marker in lines:
            start = lines.index(marker) + 1
            break

    seeds: list[JobSeed] = []
    for index, line in enumerate(lines[start:], start=start):
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", line):
            continue
        if index < 3:
            continue
        title = lines[index - 3].strip()
        category = lines[index - 2].strip()
        city = lines[index - 1].strip()
        if not title or title in {"职位类别", "工作地点"}:
            continue
        stable_key = hashlib.sha1(f"{title}|{category}|{city}|{line}".encode("utf-8")).hexdigest()[:12]
        job_id = f"list_{stable_key}"
        detail_url = f"{base_url.split('#', 1)[0]}#jd-{job_id}"
        metadata = {
            "source": "official_list_page",
            "title": title,
            "job_title": title,
            "job_category": category,
            "city": city,
            "published_at": line,
            "company_name": config.source_name,
        }
        detail_text = "\n".join(
            [
                f"职位名称: {title}",
                f"职位类别: {category}",
                f"工作地点: {city}",
                f"发布时间: {line}",
                f"公司: {config.source_name}",
                "说明: 该记录来自企业官方公开职位列表页，未发现可访问的详情页链接。",
            ]
        )
        seeds.append(
            JobSeed(
                detail_url=detail_url,
                job_id=job_id,
                metadata=metadata,
                detail_text=detail_text,
            )
        )
    return seeds


def discover_seeds_from_json(base_url: str, payload: Any, config: EnterpriseCrawlerConfig) -> list[JobSeed]:
    seeds: list[JobSeed] = []

    def walk(value: Any) -> None:
        if isinstance(value, dict):
            seed = seed_from_mapping(base_url, value, config)
            if seed:
                seeds.append(seed)
            for item in value.values():
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)
        elif isinstance(value, str):
            for pattern in config.detail_url_patterns:
                for match in re.findall(pattern, value):
                    matched = match[0] if isinstance(match, tuple) else match
                    detail_url = urljoin(base_url, matched)
                    if is_allowed_domain(detail_url, config):
                        seeds.append(JobSeed(detail_url=detail_url, job_id=pick_job_id(detail_url), metadata={}))

    walk(payload)
    return seeds


def discover_from_ocr_inputs(
    config: EnterpriseCrawlerConfig,
    args: argparse.Namespace,
) -> tuple[list[JobSeed], list[CrawlIssue]]:
    seeds: list[JobSeed] = []
    issues: list[CrawlIssue] = []
    image_paths = collect_ocr_image_paths(args)
    screenshot_url = args.ocr_screenshot_url or config.ocr_source_url

    if not image_paths and screenshot_url:
        try:
            image_paths.append(capture_url_screenshot(screenshot_url, args, config))
        except Exception as exc:  # noqa: BLE001 - OCR is an optional heterogeneous path.
            issues.append(CrawlIssue(url=screenshot_url, error=f"OCR screenshot failed: {exc}"))

    for image_path in image_paths:
        try:
            text = extract_text_from_image(image_path)
        except Exception as exc:  # noqa: BLE001 - keep regular crawl fallback intact.
            issues.append(CrawlIssue(url=str(image_path), error=f"OCR failed: {exc}"))
            continue
        if len(text.strip()) < 20:
            issues.append(CrawlIssue(url=str(image_path), error="OCR text is too short"))
            continue
        stable_key = hashlib.sha1(f"{image_path}|{text[:200]}".encode("utf-8")).hexdigest()[:12]
        job_id = f"ocr_{stable_key}"
        source_url = screenshot_url or (config.ocr_source_url or config.default_referer or "")
        detail_url = f"{source_url or image_path.resolve().as_uri()}#ocr-{stable_key}"
        metadata = {
            "input_type": "image_ocr",
            "source_mode": "image_ocr",
            "ingestion_method": "screenshot_ocr",
            "ocr_engine": "rapidocr",
            "ocr_image": str(image_path),
            "company_name": config.source_name,
            "source_url": source_url,
        }
        detail_text = "\n".join(
            [
                "ingestion_method: screenshot_ocr",
                f"company: {config.source_name}",
                f"source_url: {source_url}",
                "ocr_text:",
                text,
            ]
        )
        seeds.append(
            JobSeed(
                detail_url=detail_url,
                job_id=job_id,
                metadata=metadata,
                detail_text=detail_text,
            )
        )
    return seeds, issues


def collect_ocr_image_paths(args: argparse.Namespace) -> list[Path]:
    paths = [Path(value) for value in args.ocr_image if str(value).strip()]
    if args.ocr_image_dir:
        directory = Path(args.ocr_image_dir)
        for pattern in ("*.png", "*.jpg", "*.jpeg", "*.bmp", "*.webp"):
            paths.extend(directory.glob(pattern))
    seen: set[Path] = set()
    result: list[Path] = []
    for path in paths:
        resolved = path.resolve()
        if resolved in seen:
            continue
        seen.add(resolved)
        result.append(resolved)
    return result


def capture_url_screenshot(
    url: str,
    args: argparse.Namespace,
    config: EnterpriseCrawlerConfig,
) -> Path:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RuntimeError(
            "Python Playwright is not installed; provide --ocr-image or install playwright."
        ) from exc

    output_dir = Path(args.output).parent / "ocr_screenshots"
    output_dir.mkdir(parents=True, exist_ok=True)
    stable_key = hashlib.sha1(url.encode("utf-8")).hexdigest()[:12]
    screenshot_path = output_dir / f"{config.source_domain.replace('.', '_')}_{stable_key}.png"
    with sync_playwright() as playwright:
        errors: list[str] = []
        candidates = (
            ("playwright-chromium", playwright.chromium, {}),
            ("system-chrome", playwright.chromium, {"channel": "chrome"}),
            ("system-edge", playwright.chromium, {"channel": "msedge"}),
            ("playwright-webkit-safari", playwright.webkit, {}),
        )
        for label, browser_type, launch_options in candidates:
            browser = None
            try:
                browser = browser_type.launch(headless=True, **launch_options)
                page = browser.new_page(viewport={"width": 1440, "height": 1600})
                page.goto(url, wait_until="networkidle", timeout=45000)
                page.wait_for_timeout(max(0, int(args.ocr_wait_ms)))
                page.screenshot(path=str(screenshot_path), full_page=True)
                return screenshot_path
            except Exception as exc:  # noqa: BLE001 - try the next browser engine.
                errors.append(f"{label}: {exc}")
            finally:
                if browser is not None:
                    browser.close()
        raise RuntimeError("All screenshot browsers failed: " + " | ".join(errors))


def extract_text_from_image(image_path: Path) -> str:
    if not image_path.exists():
        raise FileNotFoundError(str(image_path))
    try:
        from rapidocr import RapidOCR
    except ImportError as exc:
        raise RuntimeError("rapidocr is not installed") from exc
    engine = RapidOCR()
    result = engine(str(image_path))
    return coerce_ocr_result_text(result)


def coerce_ocr_result_text(result: Any) -> str:
    if result is None:
        return ""
    txts = getattr(result, "txts", None)
    if txts:
        return "\n".join(str(value) for value in txts if str(value).strip())
    if isinstance(result, tuple) and result:
        return coerce_ocr_result_text(result[0])
    if isinstance(result, list):
        lines: list[str] = []
        for item in result:
            if isinstance(item, str):
                lines.append(item)
                continue
            if isinstance(item, (list, tuple)):
                for value in item:
                    if isinstance(value, str):
                        lines.append(value)
                        break
        return "\n".join(line.strip() for line in lines if line.strip())
    return str(result)


def seed_from_mapping(base_url: str, value: dict[str, Any], config: EnterpriseCrawlerConfig) -> JobSeed | None:
    title = first_value(
        value,
        "title",
        "name",
        "job_title",
        "jobName",
        "positionName",
        "positionNameOpen",
        "recruitPostName",
        "descriptor",
    )
    job_id = str(first_value(value, *config.job_id_keys) or "")
    url_value = first_value(value, "url", "detailUrl", "detail_url", "externalUrl", "href")
    external_path = first_value(value, "externalPath", "external_path")

    detail_url = ""
    if isinstance(url_value, str) and url_value:
        detail_url = urljoin(base_url, url_value)
    elif isinstance(external_path, str) and external_path and config.job_url_prefix:
        detail_url = urljoin(config.job_url_prefix, external_path)
    elif job_id and config.detail_url_template:
        detail_url = config.detail_url_template.format(job_id=quote(job_id), job_id_raw=job_id)

    if not detail_url or not is_allowed_domain(detail_url, config):
        return None
    if not title and not url_value and not external_path:
        return None

    return JobSeed(
        detail_url=detail_url,
        job_id=job_id or pick_job_id(detail_url),
        metadata=value,
        detail_text=extract_json_job_text(value),
    )


def extract_json_job_text(value: dict[str, Any]) -> str:
    preferred_keys = (
        "title",
        "name",
        "job_title",
        "jobName",
        "RecruitPostName",
        "positionName",
        "positionNameOpen",
        "recruitPostName",
        "descriptor",
        "company",
        "companyName",
        "department",
        "departmentIntro",
        "city",
        "CountryName",
        "LocationName",
        "location",
        "workPlace",
        "locationsText",
        "BGName",
        "ProductName",
        "CategoryName",
        "workYear",
        "jobFamily",
        "jobFamilyGroup",
        "publishDate",
        "updateDate",
        "LastUpdateTime",
        "refreshTime",
        "description",
        "desc",
        "jobDescription",
        "mainBusiness",
        "jobDuty",
        "jobRequirement",
        "jobRequire",
        "requirement",
        "Requirement",
        "requirements",
        "workContent",
        "serviceCondition",
        "qualification",
        "qualifications",
        "responsibility",
        "Responsibility",
        "responsibilities",
    )
    parts: list[str] = []
    for key in preferred_keys:
        if key in value:
            parts.append(f"{key}: {to_text(value[key])}")
    return "\n".join(part for part in parts if part.strip())


def to_text(value: Any) -> str:
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    return str(value or "")


def first_value(value: dict[str, Any], *keys: str) -> Any:
    lowered = {str(key).lower(): item for key, item in value.items()}
    for key in keys:
        if key in value and value[key] not in (None, ""):
            return value[key]
        item = lowered.get(key.lower())
        if item not in (None, ""):
            return item
    return None


def format_body(value: Any, values: dict[str, Any]) -> Any:
    if isinstance(value, dict):
        return {key: format_body(item, values) for key, item in value.items()}
    if isinstance(value, list):
        return [format_body(item, values) for item in value]
    if isinstance(value, str):
        if value == "{page_size}":
            return values["page_size"]
        if value == "{offset}":
            return values["offset"]
        if value == "{page}":
            return values["page"]
        return value.format(**values)
    return value


def fetch_text(
    url: str,
    user_agent: str,
    method: str = "GET",
    json_body: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    referer: str | None = None,
) -> str:
    request_headers = {
        "User-Agent": user_agent,
        "Accept": "application/json,text/html,*/*;q=0.8",
    }
    if referer:
        request_headers["Referer"] = referer
    if headers:
        request_headers.update(headers)
    data = None
    if json_body is not None:
        content_type = request_headers.get("Content-Type", "application/json")
        if content_type.startswith("application/x-www-form-urlencoded"):
            data = urlencode(json_body, doseq=True).encode("utf-8")
        else:
            data = json.dumps(json_body, ensure_ascii=False).encode("utf-8")
            request_headers["Content-Type"] = "application/json"
    request = Request(url, data=data, headers=request_headers, method=method.upper())
    try:
        with urlopen(request, timeout=30) as response:
            content = response.read()
            encoding = response.headers.get_content_charset() or "utf-8"
    except HTTPError as exc:
        detail = decode_text(exc.read(), "utf-8")
        raise RuntimeError(f"HTTP {exc.code}: {detail[:300]}") from exc
    except URLError as exc:
        raise RuntimeError(f"Network error: {exc.reason}") from exc

    return decode_text(content, encoding)


def extract_text(value: str) -> str:
    stripped = value.lstrip()
    if stripped.startswith("{") or stripped.startswith("["):
        return json.dumps(json.loads(stripped), ensure_ascii=False, indent=2)
    extractor = VisibleTextExtractor()
    extractor.feed(value)
    return "\n".join(normalize_text_lines(extractor.text()))


def normalize_text_lines(text: str) -> list[str]:
    return [
        value
        for value in (re.sub(r"\s+", " ", line).strip() for line in text.splitlines())
        if value
    ]


def write_raw_text_blocks(
    output_path: Path,
    records: list[RawJobPage],
    issues: list[CrawlIssue],
    config: EnterpriseCrawlerConfig,
) -> None:
    with output_path.open("w", encoding="utf-8", newline="\n") as file:
        for index, record in enumerate(records, start=1):
            file.write(format_raw_text_block(record, index))
        for index, issue in enumerate(issues, start=1):
            file.write(f"===== CRAWL ISSUE {index} START =====\n")
            file.write(
                json.dumps(
                    {
                        "record_type": "crawl_issue",
                        "source_name": config.source_name,
                        "crawled_at": datetime.now(timezone.utc).isoformat(),
                        **asdict(issue),
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
            file.write(f"\n===== CRAWL ISSUE {index} END =====\n\n")


def append_raw_text_block(output_path: Path, record: RawJobPage, index: int) -> None:
    """Flush one collected JD immediately so interrupted runs keep prior records."""

    with output_path.open("a", encoding="utf-8", newline="\n") as file:
        file.write(format_raw_text_block(record, index))
        file.flush()


def format_raw_text_block(record: RawJobPage, index: int) -> str:
    metadata = asdict(record)
    detail_jd_text = metadata.pop("detail_jd_text_raw")
    parts = [
        f"===== JD {index} START =====\n",
        "metadata_and_list_item_raw:\n",
        json.dumps(metadata, ensure_ascii=False, indent=2),
        "\n\ndetail_jd_text_raw:\n",
        detail_jd_text,
    ]
    if not detail_jd_text.endswith("\n"):
        parts.append("\n")
    parts.append(f"===== JD {index} END =====\n\n")
    return "".join(parts)


def validate_domain(url: str, config: EnterpriseCrawlerConfig) -> None:
    if not is_allowed_domain(url, config):
        raise ValueError(f"URL is outside allowed domains for {config.source_name}: {url}")


def is_allowed_domain(url: str, config: EnterpriseCrawlerConfig) -> bool:
    parsed = urlparse(url)
    host = parsed.netloc.lower()
    if parsed.scheme not in {"http", "https"}:
        return False
    return any(host == domain or host.endswith(f".{domain}") for domain in config.allowed_domains)


def pick_job_id(url: str) -> str:
    parsed = urlparse(url)
    candidates = [
        segment
        for segment in parsed.path.strip("/").split("/")
        if segment and re.search(r"[A-Za-z0-9]", segment)
    ]
    return candidates[-1] if candidates else ""


def dedupe_seeds(seeds: list[JobSeed]) -> list[JobSeed]:
    seen: set[str] = set()
    result: list[JobSeed] = []
    for seed in seeds:
        key = seed.detail_url
        if key in seen:
            continue
        seen.add(key)
        result.append(seed)
    return result


def sleep(delay: float, jitter: float) -> None:
    if delay <= 0 and jitter <= 0:
        return
    time.sleep(max(0, delay) + random.uniform(0, max(0, jitter)))


class RobotsCache:
    def __init__(self, user_agent: str, strict: bool = False) -> None:
        self.user_agent = user_agent
        self.strict = strict
        self._cache: dict[str, RobotFileParser | None] = {}

    def can_fetch(self, url: str) -> bool:
        parsed = urlparse(url)
        root = f"{parsed.scheme}://{parsed.netloc}"
        if root not in self._cache:
            self._cache[root] = self._read(root)
        parser = self._cache[root]
        if parser is None:
            return not self.strict
        return parser.can_fetch(self.user_agent, url)

    def _read(self, root: str) -> RobotFileParser | None:
        parser = RobotFileParser()
        robots_url = f"{root}/robots.txt"
        parser.set_url(robots_url)
        try:
            request = Request(
                robots_url,
                headers={"User-Agent": self.user_agent, "Accept": "text/plain,*/*;q=0.8"},
            )
            with urlopen(request, timeout=15) as response:
                content = response.read()
                encoding = response.headers.get_content_charset() or "utf-8"
            text = decode_text(content, encoding)
            parser.parse(text.splitlines())
            return parser
        except HTTPError as exc:
            if exc.code == 404:
                parser.allow_all = True
                return parser
            print(f"Warning: could not read {robots_url}: HTTP {exc.code}", file=sys.stderr)
            return None
        except Exception as exc:  # noqa: BLE001 - robots errors vary by platform.
            print(f"Warning: could not read {robots_url}: {exc}", file=sys.stderr)
            return None


def decode_text(content: bytes, preferred_encoding: str) -> str:
    candidates = ["utf-8"]
    if preferred_encoding and preferred_encoding.lower() not in {"utf-8", "utf8"}:
        candidates.append(preferred_encoding)
    candidates.extend(["gb18030", "gbk", "latin-1"])
    for candidate in candidates:
        try:
            return content.decode(candidate)
        except (LookupError, UnicodeDecodeError):
            continue
    return content.decode("utf-8", errors="replace")
