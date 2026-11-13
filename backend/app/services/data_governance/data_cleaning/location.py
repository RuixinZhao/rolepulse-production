import re
from dataclasses import dataclass


CITY_RULES: dict[str, tuple[str, str]] = {
    "北京": ("北京市", "北京市"),
    "北京市": ("北京市", "北京市"),
    "上海": ("上海市", "上海市"),
    "上海市": ("上海市", "上海市"),
    "深圳": ("广东省", "深圳市"),
    "深圳市": ("广东省", "深圳市"),
    "广州": ("广东省", "广州市"),
    "广州市": ("广东省", "广州市"),
    "杭州": ("浙江省", "杭州市"),
    "杭州市": ("浙江省", "杭州市"),
    "成都": ("四川省", "成都市"),
    "成都市": ("四川省", "成都市"),
    "南京": ("江苏省", "南京市"),
    "南京市": ("江苏省", "南京市"),
    "武汉": ("湖北省", "武汉市"),
    "武汉市": ("湖北省", "武汉市"),
    "苏州": ("江苏省", "苏州市"),
    "苏州市": ("江苏省", "苏州市"),
    "西安": ("陕西省", "西安市"),
    "西安市": ("陕西省", "西安市"),
    "天津": ("天津市", "天津市"),
    "天津市": ("天津市", "天津市"),
    "重庆": ("重庆市", "重庆市"),
    "重庆市": ("重庆市", "重庆市"),
}

REMOTE_KEYWORDS = {"远程", "居家", "remote", "线上"}
NATIONWIDE_KEYWORDS = {"全国", "不限城市", "全国可投"}


@dataclass(frozen=True)
class LocationItem:
    raw: str
    province: str
    city: str
    district: str
    location_type: str
    confidence: float


class LocationNormalizer:
    """地点标准化：拆分多地、识别远程/全国、映射常见城市。"""

    def normalize(self, location: str) -> dict[str, object]:
        values = self._split(location)
        if not values:
            return {
                "normalized_location": "",
                "province": "",
                "normalized_city": "",
                "district": "",
                "location_type": "unknown",
                "location_confidence": 0,
                "locations": [],
            }

        items = [self._normalize_one(value) for value in values]
        primary = items[0]
        return {
            "normalized_location": self._format(primary),
            "province": primary.province,
            "normalized_city": primary.city,
            "district": primary.district,
            "location_type": primary.location_type,
            "location_confidence": primary.confidence,
            "locations": [item.__dict__ for item in items],
        }

    def _split(self, value: str) -> list[str]:
        value = str(value or "").strip()
        if not value:
            return []
        return [
            part.strip()
            for part in re.split(r"[、,，/|；;]+", value)
            if part.strip()
        ]

    def _normalize_one(self, value: str) -> LocationItem:
        lowered = value.lower()
        if any(keyword in lowered for keyword in REMOTE_KEYWORDS):
            return LocationItem(value, "", "", "", "remote", 0.85)
        if any(keyword in value for keyword in NATIONWIDE_KEYWORDS):
            return LocationItem(value, "", "全国", "", "nationwide", 0.85)

        district = self._extract_district(value)
        for alias, (province, city) in CITY_RULES.items():
            if alias in value:
                return LocationItem(value, province, city, district, "onsite", 0.8)

        return LocationItem(value, "", value, district, "onsite", 0.45)

    def _extract_district(self, value: str) -> str:
        match = re.search(r"([\u4e00-\u9fa5]{2,8}(?:区|县|镇|开发区|新区))", value)
        return match.group(1) if match else ""

    def _format(self, item: LocationItem) -> str:
        if item.location_type == "remote":
            return "远程"
        if item.location_type == "nationwide":
            return "全国"
        return " ".join(part for part in (item.province, item.city, item.district) if part)
