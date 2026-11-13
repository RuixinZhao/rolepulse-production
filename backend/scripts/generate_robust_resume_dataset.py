"""Generate a compact robustness set that stresses extraction discipline.

This set intentionally contains only perturbations that punish over-extraction,
hallucination and section leakage:

* distractor sections with date-like lines (校园经历/开源经历)
* a self-evaluation paragraph that mentions skills outside the skill section
* missing phone numbers (the gold still expects one, so guessing is penalised)
* one extra clean project (longer context, no ambiguity)

It does NOT contain heading aliases, undated projects or prose-only skills.
Those favour semantic LLM extraction and are deliberately excluded, so treat
this set as a robustness/anti-distractor test, not a neutral benchmark.

Output: ``resume_extraction_accuracy/robust/{resumes,gold.csv,manifest.csv}``
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import generate_diverse_resume_dataset as base
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "resume_extraction_accuracy" / "robust"
RESUMES = OUTPUT / "resumes"
GOLD = OUTPUT / "gold.csv"
MANIFEST = OUTPUT / "manifest.csv"
COUNT = 40

DISTRACTOR_SCHOOL = (
    ("section", "校园经历"),
    ("body", "2022.03 - 2022.09　校园技术社团　技术负责人"),
    ("bullet", "组织每月技术分享并维护社团仓库，累计 200+ 次提交。"),
)
SELF_EVALUATION = (
    ("section", "自我评价"),
    ("body", "熟悉 Python、Java、Git、Docker 等工具，具备较强的工程实践能力与团队协作意识。"),
)
EXTRA_PROJECT = ("校园招聘数据平台", "独立开发", ("Python", "SQL", "Git"))


def install_noise() -> None:
    original = base.resume_text

    def noisy(model: dict[str, object]) -> list[tuple[str, str]]:
        lines = original(model)
        index = int(str(model["resume_id"])[-3:])
        profile = index % 4
        if profile == 1:
            lines.extend(DISTRACTOR_SCHOOL)
        elif profile == 2:
            lines.extend(SELF_EVALUATION)
        return lines

    base.resume_text = noisy  # type: ignore[assignment]


def main() -> None:
    pdfmetrics.registerFont(TTFont(base.FONT_NAME, str(base.FONT_PATH), subfontIndex=0))
    install_noise()
    if RESUMES.exists():
        for old in RESUMES.glob("*.pdf"):
            old.unlink()
    RESUMES.mkdir(parents=True, exist_ok=True)
    rows: list[list[str]] = []
    manifest: list[dict[str, object]] = []

    for index in range(1, COUNT + 1):
        model = base.resume_model(index)
        resume_id = str(model["resume_id"])
        profile = index % 4
        tags: list[str] = []
        if profile == 1:
            tags.append("distractor_section")
        elif profile == 2:
            tags.append("self_evaluation_skills")
        elif profile == 3:
            projects = list(model["projects"])  # type: ignore[arg-type]
            projects.append(
                base.project_details(EXTRA_PROJECT, index, str(model["title"]), 1)
            )
            model["projects"] = projects
            tags.append("extra_project")
        else:
            model["phone"] = ""
            tags.append("missing_phone")

        target = RESUMES / f"{resume_id}.pdf"
        base.draw_pdf(target, model)
        base.add_gold_rows(rows, model)
        manifest.append({
            "resume_id": resume_id,
            "layout": model["layout"],
            "difficulty": model["difficulty"],
            "noise": "|".join(tags) or "none",
        })

    with GOLD.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["简历编号", "模块", "记录编号", "字段", "人工标准答案", "标注说明"])
        writer.writerows(rows)
    with MANIFEST.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["resume_id", "layout", "difficulty", "noise"])
        writer.writeheader()
        writer.writerows(manifest)

    print(f"generated {COUNT} resumes, {len(rows)} gold facts -> {OUTPUT}")


if __name__ == "__main__":
    main()
