"""Generate 100 realistic-looking, privacy-safe resumes and gold facts."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from textwrap import wrap

from docx import Document
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas


ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "resume_extraction_accuracy"
RESUMES = OUTPUT / "resumes"
GOLD_CSV = OUTPUT / "gold" / "synthetic_gold.csv"
FONT_NAME = "MicrosoftYaHei"
FONT_PATH = "C:/Windows/Fonts/msyh.ttc"
SURNAMES = "赵钱孙李周吴郑王冯陈褚卫蒋沈韩杨朱秦许何吕施张孔曹严华金魏陶姜"
GIVEN = "子涵宇轩浩然雨桐思远嘉宁俊杰雅琪泽宇欣怡博文晨曦瑞雪明哲文昊"
SCHOOLS = [
    ("华东信息工程大学", "计算机科学与技术", "本科"),
    ("江城理工大学", "软件工程", "本科"),
    ("滨海科技大学", "网络工程", "本科"),
    ("西岭工业大学", "计算机技术", "硕士"),
    ("南方数字工程学院", "数据科学与大数据技术", "本科"),
]
PROFILES = [
    ("C++后端开发工程师", ["C++", "数据结构与算法", "并发编程", "网络编程", "性能优化", "Git", "SQL", "Linux Shell"], [
        ("高并发HTTP服务平台", "后端开发", ["C++", "并发编程", "网络编程"]),
        ("智能仓储管理系统", "项目负责人", ["C++", "SQL", "Git"]),
        ("日志采集与检索工具", "开发者", ["C++", "Linux Shell", "Git"]),
    ]),
    ("Java后端开发工程师", ["Java", "SQL", "Git", "数据结构与算法", "并发编程", "网络编程", "软件测试"], [
        ("订单履约服务系统", "后端开发", ["Java", "SQL", "Git"]),
        ("校园预约管理平台", "项目负责人", ["Java", "SQL", "软件测试"]),
        ("消息推送服务", "开发者", ["Java", "并发编程", "网络编程"]),
    ]),
    ("机器学习算法工程师", ["Python", "PyTorch", "深度学习", "特征工程", "模型部署", "Git", "SQL"], [
        ("工业缺陷识别平台", "算法工程师", ["Python", "PyTorch", "深度学习"]),
        ("用户流失预测系统", "项目负责人", ["Python", "特征工程", "SQL"]),
        ("模型推理部署工具", "开发者", ["Python", "模型部署", "Git"]),
    ]),
    ("数据开发工程师", ["Python", "SQL", "Git", "数据结构与算法", "软件测试", "Linux Shell"], [
        ("经营数据分析平台", "数据开发", ["Python", "SQL", "Git"]),
        ("数据质量监控系统", "项目负责人", ["Python", "SQL", "软件测试"]),
        ("离线任务调度工具", "开发者", ["Python", "Linux Shell", "Git"]),
    ]),
    ("前端开发工程师", ["TypeScript", "Git", "数据结构与算法", "软件测试", "Python"], [
        ("运营数据可视化平台", "前端开发", ["TypeScript", "Git"]),
        ("知识图谱交互系统", "项目负责人", ["TypeScript", "数据结构与算法", "Git"]),
        ("组件自动化测试工具", "开发者", ["TypeScript", "软件测试", "Python"]),
    ]),
]
PROJECT_DATES = (("2023.09", "2024.05"), ("2023.03", "2023.08"), ("2022.07", "2022.12"))


def candidate_name(index: int) -> str:
    return SURNAMES[index % len(SURNAMES)] + GIVEN[(index * 3) % len(GIVEN)] + GIVEN[(index * 7 + 2) % len(GIVEN)][0]


def resume_lines(name: str, title: str, phone: str, email: str, gender: str,
                 school: str, major: str, degree: str, skills: list[str], projects: list[tuple]) -> list[tuple[str, str]]:
    lines = [
        ("name", name), ("contact", f"应聘职位：{title}"),
        ("contact", f"性别：{gender}  电话：{phone}  邮箱：{email}"),
        ("section", "教育背景"),
        ("body", f"2020.09 - 2024.06 {school} {major} {degree}"),
        ("body", "主修课程：数据结构、操作系统、计算机网络、数据库原理、软件工程"),
        ("section", "专业技能"),
        ("bullet", f"熟悉{'、'.join(skills[:3])}，能够完成岗位相关的编码、调试与问题定位；"),
        ("bullet", f"掌握{'、'.join(skills[3:6])}，具备完整项目实践和版本协作经验；"),
    ]
    if skills[6:]:
        lines.append(("bullet", f"了解{'、'.join(skills[6:])}，能够阅读技术文档并独立完成常规任务。"))
    lines.append(("section", "项目经历"))
    for idx, ((project_name, role, technologies), (start, end)) in enumerate(zip(projects, PROJECT_DATES), 1):
        lines.extend([
            ("project", f"({idx}) {start}-{end} {project_name} {role}"),
            ("body", f"应用技术：{'、'.join(technologies)}"),
            ("body", f"项目描述：面向真实业务流程构建{project_name}，覆盖需求分析、模块设计、功能实现和测试交付。"),
            ("body", f"主要工作：1、使用{technologies[0]}完成核心模块开发；2、结合{technologies[-1]}优化工程流程；3、编写测试并完成项目文档。"),
        ])
    lines.extend([("section", "校园实践与荣誉"), ("bullet", "参与学院技术社团项目评审和代码检查。"), ("bullet", "获校级程序设计竞赛二等奖，通过大学英语六级。")])
    return lines


def draw_pdf(path: Path, lines: list[tuple[str, str]]) -> None:
    canvas = Canvas(str(path), pagesize=A4)
    width, height = A4
    blue, ink, muted = HexColor("#185ABD"), HexColor("#172B4D"), HexColor("#667085")
    y = height - 43
    for kind, text in lines:
        if kind == "name":
            canvas.setFillColor(blue); canvas.rect(0, height - 108, width, 108, fill=1, stroke=0)
            canvas.setFillColor(HexColor("#FFFFFF")); canvas.setFont(FONT_NAME, 21); canvas.drawString(42, height - 52, text); y = height - 77
        elif kind == "contact":
            canvas.setFillColor(HexColor("#FFFFFF")); canvas.setFont(FONT_NAME, 9); canvas.drawString(42, y, text); y -= 17
        elif kind == "section":
            y -= 5; canvas.setFillColor(blue); canvas.rect(42, y - 2, 4, 13, fill=1, stroke=0)
            canvas.setFont(FONT_NAME, 10.2); canvas.drawString(52, y, text); canvas.line(124, y + 2, width - 42, y + 2); y -= 16
        else:
            size = 8 if kind == "project" else 7.4
            color = blue if kind == "project" else ink
            prefix = "• " if kind == "bullet" else ""
            for part_index, part in enumerate(wrap(text, width=67, break_long_words=False) or [""]):
                canvas.setFillColor(color); canvas.setFont(FONT_NAME, size)
                canvas.drawString(46, y, (prefix if part_index == 0 else "  ") + part); y -= 9.5
            if kind == "project": y -= 1
    canvas.save()


def draw_docx(path: Path, lines: list[tuple[str, str]]) -> None:
    document = Document()
    section = document.sections[0]
    section.top_margin = section.bottom_margin = Inches(0.65)
    section.left_margin = section.right_margin = Inches(0.75)
    normal = document.styles["Normal"]
    normal.font.name = "Microsoft YaHei"; normal._element.rPr.rFonts.set(qn("w:eastAsia"), "微软雅黑"); normal.font.size = Pt(9)
    normal.paragraph_format.space_after = Pt(3)
    for kind, text in lines:
        paragraph = document.add_paragraph()
        run = paragraph.add_run(("• " if kind == "bullet" else "") + text)
        run.font.name = "Microsoft YaHei"; run._element.rPr.rFonts.set(qn("w:eastAsia"), "微软雅黑")
        if kind == "name": run.font.size = Pt(22); run.font.bold = True; run.font.color.rgb = RGBColor(24, 90, 189)
        elif kind == "section": run.font.size = Pt(12); run.font.bold = True; run.font.color.rgb = RGBColor(24, 90, 189); paragraph.paragraph_format.space_before = Pt(6)
        elif kind == "project": run.font.bold = True; run.font.color.rgb = RGBColor(24, 90, 189)
    document.core_properties.author = ""
    document.save(path)


def add_fact(rows: list[list[str]], resume_id: str, module: str, record: str, field: str, value: str) -> None:
    rows.append([resume_id, module, record, field, value, "完全合成的评测标准答案"])


def main() -> None:
    pdfmetrics.registerFont(TTFont(FONT_NAME, FONT_PATH, subfontIndex=0))
    RESUMES.mkdir(parents=True, exist_ok=True); GOLD_CSV.parent.mkdir(parents=True, exist_ok=True)
    rows: list[list[str]] = []
    for index in range(1, 101):
        resume_id = f"resume_{index:03d}"; title, skills, projects = PROFILES[(index - 1) % len(PROFILES)]
        name = candidate_name(index - 1); gender = "男" if index % 3 else "女"
        phone = f"138{index:08d}"; email = f"candidate{index:03d}@example.test"
        school, major, degree = SCHOOLS[(index - 1) % len(SCHOOLS)]
        lines = resume_lines(name, title, phone, email, gender, school, major, degree, skills, projects)
        output_path = RESUMES / f"{resume_id}.{'pdf' if index <= 70 else 'docx'}"
        (draw_pdf if index <= 70 else draw_docx)(output_path, lines)
        for field, value in (("姓名", name), ("应聘岗位", title), ("手机号", phone), ("邮箱", email), ("性别", gender)):
            add_fact(rows, resume_id, "基本信息", "基本信息", field, value)
        for field, value in (("学校", school), ("专业", major), ("学历", degree), ("开始时间", "2020-09"), ("结束时间", "2024-06")):
            add_fact(rows, resume_id, "教育经历", "教育1", field, value)
        for project_index, ((project_name, role, technologies), (start, end)) in enumerate(zip(projects, PROJECT_DATES), 1):
            for field, value in (("项目名称", project_name), ("项目角色", role), ("开始时间", start.replace(".", "-")), ("结束时间", end.replace(".", "-"))):
                add_fact(rows, resume_id, "项目经历", f"项目{project_index}", field, value)
            for technology in technologies: add_fact(rows, resume_id, "项目经历", f"项目{project_index}", "技术栈", technology)
        for skill in skills: add_fact(rows, resume_id, "专业技能", "技能", "技能名称", skill)
    with GOLD_CSV.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle); writer.writerow(["简历编号", "模块", "记录编号", "字段", "人工标准答案", "标注说明"]); writer.writerows(rows)
    manifest = {
        "template": "C++后端工程师.pdf",
        "count": 100,
        "formats": {"pdf": 70, "docx": 30},
        "provenance": "内部评测元数据；不写入简历正文",
        "generator": "generate_resume_evaluation_dataset.py",
    }
    (OUTPUT / "generation_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Generated 70 PDF + 30 DOCX resumes and {len(rows)} gold facts.")


if __name__ == "__main__": main()
