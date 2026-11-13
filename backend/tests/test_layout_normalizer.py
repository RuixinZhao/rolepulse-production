from __future__ import annotations

from app.services.talent_profile.document_parser import ExtractedDocument, SourceLine
from app.services.talent_profile.layout_normalizer import (
    apply_layout_normalization,
    build_prompt,
    guard_sections,
    mask_sensitive_lines,
    normalize_layout,
    should_normalize,
    SECTION_HEADINGS,
)
from app.services.talent_profile.resume_blocks import build_blocks


LINES = (
    "张伟",
    "求职意向：AI 应用开发工程师",
    "2021.09 - 2025.06  西安电子科技大学  计算机科学与技术  工学学士",
    "编程语言：Python、C++、Java",
    "2024.03 - 2024.09  企业知识库问答系统",
    "1. 设计文档解析与分块管线。",
    "2. 实现混合检索与重排序，Top-5 命中率提升 18%。",
)


def _document(method: str = "docx-python-docx") -> ExtractedDocument:
    return ExtractedDocument(
        "\n".join(LINES),
        method,
        tuple(SourceLine(line) for line in LINES),
    )


def test_should_normalize_flags_ocr_and_missing_headings() -> None:
    document = _document("pdf-rapidocr")
    assert should_normalize(document, build_blocks(document)) is True

    plain = _document("docx-python-docx")
    assert should_normalize(plain, build_blocks(plain)) is True  # fewer than two headings


def test_mask_replaces_contact_details_and_first_line_name() -> None:
    masked = mask_sensitive_lines(
        ["张伟", "电话：13800138000 邮箱：zhangwei@example.com", "证件号 110101199001011234"]
    )
    assert masked[0] == "[姓名]"
    assert "13800138000" not in masked[1]
    assert "zhangwei@example.com" not in masked[1]
    assert "110101199001011234" not in masked[2]


def test_guard_requires_a_full_permutation() -> None:
    assert guard_sections(3, [{"heading": "教育经历", "lines": [0, 1, 2]}]) is True
    assert guard_sections(3, [{"heading": "教育经历", "lines": [0, 1]}]) is False
    assert guard_sections(3, [{"heading": "教育经历", "lines": [0, 1, 1]}]) is False
    assert guard_sections(3, [{"heading": "未知章节", "lines": [0, 1, 2]}]) is False
    assert guard_sections(3, [{"heading": "教育经历", "lines": [0, 1, 99]}]) is False


def test_normalize_reorders_and_inserts_only_whitelisted_headings() -> None:
    document = _document()

    def complete(_: str) -> dict:
        return {
            "sections": [
                {"heading": "教育经历", "lines": [2]},
                {"heading": "专业技能", "lines": [3]},
                {"heading": "项目经历", "lines": [4, 5, 6]},
                {"heading": "求职意向", "lines": [0, 1]},
            ]
        }

    normalization = normalize_layout(document, complete=complete)

    assert normalization is not None
    assert "教育经历" in normalization.inserted_headings
    assert len(normalization.lines) == len(LINES) + len(normalization.inserted_headings)
    assert set(normalization.lines) - set(normalization.inserted_headings) == set(LINES)


def test_invalid_model_output_falls_back_to_the_original_document() -> None:
    document = _document()

    assert normalize_layout(document, complete=lambda _: {"sections": []}) is None
    assert normalize_layout(document, complete=lambda _: None) is None
    assert normalize_layout(
        document,
        complete=lambda _: {"sections": [{"heading": "编造章节", "lines": list(range(len(LINES)))}]},
    ) is None


def test_apply_preserves_every_source_line() -> None:
    document = _document()

    def complete(_: str) -> dict:
        return {"sections": [{"heading": "其他", "lines": list(reversed(range(len(LINES))))}]}

    normalization = normalize_layout(document, complete=complete)
    assert normalization is not None
    normalized = apply_layout_normalization(document, normalization)

    body = [line for line in normalized.text.splitlines() if line != "其他"]
    assert sorted(body) == sorted(document.text.splitlines())


def test_prompt_lists_every_line_and_whitelist() -> None:
    prompt = build_prompt(["第一行", "第二行"])
    assert "0: 第一行" in prompt
    assert "1: 第二行" in prompt
    assert SECTION_HEADINGS[0] in prompt


def test_default_completer_uses_dedicated_resume_llm_config(monkeypatch) -> None:
    from types import SimpleNamespace

    import app.integrations.llm.openai_compatible as llm_module
    import app.services.talent_profile.layout_normalizer as normalizer_module

    calls = {}

    class StubEnricher:
        def __init__(self, base_url: str, api_key: str, model: str) -> None:
            calls["client"] = (base_url, api_key, model)
            self.enabled = True

        def request_json(self, prompt: str, *, timeout: float) -> dict:
            calls["request"] = (prompt, timeout)
            return {"sections": []}

    monkeypatch.setattr(
        normalizer_module,
        "settings",
        SimpleNamespace(
            resume_layout_normalize=True,
            resume_llm_base_url="https://api.deepseek.com/v1",
            resume_llm_api_key="test-key",
            resume_llm_model="deepseek-chat",
            resume_layout_normalize_timeout_seconds=30,
        ),
    )
    monkeypatch.setattr(llm_module, "OpenAICompatibleEnricher", StubEnricher)

    completer = normalizer_module.default_completer()

    assert completer is not None
    assert completer("test prompt") == {"sections": []}
    assert calls["client"] == (
        "https://api.deepseek.com/v1",
        "test-key",
        "deepseek-chat",
    )
    assert calls["request"] == ("test prompt", 30)


def test_dedicated_resume_model_does_not_use_spark_credentials(monkeypatch) -> None:
    from types import SimpleNamespace
    from app.services.talent_profile import layout_normalizer
    from app.integrations.llm.openai_compatible import OpenAICompatibleEnricher

    monkeypatch.setattr(layout_normalizer, "settings", SimpleNamespace(
        resume_layout_normalize=True,
        resume_llm_base_url="https://api.deepseek.com/v1",
        resume_llm_api_key="test-only-key",
        resume_llm_model="deepseek-chat",
        resume_layout_normalize_timeout_seconds=30,
    ))
    calls = []

    def request_json(self, prompt, *, timeout):
        calls.append((self._base_url, self._api_key, self._model, timeout))
        return {"ok": True}

    monkeypatch.setattr(OpenAICompatibleEnricher, "request_json", request_json)
    complete = layout_normalizer.default_completer()
    assert complete is not None
    assert complete("test") == {"ok": True}
    assert calls == [("https://api.deepseek.com/v1", "test-only-key", "deepseek-chat", 30)]
