import re
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit


TRACKING_QUERY_PREFIXES = ("utm_",)
TRACKING_QUERY_KEYS = {
    "spm",
    "from",
    "source",
    "channel",
    "campaign",
    "ref",
    "refer",
    "timestamp",
    "_",
}

JOB_ID_QUERY_KEYS = {
    "jobid",
    "job_id",
    "positionid",
    "position_id",
    "postid",
    "post_id",
    "id",
}

JOB_ID_PATH_PATTERNS = (
    re.compile(r"/(?:job|jobs|position|positions|post|posts|detail|details)/([a-zA-Z0-9_-]{4,})"),
    re.compile(r"/([a-zA-Z0-9_-]{6,})(?:\.html?)?$"),
)


@dataclass(frozen=True)
class UrlCompanyDuplicateResult:
    duplicate_type: str
    score: float
    reason: str


class UrlCompanyMatcher:
    """URL 和企业字段比对：URL 作强证据，企业字段作组合辅助证据。"""

    def prepare_record(self, record: dict[str, Any]) -> None:
        source_url = str(record.get("source_url") or "")
        normalized_url = self.normalize_url(source_url)
        source_domain = self.source_domain(normalized_url)
        source_object_key = self.source_object_key(record, normalized_url)
        source_job_key = (
            source_object_key
            if source_object_key and not source_object_key.startswith(("github:", "stackoverflow:"))
            else self.source_job_key(record, normalized_url)
        )
        record["normalized_source_url"] = normalized_url
        if source_domain and not record.get("source_domain"):
            record["source_domain"] = source_domain
        record["source_object_key"] = source_object_key
        record["source_job_key"] = source_job_key

    def duplicate_result(
        self,
        left: dict[str, Any],
        right: dict[str, Any],
        include_company_match: bool = True,
    ) -> UrlCompanyDuplicateResult | None:
        same_url = self.same_normalized_url(left, right)
        if same_url:
            return UrlCompanyDuplicateResult(
                "exact_duplicate",
                1.0,
                f"normalized source URL matched: {same_url}",
            )

        same_job_key = self.same_source_job_key(left, right)
        if same_job_key:
            return UrlCompanyDuplicateResult(
                "exact_duplicate",
                0.98,
                f"source job key matched: {same_job_key}",
            )

        same_object_key = self.same_source_object_key(left, right)
        if same_object_key:
            return UrlCompanyDuplicateResult(
                "exact_duplicate",
                0.98,
                f"source object key matched: {same_object_key}",
            )

        if include_company_match and self.same_company_title_city(left, right):
            text_similarity = self._ratio(left.get("normalized_text", ""), right.get("normalized_text", ""))
            if text_similarity >= 0.85:
                return UrlCompanyDuplicateResult(
                    "near_duplicate",
                    max(0.88, text_similarity),
                    "same company group, title and city with high text similarity",
                )
        return None

    def normalize_url(self, url: str) -> str:
        value = str(url or "").strip()
        if not value:
            return ""
        if not re.match(r"^https?://", value, flags=re.I):
            value = f"https://{value}"
        parsed = urlsplit(value)
        scheme = parsed.scheme.lower()
        host = parsed.hostname.lower() if parsed.hostname else parsed.netloc.lower()
        port = parsed.port
        if port and not ((scheme == "http" and port == 80) or (scheme == "https" and port == 443)):
            host = f"{host}:{port}"
        if host.startswith("www."):
            host = host[4:]
        path = re.sub(r"/+", "/", parsed.path).rstrip("/")
        path = self._normalize_source_path(host, path)
        query_items = []
        for key, item_value in parse_qsl(parsed.query, keep_blank_values=True):
            lowered_key = key.lower()
            if lowered_key in TRACKING_QUERY_KEYS:
                continue
            if any(lowered_key.startswith(prefix) for prefix in TRACKING_QUERY_PREFIXES):
                continue
            query_items.append((lowered_key, item_value))
        query = urlencode(sorted(query_items))
        normalized = f"{host}{path}"
        if query:
            normalized = f"{normalized}?{query}"
        if self._is_domain_only(normalized):
            return ""
        return normalized

    def source_domain(self, normalized_url: str) -> str:
        return normalized_url.split("/", 1)[0].split("?", 1)[0].lower() if normalized_url else ""

    def source_object_key(self, record: dict[str, Any], normalized_url: str) -> str:
        domain = self.source_domain(normalized_url)
        if not domain:
            return ""
        if "stackoverflow.com" in domain:
            question_id = self.extract_stackoverflow_question_id(normalized_url)
            return f"stackoverflow:question:{question_id}" if question_id else ""
        if domain == "github.com":
            repo = self.extract_github_repo(normalized_url)
            return f"github:{repo}" if repo else ""
        job_id = self.extract_job_id(normalized_url)
        if not job_id:
            raw_job_id = str(record.get("job_id") or "").strip()
            if raw_job_id and not raw_job_id.startswith("row_"):
                job_id = raw_job_id
        return f"{domain}:{job_id}" if job_id else ""

    def source_job_key(self, record: dict[str, Any], normalized_url: str) -> str:
        job_id = self.extract_job_id(normalized_url)
        domain = str(record.get("source_domain") or "").lower()
        if not domain and normalized_url:
            domain = normalized_url.split("/", 1)[0]
        if not job_id:
            raw_job_id = str(record.get("job_id") or "").strip()
            if raw_job_id and not raw_job_id.startswith("row_"):
                job_id = raw_job_id
        if not domain or not job_id:
            return ""
        return f"{domain}:{job_id}"

    def extract_job_id(self, normalized_url: str) -> str:
        if not normalized_url:
            return ""
        parsed = urlsplit(f"https://{normalized_url}")
        path = parsed.path.lower()
        if any(path.startswith(prefix) for prefix in ("/search", "/list", "/lists")):
            return ""
        for key, value in parse_qsl(parsed.query):
            if key.lower() in JOB_ID_QUERY_KEYS and value:
                return value
        for pattern in JOB_ID_PATH_PATTERNS:
            match = pattern.search(parsed.path)
            if match:
                candidate = match.group(1)
                if candidate.lower() not in {"search", "list", "lists", "jobs", "positions"}:
                    return candidate
        return ""

    def extract_stackoverflow_question_id(self, normalized_url: str) -> str:
        if not normalized_url:
            return ""
        parsed = urlsplit(f"https://{normalized_url}")
        match = re.search(r"/questions/(\d+)", parsed.path)
        return match.group(1) if match else ""

    def extract_github_repo(self, normalized_url: str) -> str:
        if not normalized_url:
            return ""
        parsed = urlsplit(f"https://{normalized_url}")
        parts = [part for part in parsed.path.strip("/").split("/") if part]
        if len(parts) < 2:
            return ""
        owner = parts[0].lower()
        repo = re.sub(r"\.git$", "", parts[1], flags=re.I).lower()
        if owner and repo:
            return f"{owner}/{repo}"
        return ""

    def same_normalized_url(self, left: dict[str, Any], right: dict[str, Any]) -> str:
        left_url = str(left.get("normalized_source_url") or "")
        right_url = str(right.get("normalized_source_url") or "")
        if left_url and left_url == right_url and self._looks_like_job_detail_url(left_url):
            return left_url
        return ""

    def same_source_job_key(self, left: dict[str, Any], right: dict[str, Any]) -> str:
        left_key = str(left.get("source_job_key") or "")
        right_key = str(right.get("source_job_key") or "")
        if left_key and left_key == right_key:
            return left_key
        return ""

    def same_source_object_key(self, left: dict[str, Any], right: dict[str, Any]) -> str:
        left_key = str(left.get("source_object_key") or "")
        right_key = str(right.get("source_object_key") or "")
        if left_key and left_key == right_key:
            return left_key
        return ""

    def same_company_title_city(self, left: dict[str, Any], right: dict[str, Any]) -> bool:
        left_company = self._company_key(left)
        right_company = self._company_key(right)
        if not left_company or left_company != right_company:
            return False
        left_title = str(left.get("normalized_title") or "")
        right_title = str(right.get("normalized_title") or "")
        if not left_title or left_title != right_title:
            return False
        left_city = str(left.get("normalized_city") or left.get("city") or "")
        right_city = str(right.get("normalized_city") or right.get("city") or "")
        return bool(left_city and left_city == right_city)

    def _company_key(self, record: dict[str, Any]) -> str:
        return str(
            record.get("company_group")
            or record.get("normalized_company_name")
            or record.get("company_name")
            or ""
        )

    def _is_domain_only(self, value: str) -> bool:
        return bool(value and "/" not in value and "?" not in value)

    def _looks_like_job_detail_url(self, normalized_url: str) -> bool:
        if self.extract_job_id(normalized_url):
            return True
        parsed = urlsplit(f"https://{normalized_url}")
        path = parsed.path.lower()
        if any(keyword in path for keyword in ("/search", "/list", "/jobs?", "/recruitment")):
            return False
        return any(keyword in path for keyword in ("job", "position", "post", "detail"))

    def _normalize_source_path(self, host: str, path: str) -> str:
        if host == "github.com":
            parts = path.strip("/").split("/")
            if len(parts) >= 2:
                parts[0] = parts[0].lower()
                parts[1] = re.sub(r"\.git$", "", parts[1], flags=re.I).lower()
                return "/" + "/".join(parts)
        return path

    def _ratio(self, left: str, right: str) -> float:
        if not left or not right:
            return 0
        return SequenceMatcher(None, left, right).ratio()
