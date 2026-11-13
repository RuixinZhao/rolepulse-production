import re
from dataclasses import dataclass


COMPANY_ALIASES: dict[str, str] = {
    "阿里巴巴": "阿里巴巴集团",
    "阿里": "阿里巴巴集团",
    "淘宝": "阿里巴巴集团",
    "天猫": "阿里巴巴集团",
    "腾讯": "腾讯",
    "腾讯科技": "腾讯",
    "字节": "字节跳动",
    "字节跳动": "字节跳动",
    "抖音": "字节跳动",
    "百度": "百度",
    "华为": "华为",
    "美团": "美团",
    "京东": "京东",
}

COMPANY_SUFFIXES = (
    "股份有限公司",
    "有限责任公司",
    "有限公司",
    "集团股份",
    "集团",
    "科技",
    "信息技术",
    "网络技术",
)


@dataclass(frozen=True)
class CompanyNormalization:
    normalized_name: str
    company_group: str
    method: str
    confidence: float


class CompanyNormalizer:
    """企业名称标准化：别名库优先，后缀清理兜底。"""

    def normalize(self, company_name: str) -> CompanyNormalization:
        value = self._clean(company_name)
        if not value:
            return CompanyNormalization("", "", "empty", 0)

        for alias, canonical in COMPANY_ALIASES.items():
            if alias in value:
                return CompanyNormalization(canonical, canonical, "alias_rule", 0.9)

        simplified = self._strip_suffix(value)
        if simplified and simplified != value:
            return CompanyNormalization(simplified, simplified, "suffix_rule", 0.65)

        return CompanyNormalization(value, value, "raw_cleaned", 0.5)

    def _clean(self, value: str) -> str:
        value = str(value or "").strip()
        value = re.sub(r"[（(].*?[）)]", "", value)
        value = re.sub(r"\s+", "", value)
        value = re.sub(r"[|｜,，;；]", "", value)
        return value

    def _strip_suffix(self, value: str) -> str:
        for suffix in COMPANY_SUFFIXES:
            if value.endswith(suffix) and len(value) > len(suffix) + 1:
                return value[: -len(suffix)]
        return value
