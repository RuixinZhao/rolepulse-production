from __future__ import annotations

import re
from pathlib import Path
from uuid import uuid4

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import SessionLocal
from app.domain.career_path.models import PathPlan, PathSimulation
from app.domain.matching_diagnosis.models import MatchResult
from app.domain.talent_profile.profile import (
    ProfileRevision,
    ResumeParseTask,
    ResumeProfile,
    SkillCatalog,
)
from app.domain.talent_profile.resume import Resume
from app.services.talent_profile.document_parser import extract_document
from app.services.talent_profile.evidence_analyzer import attach_evidence_analyses
from app.services.talent_profile.layout_normalizer import (
    apply_layout_normalization,
    normalize_layout,
    should_normalize,
)
from app.services.talent_profile.resume_blocks import (
    annotate_payload,
    build_blocks,
    build_diagnostics,
    review_summary,
)
from app.services.talent_profile.resume_semantic_assistant import (
    SemanticAssistResult,
    assist_unclassified,
)


class ProfileServiceError(Exception):
    def __init__(self, message: str, code: int, http_status: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.http_status = http_status


def extract_resume_text(path: Path) -> str:
    return extract_document(path).text


def _delete_original_resume_file(stored_path: str) -> None:
    path = Path(stored_path)
    path.unlink(missing_ok=True)
    try:
        path.parent.rmdir()
    except OSError:
        pass


_EXPERT_PROFICIENCY = re.compile(
    r"主导|架构|优化|技术选型|制定规范|复杂问题|指导|"
    r"lead|architect|optimi[sz]e|technical\s+selection|mentor",
    re.I,
)

_NON_TECHNICAL_SKILL_TERMS = (
    "团队协作", "团队合作", "沟通能力", "项目管理", "任务协调", "领导力",
    "抗压", "责任心", "执行力", "学习能力", "自驱力", "时间管理",
)

_DIRECTORY_CATEGORY_BY_NAME = {
    "c++": "编程语言",
    "python": "编程语言",
    "数据结构": "计算机基础",
    "算法": "计算机基础",
    "操作系统": "计算机基础",
    "计算机网络": "计算机基础",
    "tcp/ip": "计算机基础",
    "socket": "后端开发",
    "socket编程": "后端开发",
    "http": "后端开发",
    "并发编程": "后端开发",
    "多线程": "后端开发",
    "线程池": "后端开发",
    "i/o多路复用": "后端开发",
    "epoll": "后端开发",
    "reactor": "后端开发",
    "内存映射": "后端开发",
    "微服务": "后端开发",
    "mysql": "数据存储",
    "数据库": "数据存储",
    "关系型数据库": "数据存储",
    "xml": "数据存储",
    "linux": "工程工具",
    "git": "工程工具",
    "gdb": "工程工具",
    "apipost": "工程工具",
    "api测试": "工程工具",
}

_DIRECTORY_CATEGORY_BY_CATALOG = {
    "programming_language": "编程语言",
    "programming": "编程语言",
    "language": "编程语言",
    "编程语言": "编程语言",
    "foundation": "计算机基础",
    "基础": "计算机基础",
    "framework": "后端开发",
    "backend": "后端开发",
    "tool": "工程工具",
    "工程工具": "工程工具",
}

# Common resume technologies that may not yet exist in the governed catalog.
# They are emitted only when present in an explicit skill section or a
# project's declared technology list, and always retain source evidence.
_FALLBACK_RESUME_SKILLS = {
    "Android SDK": "工程工具", "CAN": "其他技术", "C": "编程语言",
    "Celery": "后端开发", "Epoll": "后端开发", "etcd": "数据存储",
    "Flink": "其他技术", "FreeRTOS": "其他技术", "Goroutine": "后端开发",
    "Gradle": "工程工具", "Java 17": "编程语言", "Jetpack": "工程工具",
    "JMeter": "工程工具", "JUnit": "工程工具", "Pinia": "后端开发",
    "Power BI": "其他技术", "RabbitMQ": "后端开发", "Retrofit": "工程工具",
    "Room": "数据存储", "Spark": "其他技术", "STL": "后端开发",
    "UART": "其他技术", "Vue 3": "后端开发",
}


def _is_technical_resume_skill(name: object, category: object) -> bool:
    """Exclude soft qualities from a resume's computer-skill directory."""

    normalized_name = str(name or "").strip().lower()
    normalized_category = str(category or "").strip().lower()
    return (
        normalized_category != "soft_skill"
        and not any(term in normalized_name for term in _NON_TECHNICAL_SKILL_TERMS)
    )


def _directory_category(name: object, catalog_category: object) -> str:
    """Map catalog terms to the stable two-level resume-skill directory."""

    normalized_name = _normalized_term(name)
    if normalized_name in _DIRECTORY_CATEGORY_BY_NAME:
        return _DIRECTORY_CATEGORY_BY_NAME[normalized_name]
    return _DIRECTORY_CATEGORY_BY_CATALOG.get(
        str(catalog_category or "").strip().lower(), "其他技术"
    )


def _apply_skill_directory(payload: dict) -> None:
    """Persist two-level directory metadata and separated evidence for each skill."""

    technical_skills: list[dict] = []
    for skill in payload.get("skills") or []:
        if not isinstance(skill, dict) or not _is_technical_resume_skill(
            skill.get("name"), skill.get("category")
        ):
            continue
        skill["directory_category"] = _directory_category(
            skill.get("name"), skill.get("category")
        )
        grouped = {"resume_evidence": [], "project_evidence": []}
        for evidence in skill.get("evidence_items") or []:
            if not isinstance(evidence, dict):
                continue
            group_key = (
                "project_evidence"
                if evidence.get("project_id") or evidence.get("project_name")
                else "resume_evidence"
            )
            grouped[group_key].append(evidence)
        skill["evidence_groups"] = grouped
        technical_skills.append(skill)
    payload["skills"] = technical_skills


def _infer_proficiency(evidence_items: list[dict]) -> tuple[str, str, str]:
    """Infer the simple resume-only level from traceable project evidence."""

    project_evidence = [
        item for item in evidence_items
        if item.get("project_id") or item.get("project_name")
    ]
    if any(_EXPERT_PROFICIENCY.search(str(item.get("description") or "")) for item in project_evidence):
        return "expert", "精通", "evidence_inferred"
    if project_evidence:
        return "familiar", "熟悉", "evidence_inferred"
    return "aware", "了解", "mention_inferred"


def _years(text: str, name: str) -> float | None:
    """Return years of experience only when a year number appears nearby."""

    position = text.lower().find(name.lower())
    if position < 0:
        return None
    nearby = text[max(0, position - 30): position + len(name) + 50]
    match = re.search(r"(\d+(?:\.\d+)?)\s*年", nearby)
    return float(match.group(1)) if match else None


def _select_evidence_line(lines: list[str], matched_term: str) -> str:
    candidates = [line for line in lines if _contains_skill_term(line, matched_term)]
    if not candidates:
        return matched_term

    def quality(line: str) -> tuple[int, int]:
        score = 0
        if re.search(r"项目|系统|平台|模型", line):
            score += 3
        if re.search(r"负责|主导|设计|实现|开发|构建|训练|完成", line):
            score += 3
        if re.search(r"提升|降低|上线|交付|测试|\d+(?:\.\d+)?\s*(?:%|条|万|个)", line):
            score += 2
        return score, len(line)

    return max(candidates, key=quality)


def _evidence_matches(lines: list[str], matched_term: str, limit: int = 3) -> list[tuple[int, str]]:
    """Return the strongest traceable resume lines for a matched term."""

    candidates = [
        (line_number, line)
        for line_number, line in enumerate(lines, start=1)
        if _contains_skill_term(line, matched_term)
    ]

    def quality(candidate: tuple[int, str]) -> tuple[int, int, int]:
        line_number, line = candidate
        score = 0
        if re.search(r"\u9879\u76ee|\u7cfb\u7edf|\u5e73\u53f0|\u6a21\u578b", line):
            score += 3
        if re.search(r"\u8d1f\u8d23|\u4e3b\u5bfc|\u8bbe\u8ba1|\u5b9e\u73b0|\u5f00\u53d1|\u6784\u5efa|\u8bad\u7ec3|\u5b8c\u6210", line):
            score += 3
        if re.search(r"\u63d0\u5347|\u964d\u4f4e|\u4e0a\u7ebf|\u4ea4\u4ed8|\u6d4b\u8bd5|\d+(?:\.\d+)?\s*(?:%|\u6761|\u4e07|\u4e2a)", line):
            score += 2
        return score, len(line), -line_number

    return sorted(candidates, key=quality, reverse=True)[:limit]


def _normalized_term(value: object) -> str:
    return re.sub(r"\s+", "", str(value or "")).lower()


def _skill_term_pattern(term: str) -> re.Pattern[str]:
    """Match a skill token without matching it inside a longer identifier."""

    value = term.strip()
    if _normalized_term(value) == "c++":
        return re.compile(r"(?<![A-Za-z0-9])C\+\+(?:11|14|17|20|23)?(?![A-Za-z0-9])", re.I)
    if _normalized_term(value) == "c":
        return re.compile(r"(?<![A-Za-z0-9])C(?![A-Za-z0-9+])", re.I)
    return re.compile(rf"(?<![A-Za-z0-9]){re.escape(value)}(?![A-Za-z0-9])", re.I)


def _contains_skill_term(text: str, term: str) -> bool:
    return bool(_skill_term_pattern(term).search(text))


def _evidence_item(
    *,
    description: str,
    line_number: int | None,
    source_section: str = "\u7b80\u5386\u539f\u6587",
    project: dict | None = None,
) -> dict:
    return {
        "id": f"evidence_{uuid4().hex[:12]}",
        "description": description,
        "source_section": "\u9879\u76ee\u7ecf\u5386" if project else source_section,
        "source_location": {"line": line_number} if line_number else None,
        "project_id": project.get("id") if project else None,
        "project_name": project.get("name") if project else None,
        "verification_status": "self_reported",
    }


def _assign_proficiency_levels(payload: dict) -> None:
    """Keep every extracted skill at or above “aware” and apply two evidence gates."""

    for skill in payload.get("skills") or []:
        proficiency, label, basis = _infer_proficiency(skill.get("evidence_items") or [])
        skill["proficiency"] = proficiency
        skill["level"] = label
        skill["level_basis"] = basis


_PROJECT_SECTION = re.compile(r"^(?:项目(?:经历|经验|实践)|项目经验|项目作品)\s*[:：]?$", re.I)
_PROJECT_SECTION_END = re.compile(
    r"^(?:教育(?:背景|经历)?|工作经历|实习经历|专业技能|技能(?:特长)?|获奖|奖项(?:荣誉及证书)?|证书|"
    r"自我评价|求职意向|校园经历|校园与开源实践|社会实践)\s*[:：]?$",
    re.I,
)
_PROJECT_START = re.compile(
    r"^(?:[（(]\s*\d{1,2}\s*[)）]|(?:项目\s*)?\d{1,2}[.、])?\s*"
    r"(?P<start>(?:19|20)\d{2}\s*[./年-]\s*\d{1,2})\s*"
    r"(?:-|－|—|至|~|～)\s*"
    r"(?P<end>(?:(?:19|20)\d{2}\s*[./年-]\s*\d{1,2})|至今|现在|present)\s*"
    r"(?P<title>.+)$",
    re.I,
)
_PROJECT_FIELD = re.compile(r"^(?P<label>应用技术|技术栈|开发环境|项目描述|项目介绍|主要工作(?:\s*\d{1,2})?|项目职责|个人职责)\s*[:：]\s*(?P<value>.*)$")
_PROJECT_ROLE = re.compile(
    r"(?:小组组长|组长|项目经理|项目负责人|负责人|独立开发|后端核心开发|前端核心开发|"
    r"算法工程师|算法开发|数据分析师|数据分析|数据开发|测试开发|嵌入式开发|Android\s*开发|DevOps\s*开发|SRE\s*工程师|"
    r"开发者|后端开发(?:工程师)?|前端开发(?:工程师)?|"
    r"全栈开发(?:工程师)?|算法(?:工程师)?|测试(?:工程师)?|成员|实习生)$",
    re.I,
)
_PROJECT_RESPONSIBILITY = re.compile(r"^\s*(?:\d{1,2}\s*[、.．]|[（(]\s*\d{1,2}\s*[)）])\s*(.+)$")
_PROJECT_TITLE = re.compile(r"^(?:(?:项目\s*)?\d{1,2}[.、．]\s*|[（(]\d{1,2}[)）]\s*|项目名称\s*[:：]\s*)(?P<title>.+)$")
_PROJECT_METADATA = re.compile(r"^(?:项目角色|担任角色|角色|项目时间|起止时间)\s*[:：]\s*(.*)$")


def _normalize_project_date(value: str) -> str:
    if value.strip().lower() in {"至今", "现在", "present"}:
        return "至今"
    match = re.search(r"((?:19|20)\d{2})\D*(\d{1,2})", value)
    if match:
        return f"{match.group(1)}-{int(match.group(2)):02d}"
    named = re.fullmatch(r"([A-Za-z]{3,9})\D*((?:19|20)\d{2})", value.strip())
    if named:
        month = {name: index for index, name in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}.get(named.group(1).lower()[:3])
        if month:
            return f"{named.group(2)}-{month:02d}"
    return value.strip()


def _split_project_title(value: str) -> tuple[str, str]:
    """Separate a trailing role without guessing a role from project prose."""

    compact = re.sub(r"\s+", " ", value).strip(" -—–|｜,，;；")
    role_match = _PROJECT_ROLE.search(compact)
    if role_match is None:
        return compact[:100], "待确认贡献"
    role = role_match.group(0)
    name = compact[:role_match.start()].strip(" -—–|｜,，;；")
    return (name or compact)[:100], role


def _project_blocks(lines: list[str]) -> list[list[tuple[int, str]]]:
    """Return numbered/date project blocks only inside an explicit project section."""

    blocks: list[list[tuple[int, str]]] = []
    current: list[tuple[int, str]] | None = None
    in_section = False
    for line_number, line in enumerate(lines, start=1):
        if _PROJECT_SECTION.match(line):
            in_section = True
            current = None
            continue
        if in_section and _PROJECT_SECTION_END.match(line):
            break
        if not in_section:
            continue
        title = _PROJECT_TITLE.match(line)
        following = lines[line_number:line_number + 1]
        separate_title = title is not None and any(
            _PROJECT_METADATA.match(item)
            or (line.startswith("项目名称") and _PROJECT_FIELD.match(item))
            for item in following
        )
        if _PROJECT_START.match(line) or separate_title:
            if current:
                blocks.append(current)
            current = [(line_number, line)]
        elif current:
            current.append((line_number, line))
    if current:
        blocks.append(current)
    return blocks


def _project_technologies(value: str) -> list[str]:
    return [item.strip() for item in re.split(r"[、,，/｜|]", value) if item.strip()][:20]


def _extract_project_block(block: list[tuple[int, str]]) -> dict | None:
    header_line, header = block[0]
    header_match = _PROJECT_START.match(header)
    title_match = _PROJECT_TITLE.match(header)
    if header_match is None and title_match is None:
        return None
    name, role = _split_project_title((header_match or title_match).group("title"))
    if not name:
        return None

    technologies: list[str] = []
    description_parts: list[str] = []
    responsibilities: list[str] = []
    active_field: str | None = None
    start_date = _normalize_project_date(header_match.group("start")) if header_match else None
    end_date = _normalize_project_date(header_match.group("end")) if header_match else None
    for _line_number, line in block[1:]:
        metadata = _PROJECT_METADATA.match(line)
        if metadata:
            value = metadata.group(1).strip()
            dates = _DATE_RANGE.search(value)
            if dates:
                start_date = _normalize_project_date(dates.group("start"))
                end_date = _normalize_project_date(dates.group("end"))
                value = value[:dates.start()].strip(" -—–|｜")
            if re.match(r"^(?:项目角色|担任角色|角色)", line) and value:
                role = value
            active_field = None
            continue
        field = _PROJECT_FIELD.match(line)
        if field:
            label, value = field.group("label"), field.group("value").strip()
            if label in {"应用技术", "技术栈", "开发环境"}:
                technologies.extend(_project_technologies(value))
                active_field = "technologies"
            elif label in {"项目描述", "项目介绍"}:
                if value:
                    description_parts.append(value)
                active_field = "description"
            else:
                responsibility = _PROJECT_RESPONSIBILITY.sub(r"\1", value).strip()
                if responsibility:
                    responsibilities.append(responsibility)
                active_field = "responsibilities"
            continue

        numbered = _PROJECT_RESPONSIBILITY.match(line)
        if numbered:
            responsibilities.append(numbered.group(1).strip())
            active_field = "responsibilities"
        elif active_field == "description" and re.match(r"^(?:结合|围绕|负责|参与|实现|完成|主导|我在项目中)", line):
            responsibilities.append(line)
            active_field = "responsibilities"
        elif active_field == "description":
            description_parts.append(line)
        elif active_field == "responsibilities" and responsibilities:
            responsibilities[-1] = f"{responsibilities[-1]} {line}".strip()

    evidence = "\n".join(line for _, line in block)
    confidence = 0.58
    if technologies:
        confidence += 0.12
    if description_parts:
        confidence += 0.12
    if responsibilities:
        confidence += 0.12
    if role != "待确认贡献":
        confidence += 0.06
    return {
        "id": f"project_{uuid4().hex[:12]}",
        "name": name,
        "role": role,
        "start_date": start_date,
        "end_date": end_date,
        "technologies": list(dict.fromkeys(technologies)),
        "description": " ".join(description_parts).strip() or None,
        "responsibilities": responsibilities,
        "evidence": evidence,
        "confidence": round(min(confidence, 0.95), 2),
        "candidate": False,
        "source": "rules",
        "source_section": "项目经历",
        "source_location": {"line": header_line, "end_line": block[-1][0]},
    }


def _extract_projects(lines: list[str]) -> list[dict]:
    """Extract complete, evidence-backed projects from an explicit project section."""

    return [
        project
        for block in _project_blocks(lines)[:10]
        if (project := _extract_project_block(block)) is not None
    ]


_EDUCATION_LEVELS: tuple[tuple[str, str, int], ...] = (
    (r"博士(?:研究生|学位)?|Ph\.?D", "博士", 5),
    (r"工程硕士|专业硕士|硕士(?:研究生|学位)?|研究生|Master", "硕士", 4),
    (r"工学学士|理学学士|文学学士|学士(?:学位)?|本科|Bachelor", "本科", 3),
    (r"专科|大专|Associate", "大专", 2),
    (r"中专", "中专", 1),
)
_EDUCATION_SECTION = re.compile(r"^(?:教育(?:背景|经历)?|学习经历|学历情况)\s*[:：]?$", re.I)
_SECTION_HEADER = re.compile(r"^(?:工作经历|项目(?:经历|经验|实践|作品)|实习经历|专业技能|技能(?:特长|清单)?|核心技能|证书|自我评价|求职意向|校园(?:经历|与开源实践)|社会实践|获奖情况)\s*[:：]?$", re.I)
_SKILL_SECTION = re.compile(r"^(?:专业技能|技能(?:特长)?|技术栈|核心技能)\s*[:：]?$", re.I)
_DATE_TOKEN = r"(?:(?:19|20)\d{2}[./年-]\s?\d{1,2}|[A-Za-z]{3,9}\s*[-/]\s*(?:19|20)\d{2})"
_DATE_RANGE = re.compile(rf"(?P<start>{_DATE_TOKEN})\s*(?:-|－|—|至|~|～)\s*(?P<end>(?:{_DATE_TOKEN}|至今|现在|present))", re.I)
_SCHOOL = re.compile(r"[\u4e00-\u9fffA-Za-z·]{2,30}(?:大学|学院|学校)")


def _normalize_education_date(value: str) -> str:
    return _normalize_project_date(value)


def _education_degree(value: str) -> tuple[str, str, int] | None:
    for pattern, level, rank in _EDUCATION_LEVELS:
        match = re.search(pattern, value, re.I)
        if match:
            return level, match.group(0), rank
    return None


def _education_lines(lines: list[str]) -> list[tuple[int, str]]:
    """Prefer the education section, while still supporting concise resumes without headings."""
    section_lines: list[tuple[int, str]] = []
    in_education = False
    for line_number, line in enumerate(lines, start=1):
        if _EDUCATION_SECTION.match(line):
            in_education = True
            continue
        if in_education and _SECTION_HEADER.match(line):
            break
        if in_education:
            section_lines.append((line_number, line))
    return section_lines or list(enumerate(lines, start=1))


def _skill_text(lines: list[str]) -> str:
    """Prefer explicitly labelled skill sections to avoid treating every catalog word as a skill."""
    active = False
    has_section = False
    selected: list[str] = []
    for line in lines:
        if _SKILL_SECTION.match(line):
            active = True
            has_section = True
            continue
        if active and _SECTION_HEADER.match(line):
            break
        if active:
            selected.append(line)
    text = "\n".join(selected) if has_section else "\n".join(lines)
    # Negative clauses cannot create even catalog-backed positive skills.
    return re.sub(r"(?:尚未|未曾|没有|不会|未掌握|不熟悉|不具备|未学习|未学过|未接触|未使用)[^。；;\n]*", "", text)


def _declared_skill_terms(lines: list[str], skill_text: str) -> list[str]:
    """Open vocabulary only for explicit declarations, never arbitrary nouns."""
    values: list[str] = []
    for line in skill_text.splitlines():
        match = re.search(r"(?:熟练掌握|熟练使用|熟悉|掌握|了解|精通|擅长)\s*(.+)", line)
        labelled = re.match(r"(?:编程语言|开发语言|数据库|框架|开发工具|技术技能)\s*[:：]\s*(.+)", line)
        if match or labelled:
            value = (match or labelled).group(1)
            value = re.split(r"[。；;]|[，,]\s*(?=能够|可以|可用于|具备|能够|并|能)|(?:并能够|能够|并能)", value, maxsplit=1)[0]
            values.extend(re.split(r"[、，,]|\s+(?:和|及|与)\s+", value))
    # Explicit personal usage can declare a skill outside a dedicated skills
    # section. A project's dependency list alone still cannot do so.
    for line in lines:
        match = re.search(r"(?:我|本人)在项目中(?:使用|运用)\s*(.+?)(?:完成|实现|进行|开展)", line)
        if match:
            values.extend(re.split(r"[、，,]", match.group(1)))
    return list(dict.fromkeys(value.strip(" ：:。 ") for value in values
        if 0 < len(value.strip()) <= 60
        and _is_technical_resume_skill(value, "其他技术")
        and not re.search(r"(?:未|不会|没有|不熟悉|能够|能力|协作|沟通)", value)))


def _education_major(line: str, school_match: re.Match[str], degree_match: re.Match[str]) -> str | None:
    labelled = re.search(r"(?:专业|主修)\s*[:：]?\s*([^|｜,，;；\t]{2,40})", line)
    if labelled:
        return labelled.group(1).strip(" -—–|｜()（）")
    left, right = sorted((school_match.end(), degree_match.start()))
    between = re.sub(r"[（(][^）)]*(?:985|211|双一流)[^）)]*[）)]", "", line[left:right])
    candidate = re.sub(r"(?:专业|主修|学历|学位)\s*[:：]?", "", between).strip(" -—–|｜,，;；\t")
    if 2 <= len(candidate) <= 40 and not re.search(r"(?:19|20)\d{2}|教育|经历", candidate):
        return candidate
    return None


def _extract_education(lines: list[str]) -> list[dict]:
    """Extract one evidence-backed record per education row; never pair fields across rows."""
    records: list[dict] = []
    seen: set[tuple[str, str, str]] = set()
    for line_number, line in _education_lines(lines):
        degree = _education_degree(line)
        school_match = _SCHOOL.search(line)
        if degree is None or school_match is None:
            continue
        level, degree_label, rank = degree
        school = re.sub(r"^(?:毕业于|就读于|毕业学校|学校[:：]?|院校[:：]?|教育背景[:：]?)", "", school_match.group(0)).strip()
        key = (school, level, line)
        if key in seen:
            continue
        seen.add(key)
        degree_match = re.search(re.escape(degree_label), line, re.I) or school_match
        date_match = _DATE_RANGE.search(line)
        records.append({
            "school": school,
            "school_tags": re.findall(r"(?:985|211|双一流)", line),
            "major": _education_major(line, school_match, degree_match),
            "degree_level": level,
            "degree_label": degree_label,
            "start_date": _normalize_education_date(date_match.group("start")) if date_match else None,
            "end_date": _normalize_education_date(date_match.group("end")) if date_match and date_match.group("end").lower() not in {"至今", "现在", "present"} else ("至今" if date_match else None),
            "confidence": 0.9 if date_match else 0.76,
            "source": "rules",
            "source_location": {"line": line_number},
            "evidence": line,
            "_rank": rank,
        })
    return sorted(records, key=lambda item: (item["end_date"] not in {None, "至今"}, item["end_date"] or "", item["_rank"]), reverse=True)


def _highest_education(education: list[dict]) -> str:
    best_level = "无"
    best_rank = 0
    for item in education:
        parsed = _education_degree(str(item.get("degree_level") or item.get("degree_label") or item.get("degree") or ""))
        rank = int(item.get("_rank") or (parsed[2] if parsed else 0))
        if rank > best_rank:
            best_rank = rank
            best_level = parsed[0] if parsed else str(item.get("degree_level") or "无")
    return best_level


def _extract_name(lines: list[str]) -> str:
    """Only return an explicit, plausible name; template placeholders are not names."""
    section_titles = {
        "基本信息", "个人信息", "个人资料", "联系方式", "求职意向", "教育背景",
        "教育经历", "学习经历", "工作经历", "实习经历", "项目经历", "项目经验",
        "专业技能", "技能特长", "自我评价", "获奖情况", "证书", "荣誉",
        "basic information", "personal information", "contact information",
        "education", "work experience", "projects", "skills", "profile",
    }
    for line in lines[:5]:
        candidate = re.split(r"(?:应聘职位|求职意向|电话|邮箱|性别)\s*[:：]", line, maxsplit=1)[0]
        candidate = re.sub(r"^(?:姓名|Name)\s*[:：]?", "", candidate, flags=re.I).strip()
        if (
            re.fullmatch(r"[\u4e00-\u9fff·]{2,8}", candidate)
            and candidate.casefold() not in section_titles
        ):
            return candidate
    return "无"


def _extract_title(lines: list[str]) -> str:
    """Read an explicitly labelled target position without neighbouring template text."""
    for line in lines[:8]:
        match = re.search(
            r"(?:应聘职位|求职职位|求职意向|目标职位|意向岗位|目标岗位)\s*[:：]\s*(.+)",
            line,
        )
        if not match:
            continue
        value = re.split(r"(?:个人照片|照片|性别|电话|邮箱)\b|\s{2,}", match.group(1), maxsplit=1)[0]
        value = value.strip(" -—–|｜,，;；")
        if value:
            return value[:60]
    return "无"


def _normalize_projects(projects: list[dict]) -> list[dict]:
    normalized = []
    for index, project in enumerate(projects[:10], start=1):
        if not isinstance(project, dict):
            continue
        evidence = str(
            project.get("evidence")
            or project.get("description")
            or project.get("summary")
            or project.get("name")
            or ""
        )
        normalized.append({
            **project,
            "id": project.get("id") or f"project_{uuid4().hex[:12]}",
            "name": str(project.get("name") or f"项目 {index}"),
            "role": str(project.get("role") or "待确认贡献"),
            "evidence": evidence,
            "confidence": float(project["confidence"]) if project.get("confidence") is not None else 0.72,
            "candidate": bool(project.get("candidate", False)),
            "source": str(project.get("source") or "llm"),
            "source_section": str(project.get("source_section") or "项目经历"),
        })
    return normalized


def _build_profile(text: str, skills: list[SkillCatalog]) -> dict:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    projects = _extract_projects(lines)
    # Only an explicit skills section creates a skill candidate. Project
    # technology lists remain evidence for an already extracted candidate;
    # treating every project dependency as a declared personal skill causes
    # systematic over-extraction.
    skill_text = _skill_text(lines)
    declared_terms = _declared_skill_terms(lines, skill_text)
    personal_declarations = "\n".join(declared_terms)
    skill_text = "\n".join((skill_text, personal_declarations))
    normalized = skill_text.lower()
    found = []
    for skill in skills:
        if not _is_technical_resume_skill(skill.name, skill.category):
            continue
        terms = [skill.name, *(skill.aliases or [])]
        matched_term = next((term for term in terms if _contains_skill_term(skill_text, term)), None)
        if not matched_term:
            continue
        display_name = skill.name
        if _normalized_term(skill.name) == "c++" and "C++" not in declared_terms:
            versioned = _skill_term_pattern("C++").search(skill_text)
            if versioned:
                display_name = versioned.group(0)
        years = _years(text, matched_term)
        evidence_matches = _evidence_matches(lines, matched_term)
        evidence_text = evidence_matches[0][1] if evidence_matches else matched_term
        direct = _normalized_term(matched_term) == _normalized_term(skill.name)
        line_with_term = next((line for line in lines if _contains_skill_term(line, matched_term)), None)
        confidence = 0.45 if line_with_term is None else (0.8 if direct else 0.6)
        evidence_items = []
        for source_line, description in evidence_matches or [(None, evidence_text)]:
            linked_project = next(
                (
                    project
                    for project in projects
                    if not project.get("candidate")
                    and description in str(project.get("evidence") or "")
                ),
                None,
            )
            evidence_items.append(_evidence_item(description=description, line_number=source_line, project=linked_project))
        proficiency, proficiency_label, level_basis = _infer_proficiency(evidence_items)
        found.append({
            "id": f"resume_skill_{uuid4().hex[:12]}", "skill_id": skill.id, "name": display_name,
            "category": skill.category, "original_mentions": [matched_term], "extraction_source": "rules",
            "review_status": "needs_evidence" if confidence >= 0.7 else "pending",
            "level_basis": level_basis, "proficiency": proficiency, "level": proficiency_label,
            "years": years, "last_used": None, "evidence_strength": 0.0, "confidence": confidence,
            "alignment_status": "matched" if direct else "candidate",
            "status": "needs_evidence" if confidence >= 0.7 else "low_confidence",
            "evidence": evidence_text, "evidence_items": evidence_items,
        })
    declaration_categories = {term: _DIRECTORY_CATEGORY_BY_NAME.get(term.lower(), "其他技术") for term in declared_terms}
    # A catalog alias must keep its canonical catalog identity; unknown explicit
    # terms remain candidates with skill_id=None until reviewed/aligned.
    catalog_terms = {_normalized_term(term) for skill in skills for term in [skill.name, *(skill.aliases or [])]}
    declaration_categories = {k: v for k, v in declaration_categories.items() if _normalized_term(k) not in catalog_terms}
    for fallback_name, fallback_category in {**_FALLBACK_RESUME_SKILLS, **declaration_categories}.items():
        if not _contains_skill_term(skill_text, fallback_name):
            continue
        evidence_matches = _evidence_matches(lines, fallback_name)
        evidence_text = evidence_matches[0][1] if evidence_matches else fallback_name
        evidence_items = []
        for source_line, description in evidence_matches or [(None, evidence_text)]:
            linked_project = next(
                (
                    project for project in projects
                    if description in str(project.get("evidence") or "")
                ),
                None,
            )
            evidence_items.append(_evidence_item(
                description=description, line_number=source_line, project=linked_project
            ))
        proficiency, proficiency_label, level_basis = _infer_proficiency(evidence_items)
        found.append({
            "id": f"resume_skill_{uuid4().hex[:12]}", "skill_id": None,
            "name": fallback_name, "category": fallback_category,
            "original_mentions": [fallback_name], "extraction_source": "rules-declared" if fallback_name in declaration_categories else "rules-fallback",
            "review_status": "needs_evidence", "level_basis": level_basis,
            "proficiency": proficiency, "level": proficiency_label, "years": _years(text, fallback_name),
            "last_used": None, "evidence_strength": 0.0, "confidence": 0.8,
            "alignment_status": "candidate", "status": "needs_evidence",
            "evidence": evidence_text, "evidence_items": evidence_items,
        })

    # Multiple catalog records can represent the same displayed skill (for
    # example MySQL/mysql). Keep one stable record and merge its evidence.
    deduplicated: dict[str, dict] = {}
    for item in found:
        key = _normalized_term(item["name"])
        existing = deduplicated.get(key)
        if existing is None:
            deduplicated[key] = item
            continue
        evidence_by_key = {
            (str(entry.get("description") or ""), str(entry.get("source_location") or "")): entry
            for entry in [*existing.get("evidence_items", []), *item.get("evidence_items", [])]
        }
        existing["evidence_items"] = list(evidence_by_key.values())
        existing["original_mentions"] = list(dict.fromkeys([
            *existing.get("original_mentions", []), *item.get("original_mentions", []),
        ]))
        existing["confidence"] = max(existing["confidence"], item["confidence"])
    found = list(deduplicated.values())

    # Collapse redundant catalog children when a more specific skill is present
    # (e.g. "数据结构"/"算法" are covered by "数据结构与算法").
    skill_names = {str(item["name"]).strip().lower() for item in found}
    found = [
        item for item in found
        if not any(
            _normalized_term(item["name"]) not in {_normalized_term(term) for term in declared_terms}
            and other != item["name"]
            and str(item["name"]).strip().lower() in str(other).strip().lower()
            and len(str(other).strip()) > len(str(item["name"]).strip())
            for other in skill_names
        )
    ]
    name = _extract_name(lines)
    title_line = _extract_title(lines)
    email_match = re.search(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", text)
    phone_match = re.search(
        r"(?<!\d)(?:\+?86[-\s]?)?1[3-9](?:[-\s]?\d){9}(?!\d)", text
    )
    gender_match = re.search(r"(?:\u6027\u522b\s*[:\uff1a]?\s*)?(\u7537|\u5973)(?:\u6027)?", text)
    education = _extract_education(lines)
    basic_info = {
        "name": name,
        "title": title_line,
        "phone": re.sub(r"[^0-9+]", "", phone_match.group(0)) if phone_match else "\u65e0",
        "email": email_match.group(0) if email_match else "\u65e0",
        "gender": gender_match.group(1) if gender_match else "\u65e0",
        "education_level": _highest_education(education),
        "_confidence": {
            "name": 0.75 if name and name != "无" else 0.4,
            "title": 0.75 if title_line and title_line != "无" else 0.4,
        },
        "_source": {"name": "heuristic", "title": "heuristic"},
    }
    payload = {
        "basic_info": basic_info, "education": education, "experience": [],
        "projects": projects, "skills": found, "tools": [], "certificates": [],
        "industries": [],
    }
    _apply_skill_directory(payload)
    return payload


def _apply_semantic_records(
    payload: dict,
    result: SemanticAssistResult,
    blocks: tuple,
) -> None:
    """Merge validated model candidates while keeping them unconfirmed."""

    blocks_by_id = {block.block_id: block for block in blocks}
    existing_keys = {
        "education": {
            (
                str(item.get("school") or "").casefold(),
                str(item.get("major") or "").casefold(),
                str(item.get("start_date") or "").casefold(),
                str(item.get("end_date") or "").casefold(),
            )
            for item in payload.get("education") or []
        },
        "work_experience": {
            tuple(str(item.get(key) or "").casefold() for key in ("company", "title", "start_date", "end_date"))
            for item in payload.get("experience") or []
        },
        "project": {str(item.get("name") or "").strip().casefold() for item in payload.get("projects") or []},
        "skill": {str(item.get("name") or "").strip().casefold() for item in payload.get("skills") or []},
        "tool": {str(item).strip().casefold() for item in payload.get("tools") or []},
        "certificate": {str(item.get("name") or "").strip().casefold() for item in payload.get("certificates") or []},
        "award": {str(item.get("name") or "").strip().casefold() for item in payload.get("certificates") or []},
    }

    for candidate in result.records:
        kind = candidate["kind"]
        fields = candidate["fields"]
        references = candidate["block_ids"]
        refs = [blocks_by_id[block_id] for block_id in references if block_id in blocks_by_id]
        if not refs:
            continue
        first = refs[0]
        location = {"line": first.line, "end_line": refs[-1].line}
        quote = candidate["evidence_quote"]
        confidence = candidate["confidence"]
        candidate_id = f"semantic_{kind}_{first.block_id}_{uuid4().hex[:8]}"

        if kind == "education":
            school = fields.get("school", "")
            degree_label = str(fields.get("degree_label") or "")
            parsed_degree = _education_degree(degree_label)
            key = (
                school.casefold(),
                str(fields.get("major") or "").casefold(),
                str(fields.get("start_date") or "").casefold(),
                str(fields.get("end_date") or "").casefold(),
            )
            if key in existing_keys["education"]:
                continue
            existing_keys["education"].add(key)
            payload.setdefault("education", []).append({
                "school": school,
                "school_tags": [],
                "major": fields.get("major"),
                "degree_level": parsed_degree[0] if parsed_degree else degree_label or None,
                "degree_label": degree_label or None,
                "start_date": fields.get("start_date"),
                "end_date": fields.get("end_date"),
                "confidence": confidence,
                "source": f"{settings.llm_provider}_semantic",
                "source_location": location,
                "evidence": quote,
                "evidence_refs": references,
                "evidence_quote": quote,
                "review_status": "extracted",
                "_rank": parsed_degree[2] if parsed_degree else 0,
                "id": candidate_id,
            })
        elif kind == "work_experience":
            key = tuple(str(fields.get(name) or "").casefold() for name in ("company", "title", "start_date", "end_date"))
            if key in existing_keys["work_experience"]:
                continue
            existing_keys["work_experience"].add(key)
            payload.setdefault("experience", []).append({
                **fields,
                "id": candidate_id,
                "confidence": confidence,
                "source": f"{settings.llm_provider}_semantic",
                "source_location": location,
                "evidence": quote,
                "evidence_refs": references,
                "evidence_quote": quote,
                "review_status": "extracted",
            })
        elif kind == "project":
            name = fields.get("name", "")
            if name.strip().casefold() in existing_keys["project"]:
                continue
            existing_keys["project"].add(name.strip().casefold())
            payload.setdefault("projects", []).append({
                "id": candidate_id,
                "name": name,
                "role": fields.get("role") or "待确认贡献",
                "start_date": fields.get("start_date"),
                "end_date": fields.get("end_date"),
                "technologies": fields.get("technologies") or [],
                "description": fields.get("description"),
                "responsibilities": fields.get("responsibilities") or [],
                "evidence": quote,
                "confidence": confidence,
                "candidate": True,
                "source": f"{settings.llm_provider}_semantic",
                "source_section": "项目经历",
                "source_location": location,
                "evidence_refs": references,
                "evidence_quote": quote,
                "review_status": "extracted",
            })
        elif kind == "skill":
            name = fields.get("name", "")
            if name.strip().casefold() in existing_keys["skill"]:
                continue
            existing_keys["skill"].add(name.strip().casefold())
            evidence_block = next(
                (block for block in refs if quote in block.text),
                first,
            )
            evidence_item = {
                "id": f"evidence_{candidate_id}",
                "description": quote,
                "source_section": "大模型语义识别",
                "source_location": {"line": evidence_block.line},
                "block_id": evidence_block.block_id,
                "project_id": None,
                "verification_status": "unverified",
            }
            payload.setdefault("skills", []).append({
                "id": f"resume_skill_{candidate_id}",
                "skill_id": None,
                "name": name,
                "category": "语义识别候选",
                "original_mentions": [name],
                "extraction_source": f"{settings.llm_provider}_semantic",
                "review_status": "pending",
                "level_basis": "mention_inferred",
                "proficiency": "aware",
                "level": "了解",
                "years": None,
                "last_used": None,
                "evidence_strength": 0,
                "confidence": confidence,
                "alignment_status": "candidate",
                "status": "low_confidence",
                "verification_status": "unverified",
                "evidence": quote,
                "evidence_items": [evidence_item],
                "evidence_refs": references,
                "evidence_quote": quote,
            })
        elif kind == "tool":
            name = fields.get("name", "")
            if name.strip().casefold() not in existing_keys["tool"]:
                existing_keys["tool"].add(name.strip().casefold())
                payload.setdefault("tools", []).append(name)
        elif kind in {"certificate", "award"}:
            name = fields.get("name", "")
            if name.strip().casefold() in existing_keys[kind]:
                continue
            existing_keys[kind].add(name.strip().casefold())
            payload.setdefault("certificates", []).append({
                **fields,
                "id": candidate_id,
                "kind": kind,
                "confidence": confidence,
                "source": f"{settings.llm_provider}_semantic",
                "source_location": location,
                "evidence": quote,
                "evidence_refs": references,
                "evidence_quote": quote,
                "review_status": "extracted",
            })

    if payload.get("education"):
        payload.setdefault("basic_info", {})["education_level"] = _highest_education(
            payload["education"]
        )


def _snapshot(profile: ResumeProfile) -> dict:
    return {
        "basic_info": profile.basic_info, "education": profile.education,
        "experience": profile.experience, "projects": profile.projects,
        "skills": profile.skills, "tools": profile.tools,
        "certificates": profile.certificates, "industries": profile.industries,
        "confirmed": profile.confirmed,
    }


def _profile_quality(profile: ResumeProfile) -> dict:
    skills = profile.skills or []
    active_skills = [skill for skill in skills if skill.get("status") != "rejected" and skill.get("review_status") != "rejected"]
    unverified = [skill for skill in active_skills if skill.get("review_status") in {"pending", "needs_evidence"} or skill.get("verification_status") not in {"user_confirmed", "expert_confirmed", "external_verified"}]
    pending_count = sum(skill.get("review_status") == "pending" for skill in active_skills)
    evidence_gap_count = sum(skill.get("review_status") == "needs_evidence" for skill in active_skills)
    method = profile.extraction_method or ""
    extraction_degraded = "evidence-normalized" not in method
    return {
        "status": "degraded" if extraction_degraded or unverified else "complete", "degraded": extraction_degraded,
        "unverified_skill_count": len(unverified), "pending_skill_count": pending_count,
        "evidence_gap_skill_count": evidence_gap_count, "rejected_skill_count": len(skills) - len(active_skills),
        "category_count": len({str(skill.get("category") or "\u5f85\u5f52\u7c7b\u6280\u80fd") for skill in active_skills}),
        "skill_count": len(active_skills), "extraction_method": method,
    }


def serialize_profile(profile: ResumeProfile) -> dict:
    basic = profile.basic_info or {}
    confidence_map = basic.get("_confidence") or {}
    source_map = basic.get("_source") or {}
    anchors = basic.get("_anchors") or {}
    labels = {
        "education_level": "最高学历",
        "phone": "电话",
        "email": "邮箱",
        "gender": "性别",
    }
    placeholder_values = {"", "无", "待确认", "待确认候选人"}

    def basic_item(key: str, label: str, value: object | None = None) -> dict:
        raw = basic.get(key) if value is None else value
        text = str(raw or "").strip()
        present = text not in placeholder_values
        return {
            "key": key,
            "label": label,
            "value": text if present else "",
            "status": "extracted" if present else "missing",
            "confidence": float(confidence_map.get(key) or (0.7 if present else 0.0)),
            "source": str(source_map.get(key) or "rules"),
            "block_id": anchors.get(key),
        }

    basics = [
        basic_item("name", "姓名"),
        basic_item("title", "当前定位"),
        *[
            basic_item(key, labels.get(key, key), value)
            for key, value in basic.items()
            if key not in {"name", "title", "_confidence", "_source", "_anchors"}
        ],
    ]
    blocks = profile.source_blocks or []
    unclassified = profile.unclassified_blocks or []
    return {
        "id": profile.id, "resume_id": profile.resume_id,
        "name": basic.get("name") or "无",
        "title": basic.get("title") or "无",
        "parse_progress": 100, "confirmed": profile.confirmed,
        "revision": profile.revision, "basics": basics,
        "basic_info": basic, "education": profile.education,
        "experience": profile.experience, "projects": profile.projects,
        "skills": profile.skills, "tools": profile.tools,
        "certificates": profile.certificates, "industries": profile.industries,
        "extraction_method": profile.extraction_method,
        "blocks": blocks,
        "diagnostics": profile.parse_diagnostics or [],
        "unclassified": unclassified,
        "review_summary": review_summary(
            {
                "skills": profile.skills or [],
                "projects": profile.projects or [],
                "education": profile.education or [],
                "experience": profile.experience or [],
            },
            block_count=len(blocks),
            unclassified=unclassified,
        ),
        "quality": _profile_quality(profile),
    }


def _is_parse_task_cancelled(
    session: Session,
    task: ResumeParseTask,
    resume: Resume,
) -> bool:
    """Refresh task state so a cancellation request is observed between stages."""

    session.refresh(task)
    if task.status != "cancelled":
        return False
    resume.status = "uploaded"
    session.commit()
    return True


def run_parse_task(task_id: str) -> None:
    with SessionLocal() as session:
        task = session.get(ResumeParseTask, task_id)
        if task is None or task.status == "cancelled":
            return
        resume = session.get(Resume, task.resume_id)
        if resume is None:
            task.status, task.error = "failed", "Resume not found"
            session.commit()
            return
        try:
            started = session.execute(
                update(ResumeParseTask)
                .where(ResumeParseTask.id == task_id, ResumeParseTask.status == "pending")
                .values(
                    status="running",
                    stage="text_extraction",
                    progress=20,
                    message="正在提取文本",
                )
            )
            if started.rowcount != 1:
                session.rollback()
                return
            resume.status = "parsing"
            session.commit()
            session.refresh(task)
            extracted = extract_document(Path(resume.stored_path))
            if _is_parse_task_cancelled(session, task, resume):
                return
            text = extracted.text
            if not text.strip():
                raise ValueError("No readable text was extracted")
            layout_applied = False
            if settings.resume_layout_normalize and not (settings.resume_semantic_enrichment and settings.resume_full_context_extraction):
                preview_blocks = build_blocks(extracted)
                if should_normalize(extracted, preview_blocks):
                    task.stage, task.progress, task.message = (
                        "layout_normalization",
                        30,
                        "正在整理版式结构",
                    )
                    session.commit()
                    if _is_parse_task_cancelled(session, task, resume):
                        return
                    normalization = normalize_layout(extracted)
                    if normalization is not None:
                        extracted = apply_layout_normalization(extracted, normalization)
                        text = extracted.text
                        layout_applied = True
            task.stage, task.progress, task.message = "document_structure", 35, "正在识别简历结构"
            session.commit()
            skills = list(session.scalars(select(SkillCatalog)).all())
            task.stage, task.progress, task.message = "field_extraction", 50, "正在提取基本信息与项目经历"
            session.commit()
            payload = _build_profile(text, skills)
            if _is_parse_task_cancelled(session, task, resume):
                return
            task.stage, task.progress, task.message = "skill_normalization", 68, "正在标准化技能"
            session.commit()
            task.stage, task.progress, task.message = "rule_evidence_analysis", 82, "正在分析技能证据"
            session.commit()
            if _is_parse_task_cancelled(session, task, resume):
                return
            task.stage, task.progress, task.message = "evidence_anchoring", 88, "正在建立原文证据锚点"
            session.commit()
            attach_evidence_analyses(payload)
            _assign_proficiency_levels(payload)
            _apply_skill_directory(payload)
            blocks = build_blocks(extracted)

            # Full-context extraction treats rule output as hints, not a boundary.
            initial_summary = annotate_payload(payload, blocks)
            full_result = None
            if settings.resume_semantic_enrichment and settings.resume_full_context_extraction:
                from app.services.talent_profile.resume_full_extractor import extract_full_profile
                full_result = extract_full_profile(blocks, payload, skills)
                if full_result.applied:
                    payload = full_result.profile
                    payload["basic_info"]["education_level"] = _highest_education(payload["education"])
                    attach_evidence_analyses(payload)
                    _assign_proficiency_levels(payload)
                    _apply_skill_directory(payload)
                if _is_parse_task_cancelled(session, task, resume):
                    return
                initial_summary = annotate_payload(payload, blocks)
            remaining = initial_summary["unclassified_blocks"]
            if remaining and settings.resume_semantic_enrichment:
                task.stage, task.progress, task.message = "semantic_classification", 91, "正在按语义归类剩余原文"
                session.commit()
            from app.services.talent_profile.resume_blocks import classify_by_heading
            heading_groups = classify_by_heading(blocks, set(remaining))
            semantic_result = assist_unclassified(blocks, [bid for bid in remaining if bid not in heading_groups])
            semantic_result.classifications.update(heading_groups)
            if _is_parse_task_cancelled(session, task, resume):
                return
            _apply_semantic_records(payload, semantic_result, blocks)
            if semantic_result.records:
                # Candidate skills introduced after the first evidence pass
                # must still receive the same deterministic evidence analysis.
                attach_evidence_analyses(payload)
                _assign_proficiency_levels(payload)
                _apply_skill_directory(payload)
            anchor_summary = annotate_payload(
                payload,
                blocks,
                semantic_classifications=semantic_result.classifications,
            )
            unclassified = anchor_summary["unclassified_blocks"]
            diagnostics = build_diagnostics(
                payload,
                blocks,
                method=extracted.method,
                unclassified=unclassified,
                semantic_classifications=semantic_result.classifications,
            )
            if full_result is not None:
                diagnostics.insert(0, {
                    "code": "full_context_extraction",
                    "severity": "info" if full_result.applied else "warning",
                    "message": "已完成全文提取与原文核验；能力仍待确认" if full_result.applied else "全文模型不可用，保留规则结果",
                    "reason": full_result.reason,
                    "rejected_fields": full_result.rejected,
                    "field_evidence": full_result.field_evidence,
                    "block_ids": [],
                })
            if semantic_result.attempted:
                diagnostics.insert(
                    0,
                    {
                        "code": "semantic_enrichment",
                        "severity": "info" if semantic_result.response_received else "warning",
                        "message": (
                            f"已用大模型完成语义辅助，生成 {len(semantic_result.records)} 条待确认候选"
                            if semantic_result.response_received
                            else "大模型语义辅助暂不可用，本次保留规则解析结果"
                        ),
                        "block_ids": sorted(semantic_result.accepted_block_ids)[:20],
                    },
                )
            if layout_applied:
                diagnostics.insert(
                    0,
                    {
                        "code": "layout_normalized",
                        "severity": "info",
                        "message": "已按受约束的版式整理重排章节，正文内容未改动",
                        "block_ids": [],
                    },
                )
            task.stage, task.progress, task.message = "profile_persistence", 94, "正在生成并保存人才画像"
            session.commit()
            profile = session.scalar(select(ResumeProfile).where(ResumeProfile.resume_id == resume.id))
            if profile is None:
                profile = ResumeProfile(
                    id=f"profile_{uuid4().hex}",
                    resume_id=resume.id,
                    owner_id=resume.owner_id or settings.demo_user_id,
                )
            else:
                session.add(ProfileRevision(id=f"revision_{uuid4().hex}", profile_id=profile.id,
                                            revision=profile.revision, snapshot=_snapshot(profile), change_source="reparse"))
                profile.revision += 1
                profile.confirmed = False
            for key, value in payload.items():
                setattr(profile, key, value)
            profile.extraction_method = f"{extracted.method}+rules+semantic+anchored" if semantic_result.response_received else f"{extracted.method}+rules+anchored"
            if full_result is not None and full_result.applied:
                profile.extraction_method = f"{extracted.method}+rules+full-context-evidence-v1+anchored"
            profile.source_blocks = [
                {
                    **block.as_dict(),
                    **(
                        {"semantic_category": semantic_result.classifications[block.block_id]["category"]}
                        if block.block_id in semantic_result.classifications
                        else {}
                    ),
                    **(
                        {"semantic_confidence": semantic_result.classifications[block.block_id]["confidence"]}
                        if block.block_id in semantic_result.classifications
                        else {}
                    ),
                }
                for block in blocks
            ]
            profile.parse_diagnostics = diagnostics
            profile.unclassified_blocks = unclassified
            session.add(profile)
            resume.status = "parsed"
            # Private originals remain archived until the owner explicitly deletes them.
            completed = session.execute(
                update(ResumeParseTask)
                .where(ResumeParseTask.id == task_id, ResumeParseTask.status == "running")
                .values(
                    status="success",
                    stage="completed",
                    progress=100,
                    message="解析完成，等待用户确认",
                )
            )
            if completed.rowcount != 1:
                session.rollback()
                return
            session.commit()
        except Exception as error:
            session.rollback()
            task = session.get(ResumeParseTask, task_id)
            resume = session.get(Resume, task.resume_id) if task else None
            if task and task.status == "cancelled":
                if resume:
                    resume.status = "uploaded"
                session.commit()
                return
            if task:
                task.status, task.stage, task.message = "failed", "failed", "解析失败"
                task.error = str(error)[:1000]
            if resume:
                resume.status = "parse_failed"
            session.commit()


class ProfileService:
    def __init__(self, session: Session, owner_id: str) -> None:
        self.session = session
        self.owner_id = owner_id

    def _resume(self, resume_id: str) -> Resume:
        resume = self.session.scalar(
            select(Resume).where(
                Resume.id == resume_id,
                Resume.owner_id == self.owner_id,
            )
        )
        if resume is None:
            raise ProfileServiceError("Resume not found", 404101, 404)
        return resume

    def create_parse_task(self, resume_id: str, *, reparse: bool = False) -> ResumeParseTask:
        resume = self._resume(resume_id)
        self.session.refresh(resume, with_for_update=True)
        existing = self.latest_task(resume_id)
        if existing is not None and (existing.status in {"pending", "running"} or existing.status == "success" and not reparse):
            return existing
        task = ResumeParseTask(id=f"task_{uuid4().hex}", resume_id=resume_id)
        self.session.add(task)
        self.session.commit()
        self.session.refresh(task)
        return task

    def latest_task(self, resume_id: str) -> ResumeParseTask | None:
        self._resume(resume_id)
        return self.session.scalar(
            select(ResumeParseTask).where(ResumeParseTask.resume_id == resume_id)
            .order_by(ResumeParseTask.created_at.desc())
        )

    def cancel_parse_task(self, resume_id: str) -> ResumeParseTask:
        resume = self._resume(resume_id)
        task = self.latest_task(resume_id)
        if task is None:
            raise ProfileServiceError("Parse task not found", 404103, 404)
        if task.status not in {"pending", "running"}:
            raise ProfileServiceError("Parse task cannot be cancelled", 409103, 409)

        task.status = "cancelled"
        task.stage = "cancelled"
        task.message = "解析已取消"
        task.error = None
        resume.status = "uploaded"
        self.session.commit()
        self.session.refresh(task)
        return task

    def get_profile(self, resume_id: str) -> ResumeProfile:
        self._resume(resume_id)
        profile = self.session.scalar(select(ResumeProfile).where(
            ResumeProfile.resume_id == resume_id,
            ResumeProfile.owner_id == self.owner_id,
        ))
        if profile is None:
            raise ProfileServiceError("Resume profile not found", 404102, 404)
        return profile

    def update_profile(self, resume_id: str, payload: dict) -> ResumeProfile:
        profile = self.get_profile(resume_id)
        expected = payload.pop("revision", None)
        if expected is not None and expected != profile.revision:
            raise ProfileServiceError("Profile revision conflict", 409101, 409)
        self.session.add(ProfileRevision(
            id=f"revision_{uuid4().hex}", profile_id=profile.id,
            revision=profile.revision, snapshot=_snapshot(profile), change_source="user",
        ))
        for key in ("basic_info", "education", "experience", "projects", "skills", "tools", "certificates", "industries"):
            if payload.get(key) is not None:
                setattr(profile, key, payload[key])
        profile.revision += 1
        profile.confirmed = False
        self.session.commit()
        self.session.refresh(profile)
        return profile

    def confirm(self, resume_id: str, confirmed: bool = True) -> ResumeProfile:
        profile = self.get_profile(resume_id)
        # A user can confirm the structured profile while leaving ambiguous skills
        # pending. Matching caps their evidence weight and ignores rejected skills.
        profile.confirmed = confirmed
        profile.revision += 1
        resume = self._resume(resume_id)
        resume.status = "confirmed" if confirmed else "parsed"
        self.session.commit()
        self.session.refresh(profile)
        return profile

    def delete_resume(self, resume_id: str) -> Path:
        resume = self._resume(resume_id)
        from app.services.talent_profile.resume_privacy import remove_from_reports, archive_path
        remove_from_reports(self.session, resume_id)
        path = archive_path(resume)
        plan_ids = list(self.session.scalars(select(PathPlan.id).where(PathPlan.resume_id == resume_id)))
        if plan_ids:
            self.session.execute(delete(PathSimulation).where(PathSimulation.plan_id.in_(plan_ids)))
        self.session.execute(delete(PathPlan).where(PathPlan.resume_id == resume_id))
        self.session.execute(delete(MatchResult).where(MatchResult.resume_id == resume_id))
        profile = self.session.scalar(select(ResumeProfile).where(ResumeProfile.resume_id == resume_id))
        if profile:
            self.session.execute(delete(ProfileRevision).where(ProfileRevision.profile_id == profile.id))
            self.session.delete(profile)
        self.session.execute(delete(ResumeParseTask).where(ResumeParseTask.resume_id == resume_id))
        self.session.delete(resume)
        self.session.commit()
        return path
