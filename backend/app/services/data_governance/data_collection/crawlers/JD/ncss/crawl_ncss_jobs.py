#!/usr/bin/env python
"""Conservative NCSS public raw-data crawler.

This script is designed for small-scale educational/research collection. It does
not log in, bypass captchas, use personal cookies, or scrape non-NCSS domains.

Typical usage:

    python backend/app/services/data_governance/data_collection/crawlers/JD/ncss/crawl_ncss_jobs.py --detail-url https://job.ncss.cn/student/jobs/xxx/detail.html
    python backend/app/services/data_governance/data_collection/crawlers/JD/ncss/crawl_ncss_jobs.py --detail-urls-file urls.txt --output Data/ncss_raw_jobs.txt
    python backend/app/services/data_governance/data_collection/crawlers/JD/ncss/crawl_ncss_jobs.py --discover-from https://job.ncss.cn/student/jobs/index.html
"""

from __future__ import annotations

import argparse
import json
import random
import re
import sys
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urljoin, urlparse
from urllib.request import Request, urlopen
from urllib.robotparser import RobotFileParser


DEFAULT_USER_AGENT = (
    "JobGraphKGResearchBot/0.1 "
    "(educational research; contact: configure-before-production)"
)

DETAIL_URL_RE = re.compile(
    r"https?://[^\"'<>\\\s]+/student/jobs/[^\"'<>\\\s]+/detail\.html"
    r"|/student/jobs/[^\"'<>\\\s]+/detail\.html"
)

@dataclass
class CrawlIssue:
    url: str
    error: str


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


def main() -> int:
    args = parse_args()
    detail_urls = collect_input_urls(args)
    issues: list[CrawlIssue] = []
    seed_metadata_by_url: dict[str, dict[str, Any]] = {}

    robots = RobotsCache(args.user_agent, strict=args.strict_robots)

    if args.discover_from:
        for url in args.discover_from:
            sleep(args.delay, args.jitter)
            try:
                detail_urls.extend(
                    discover_detail_urls(url, args, robots, seed_metadata_by_url)
                )
            except Exception as exc:  # noqa: BLE001 - CLI should report and continue.
                issues.append(CrawlIssue(url=url, error=str(exc)))

    if args.keyword:
        for keyword in args.keyword:
            for page in range(1, args.pages + 1):
                sleep(args.delay, args.jitter)
                url = build_jobs_api_url(keyword, page, args.page_size)
                try:
                    detail_urls.extend(
                        discover_detail_urls(url, args, robots, seed_metadata_by_url)
                    )
                except Exception as exc:  # noqa: BLE001 - CLI should report and continue.
                    issues.append(CrawlIssue(url=url, error=str(exc)))

    detail_urls = dedupe_preserve_order(detail_urls)
    if args.limit:
        detail_urls = detail_urls[: args.limit]

    if not detail_urls:
        print(
            "No detail URLs found. Provide --detail-url/--detail-urls-file, "
            "or pass a page/API URL with --discover-from.",
            file=sys.stderr,
        )
        return 2

    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text("", encoding="utf-8")
    records: list[RawJobPage] = []
    for index, url in enumerate(detail_urls, start=1):
        try:
            validate_ncss_url(url)
            if not robots.can_fetch(url):
                issues.append(CrawlIssue(url=url, error="Blocked by robots.txt"))
                continue
            sleep(args.delay, args.jitter)
            detail_html = fetch_text(url, args.user_agent)
            list_item_raw = seed_metadata_by_url.get(url, {})
            record = RawJobPage(
                record_type="ncss_job_detail_raw",
                source_name="国家大学生就业服务平台",
                source_domain=urlparse(url).netloc,
                detail_url=url,
                job_id=pick_job_id(url),
                crawled_at=datetime.now(timezone.utc).isoformat(),
                list_item_raw=list_item_raw,
                detail_jd_text_raw=extract_raw_jd_text(detail_html),
            )
            records.append(record)
            append_raw_text_block(output_path, record, len(records))
            print(f"[{index}/{len(detail_urls)}] collected raw page {record.job_id or url}")
        except Exception as exc:  # noqa: BLE001 - CLI should report and continue.
            issues.append(CrawlIssue(url=url, error=str(exc)))
            print(f"[{index}/{len(detail_urls)}] failed {url}: {exc}", file=sys.stderr)

    # Rewrite once to append crawl issues and leave a canonical, complete file.
    write_raw_text_blocks(output_path, records, issues)
    print(f"Saved {len(records)} raw records to {output_path}")
    if issues:
        print(f"{len(issues)} issues were recorded in the output file.", file=sys.stderr)
    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Crawl public NCSS raw job pages.")
    parser.add_argument("--detail-url", action="append", default=[], help="One NCSS job detail URL.")
    parser.add_argument(
        "--detail-urls-file",
        help="Text file containing one NCSS job detail URL per line.",
    )
    parser.add_argument(
        "--discover-from",
        action="append",
        default=[],
        help="NCSS list/search/API URL to scan for job detail links.",
    )
    parser.add_argument(
        "--keyword",
        action="append",
        default=[],
        help="Search keyword for the public NCSS job list API. Can be repeated.",
    )
    parser.add_argument("--pages", type=int, default=1, help="Pages per keyword.")
    parser.add_argument("--page-size", type=int, default=10, help="Records per API page.")
    parser.add_argument(
        "--output",
        default="Data/ncss_raw_jobs.txt",
        help="Output raw text path. Default: Data/ncss_raw_jobs.txt",
    )
    parser.add_argument("--limit", type=int, default=100, help="Max detail pages to crawl.")
    parser.add_argument("--delay", type=float, default=3.0, help="Base delay between requests.")
    parser.add_argument("--jitter", type=float, default=1.5, help="Random extra delay.")
    parser.add_argument(
        "--user-agent",
        default=DEFAULT_USER_AGENT,
        help="HTTP User-Agent. Configure contact info before larger collection.",
    )
    parser.add_argument(
        "--strict-robots",
        action="store_true",
        help="Fail closed if robots.txt cannot be read.",
    )
    return parser.parse_args()


