import pytest

from app.services.emerging_role_radar.display_title import readable_title


@pytest.mark.parametrize(("key", "source", "expected"), [
    ("数据分析/数据科学家（AB实验）-【数据平台】", "", ("数据分析/数据科学家", ["AB实验", "数据平台"])),
    ("AI应用开发工程师（Java开发）", "AI应用开发工程师（Java开发）(A213122)", ("AI应用开发工程师", ["Java开发"])),
    ("AIScriptEditor&Screenwriter", "AI Script Editor & Screenwriter – AI Creator Platform",
     ("AI Script Editor & Screenwriter", [])),
    ("AIMaster（AI美术设计师）", "AI Master（AI美术设计师）", ("AI美术设计师", ["AI Master"])),
    ("AI数据运营专家（视觉生成）-AI数据与安全", "", ("AI数据运营专家", ["视觉生成", "AI数据与安全"])),
    ("C++/C#工程师", "", ("C++/C#工程师", [])),
    ("工程师（开发", "", ("工程师（开发", [])),
])
def test_readable_title(key, source, expected):
    assert readable_title(key, [source]) == expected
