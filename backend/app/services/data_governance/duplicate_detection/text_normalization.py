import hashlib
import html
import re
import unicodedata


TAG_RE = re.compile(r"<[^>]+>")
TRACKING_URL_PARAM_RE = re.compile(
    r"([?&])(?:utm_[^=&\s]+|spm|from|source|channel|campaign|ref|refer)=[^&\s]+",
    flags=re.I,
)


def normalize_text(text: str, *, mode: str = "general") -> str:
    value = html.unescape(str(text or ""))
    value = unicodedata.normalize("NFKC", value)
    value = TAG_RE.sub(" ", value)
    value = TRACKING_URL_PARAM_RE.sub(r"\1", value)
    value = value.lower()
    value = re.sub(r"[•●▪■◆◇·]+", " ", value)
    value = re.sub(r"([,，。.!！?？;；:：])\1+", r"\1", value)
    value = re.sub(r"\s+", " ", value).strip()
    if mode == "hash":
        value = re.sub(r"\s+", "", value)
    return value


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