def collect_input_urls(args: argparse.Namespace) -> list[str]:
    urls = list(args.detail_url)
    if args.detail_urls_file:
        path = Path(args.detail_urls_file)
        for line in path.read_text(encoding="utf-8").splitlines():
            value = line.strip()
            if value and not value.startswith("#"):
                urls.append(value)
    return urls


def discover_detail_urls(
    url: str,
    args: argparse.Namespace,
    robots: "RobotsCache",
    metadata_by_url: dict[str, dict[str, Any]] | None = None,
) -> list[str]:
    validate_ncss_url(url)
    if not robots.can_fetch(url):
        raise RuntimeError("Blocked by robots.txt")
    text = fetch_text(url, args.user_agent)
    if looks_like_json(text):
        return discover_detail_urls_from_json(url, json.loads(text), metadata_by_url)
    return discover_detail_urls_from_html(url, text)


def discover_detail_urls_from_html(base_url: str, html_text: str) -> list[str]:
    html_text = html_text.replace("\\/", "/")
    urls = []
    for match in DETAIL_URL_RE.findall(html_text):
        urls.append(urljoin(base_url, match))
    return dedupe_preserve_order(urls)


def discover_detail_urls_from_json(
    base_url: str,
    payload: Any,
    metadata_by_url: dict[str, dict[str, Any]] | None = None,
) -> list[str]:
    urls: list[str] = []

    def walk(value: Any) -> None:
        if isinstance(value, dict):
            job_id = value.get("jobId") or value.get("job_id")
            if isinstance(job_id, str) and job_id.strip():
                detail_url = urljoin(base_url, f"/student/jobs/{job_id.strip()}/detail.html")
                urls.append(detail_url)
                if metadata_by_url is not None:
                    metadata_by_url[detail_url] = value
            for item in value.values():
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)
        elif isinstance(value, str):
            if "/student/jobs/" in value and "detail.html" in value:
                urls.append(urljoin(base_url, value))

    walk(payload)
    return dedupe_preserve_order(urls)


