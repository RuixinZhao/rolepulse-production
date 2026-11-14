"""Read-time skill mentions for quarterly JD analysis, anchored to governed fields."""
from __future__ import annotations

import re
import unicodedata
from typing import Any, Iterable

from app.services.data_governance.data_cleaning.processor import SKILL_ALIASES


# Preserve technical punctuation, including when distinct languages appear in one JD.
_ALIASES = {**SKILL_ALIASES, "c语言": "C", "c language": "C", "objective-c++": "Objective-C++",
            "objective c": "Objective-C", "objective c++": "Objective-C++", "objc": "Objective-C",
            "obj-c": "Objective-C", "c programming": "C",
            "uikit": "UIKit", "swiftui": "SwiftUI", "xcode": "Xcode"}

# Structured skills have already been classified. In prose, several accepted
# ingestion abbreviations/terms also have unrelated everyday meanings.
_AMBIGUOUS_PROSE = {
    "go", "pr", "cv", "ps", "ai", "ug", "bi", "2d", "3d", "4d",
    "memory", "agent", "spring", "react", "arm", "excel", "unity",
}
_PROSE_ALIASES = {key: name for key, name in _ALIASES.items() if key not in _AMBIGUOUS_PROSE}
# Capitalization is meaningful for common English words in prose, e.g. React.
_CASE_SENSITIVE = {"React": "React", "ARM": "ARM", "Excel": "Excel", "Unity": "Unity"}


def _pattern(aliases: Iterable[str]) -> str:
    # Match longer phrases first, so "Spring Boot" / "SQL Server" contribute
    # exactly their own skill. ASCII boundaries still allow adjacent Chinese.
    choices = []
    for alias in sorted(aliases, key=lambda name: (-len(name), name)):
        start = r"(?<![a-zA-Z0-9_])" if alias[0].isascii() else ""
        end = r"(?![a-zA-Z0-9_+#])" if alias[-1].isascii() else ""
        choices.append(start + re.escape(alias) + end)
    return "|".join(choices)


# Compile the dictionary once, independent of the number of JDs being compared.
_MENTIONS = re.compile(
    "(?P<literal>" + _pattern(_CASE_SENSITIVE) + ")|(?ai:" + _pattern(_PROSE_ALIASES) + ")"
)
_NEGATED = re.compile(r"(?:无需|不需要|不要求|无须)(?:掌握|熟悉|具备|了解|使用)?\s*$|(?:no need (?:for|to know)|not required to know)\s*$", re.I)


def _items(value: Any) -> list[str]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return []
    result = []
    for item in value:
        if isinstance(item, dict):
            item = item.get("name") or item.get("text") or item.get("title") or item.get("value")
        result.append(item.strip() if isinstance(item, str) else "")
    return result


def enrich_quarter_skills(records: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Copy each JD, adding explicit term matches from requirements to its skills.

    Each unique skill keeps a location in the originating JD. Original record
    contents are never edited. Titles, company introductions and raw full text
    do not establish a requirement.
    """
    enriched = []
    for record in records:
        mentions: dict[str, dict[str, Any]] = {}
        for index, original in enumerate(_items(record.get("skills"))):
            if not original:
                continue
            name = unicodedata.normalize("NFKC", original).strip()
            canonical = _ALIASES.get(name.casefold(), name)
            mentions.setdefault(canonical.casefold(), {
                "skill": canonical, "field": "skills", "index": index, "quote": original,
            })
        for index, requirement in enumerate(_items(record.get("requirements"))):
            for match in _MENTIONS.finditer(requirement):
                term = match.group()
                if _NEGATED.search(requirement[:match.start()]):
                    continue
                canonical = _CASE_SENSITIVE[term] if match.lastgroup else _PROSE_ALIASES[term.lower()]
                key = canonical.casefold()
                if key not in mentions or mentions[key]["field"] == "skills":
                    mentions[key] = {
                        "skill": canonical, "field": "requirements", "index": index,
                        "quote": requirement[max(0, match.start() - 90):match.end() + 90],
                    }
        enriched.append({
            **record,
            "skills": [item["skill"] for item in mentions.values()],
            "quarter_skill_mentions": list(mentions.values()),
        })
    return enriched
