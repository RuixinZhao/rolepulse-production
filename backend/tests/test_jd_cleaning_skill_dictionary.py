from app.services.data_governance.data_cleaning.processor import JdCleaningProcessor


def _processor() -> JdCleaningProcessor:
    return JdCleaningProcessor(lambda _: "doc_test", lambda: "2026-08-26T00:00:00Z")


def test_extract_skills_covers_design_and_web_tools() -> None:
    skills = _processor().extract_skills(
        "精通 Photoshop、CorelDRAW、Dreamweaver，熟悉 HTML/CSS 与 Figma，能够完成原型设计。"
    )

    assert {"Photoshop", "CorelDRAW", "Dreamweaver", "HTML", "CSS", "Figma", "Prototyping"} <= set(skills)


def test_extract_skills_uses_boundaries_for_short_latin_aliases() -> None:
    skills = _processor().extract_skills("负责 product digital growth 和 program design")

    assert "Premiere Pro" not in skills
    assert "Git" not in skills
    assert "Go" not in skills


def test_extract_skills_covers_engineering_and_gis_tools() -> None:
    skills = _processor().extract_skills(
        "熟练使用 AutoCAD、SolidWorks、CATIA、Pro/E、UG NX，并能使用 ArcGIS 和 MapGIS。"
    )

    assert {
        "AutoCAD",
        "SolidWorks",
        "CATIA",
        "Pro/ENGINEER",
        "Siemens NX",
        "ArcGIS",
        "MapGIS",
    } <= set(skills)