def build_jobs_api_url(keyword: str, page: int, page_size: int) -> str:
    params = {
        "jobType": "",
        "areaCode": "",
        "jobName": keyword,
        "monthPay": "",
        "industrySectors": "",
        "property": "",
        "categoryCode": "",
        "memberLevel": "",
        "recruitType": "",
        "offset": str(max(page, 1)),
        "limit": str(max(min(page_size, 50), 1)),
        "keyUnits": "",
        "degreeCode": "",
        "sourcesName": "",
        "sourcesType": "",
    }
    return "https://job.ncss.cn/student/jobs/jobslist/ajax/?" + urlencode(params)


def pick_job_id(url: str) -> str:
    match = re.search(r"/student/jobs/([^/]+)/detail\.html", url)
    return match.group(1) if match else ""


def extract_raw_jd_text(detail_html: str) -> str:
    extractor = VisibleTextExtractor()
    extractor.feed(detail_html)
    lines = normalize_text_lines(extractor.text())
    if not lines:
        return ""

    start = find_first_index(lines, {"职位详情"})
    end = find_first_index(
        lines,
        {
            "看了该职位的人还会看",
            "投诉",
            "举报",
            "意见",
            "反馈",
            "简历投递确认",
        },
        start + 1 if start != -1 else 0,
    )
    if start != -1:
        selected = lines[start:end if end != -1 else len(lines)]
    else:
        selected = lines

    selected = drop_site_noise(selected)
    return "\n".join(selected).strip()


def normalize_text_lines(text: str) -> list[str]:
    lines = []
    for line in text.splitlines():
        value = re.sub(r"\s+", " ", line).strip()
        if value:
            lines.append(value)
    return lines


def find_first_index(lines: list[str], markers: set[str], start: int = 0) -> int:
    for index in range(max(start, 0), len(lines)):
        if lines[index] in markers:
            return index
    return -1


def drop_site_noise(lines: list[str]) -> list[str]:
    noise = {
        "职位详情",
        "扫码快速投递简历",
        "收藏",
        "取消",
        "分享",
        "分享给朋友",
        "投递简历",
        "更多",
        "×",
        "提示",
        "确定",
    }
    return [line for line in lines if line not in noise]


def write_raw_text_blocks(
    output_path: Path,
    records: list[RawJobPage],
    issues: list[CrawlIssue],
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
                        "source_name": "国家大学生就业服务平台",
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


def fetch_text(url: str, user_agent: str) -> str:
    request = Request(
        url,
        headers={
            "User-Agent": user_agent,
            "Accept": "application/json,text/html,*/*;q=0.8",
            "Referer": "https://job.ncss.cn/student/jobs/index.html",
            "X-Requested-With": "XMLHttpRequest",
        },
    )
    try:
        with urlopen(request, timeout=30) as response:
            content = response.read()
            encoding = response.headers.get_content_charset() or "utf-8"
    except HTTPError as exc:
        raise RuntimeError(f"HTTP {exc.code}") from exc
    except URLError as exc:
        raise RuntimeError(f"Network error: {exc.reason}") from exc

    for candidate in (encoding, "utf-8", "gb18030"):
        try:
            return content.decode(candidate)
        except UnicodeDecodeError:
            continue
    return content.decode("utf-8", errors="replace")


def validate_ncss_url(url: str) -> None:
    parsed = urlparse(url)
    host = parsed.netloc.lower()
    if parsed.scheme not in {"http", "https"}:
        raise ValueError(f"Only http/https URLs are supported: {url}")
    if not (host == "ncss.cn" or host.endswith(".ncss.cn")):
        raise ValueError(f"Only NCSS domains are allowed: {url}")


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
        parser.set_url(f"{root}/robots.txt")
        try:
            parser.read()
            return parser
        except Exception as exc:  # noqa: BLE001 - robots errors vary by platform.
            print(f"Warning: could not read {root}/robots.txt: {exc}", file=sys.stderr)
            return None


def looks_like_json(text: str) -> bool:
    stripped = text.lstrip()
    return stripped.startswith("{") or stripped.startswith("[")


def dedupe_preserve_order(values: list[str]) -> list[str]:
    seen = set()
    result = []
    for value in values:
        if value not in seen:
            seen.add(value)
            result.append(value)
    return result


def sleep(delay: float, jitter: float) -> None:
    if delay <= 0 and jitter <= 0:
        return
    time.sleep(max(0, delay) + random.uniform(0, max(0, jitter)))


if __name__ == "__main__":
    raise SystemExit(main())
