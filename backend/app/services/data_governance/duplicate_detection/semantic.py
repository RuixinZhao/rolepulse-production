import re
from difflib import SequenceMatcher
from typing import Any


class SemanticSimilarityScorer:
    """第二层近重复检测：轻量语义近似、段落顺序和模板签名。"""

    def prepare_record(self, record: dict[str, Any]) -> None:
        text = str(record.get("normalized_text") or record.get("raw_text") or "")
        responsibilities = " ".join(record.get("responsibilities") or [])
        requirements = " ".join(record.get("requirements") or [])
        record["sentence_tokens"] = self._tokens(text)
        record["responsibility_tokens"] = self._tokens(responsibilities or text)
        record["requirement_tokens"] = self._tokens(requirements or text)
        record["paragraph_signature"] = self.paragraph_signature(record)
        record["template_signature"] = self.template_signature(record)

    def sentence_similarity(self, left: dict[str, Any], right: dict[str, Any]) -> float:
        left_tokens = set(left.get("sentence_tokens") or [])
        right_tokens = set(right.get("sentence_tokens") or [])
        return self._jaccard(left_tokens, right_tokens)

    def module_similarity(
        self, left: dict[str, Any], right: dict[str, Any], module: str
    ) -> float:
        left_tokens = set(left.get(f"{module}_tokens") or [])
        right_tokens = set(right.get(f"{module}_tokens") or [])
        return self._jaccard(left_tokens, right_tokens)

    def paragraph_order_similarity(self, left: dict[str, Any], right: dict[str, Any]) -> float:
        left_signature = left.get("paragraph_signature") or []
        right_signature = right.get("paragraph_signature") or []
        if not left_signature or not right_signature:
            return 0
        return SequenceMatcher(None, left_signature, right_signature).ratio()

    def paragraph_reordered(self, left: dict[str, Any], right: dict[str, Any]) -> bool:
        left_signature = left.get("paragraph_signature") or []
        right_signature = right.get("paragraph_signature") or []
        if len(left_signature) < 3 or len(right_signature) < 3:
            return False
        if set(left_signature) != set(right_signature):
            return False
        return left_signature != right_signature

    def same_template_signature(self, left: dict[str, Any], right: dict[str, Any]) -> bool:
        left_signature = str(left.get("template_signature") or "")
        right_signature = str(right.get("template_signature") or "")
        return bool(left_signature and left_signature == right_signature)

    def paragraph_signature(self, record: dict[str, Any]) -> list[str]:
        paragraphs = []
        for value in (record.get("responsibilities") or []) + (record.get("requirements") or []):
            normalized = self._compact(str(value))
            if normalized:
                paragraphs.append(normalized[:32])
        if paragraphs:
            return paragraphs[:12]
        text = str(record.get("normalized_text") or "")
        return [self._compact(part)[:32] for part in re.split(r"[。.!?；;\n]+", text) if part.strip()][:12]

    def template_signature(self, record: dict[str, Any]) -> str:
        template_score = float(record.get("template_score") or 0)
        if template_score < 0.6:
            return ""
        title = str(record.get("normalized_title") or "")
        skill_key = ",".join(sorted(record.get("skills") or [])[:6])
        paragraph_count = len(record.get("paragraph_signature") or [])
        return f"{title}|{skill_key}|p{paragraph_count}"

    def _tokens(self, text: str) -> list[str]:
        text = str(text or "").lower()
        tokens: list[str] = []
        for part in re.findall(r"[a-z0-9+#.]+|[\u4e00-\u9fa5]+", text):
            if re.fullmatch(r"[\u4e00-\u9fa5]+", part):
                if len(part) <= 2:
                    tokens.append(part)
                else:
                    tokens.extend(part[index : index + 2] for index in range(len(part) - 1))
            else:
                tokens.append(part)
        return tokens

    def _compact(self, text: str) -> str:
        return re.sub(r"\s+", "", str(text or "").lower())

    def _jaccard(self, left: set[str], right: set[str]) -> float:
        if not left or not right:
            return 0
        return len(left & right) / len(left | right)
