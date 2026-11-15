"""Readable labels for radar candidates. Catalog identity uses the governed title."""

import re
from collections.abc import Iterable

# Only separate complete trailing qualifiers. Punctuation inside the role stays intact.
_QUALIFIER = r"(?:（[^（）()【】\[\]]+）|\([^（）()【】\[\]]+\)|【[^（）()【】\[\]]+】|\[[^（）()【】\[\]]+\])"
_SUFFIX = re.compile(
    rf"(?P<qualifiers>(?:\s*(?:[-–—]\s*)?{_QUALIFIER})+)"
    r"(?:\s*[-–—]\s*(?P<context>[^（）()【】\[\]]+))?$"
)
_CHINESE_ROLE = re.compile(r"(工程师|开发者|设计师|科学家|经理|总监|分析师|研究员|顾问|专家|助理|实习生)$")


def readable_title(name: str, originals: Iterable[str]) -> tuple[str, list[str]]:
    """Recover spaces only where an actual source title contains the governed name."""
    readable = name.strip()
    compact = "".join(readable.split())
    if not compact:
        return readable, []
    for original in originals:
        chars = [(i, ch) for i, ch in enumerate(original) if not ch.isspace()]
        start = "".join(ch for _, ch in chars).find(compact)
        if start >= 0:
            end = start + len(compact) - 1
            readable = " ".join(original[chars[start][0]:chars[end][0] + 1].split())
            break

    match = _SUFFIX.search(readable)
    if not match or not (base := readable[:match.start()].strip()):
        return readable, []
    # Unbalanced or nested punctuation can carry meaning. Preserve the full label.
    if any(ch in base for ch in "()（）【】[]"):
        return readable, []
    tags = [m.group()[1:-1].strip() for m in re.finditer(_QUALIFIER, match["qualifiers"])]
    if match["context"]:
        tags.append(match["context"].strip())
    if base.isascii() and _CHINESE_ROLE.search(tags[0]):
        base, tags[0] = tags[0], base
    return base, list(dict.fromkeys(tag for tag in tags if tag and tag != base))
