#!/usr/bin/env python3
"""Generate an expanded synthetic RolePulse benchmark dataset.

The output intentionally keeps the legacy benchmark filenames consumed by
app.evaluation.dataset.BenchmarkDataset while recording expanded counts in
manifest.json.
"""

from __future__ import annotations

import argparse
import csv
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import random
from typing import Any


DATASET_ID = "rolepulse-synth-benchmark-expanded-v1.0"
DEFAULT_SEED = 20260901
LEGACY_FILENAMES = {
    "jd_inputs": "jd_inputs_120.jsonl",
    "jd_gold": "jd_gold_120.jsonl",
    "resume_inputs": "resume_inputs_360.jsonl",
    "resume_gold": "resume_gold_360.jsonl",
    "matching_gold": "matching_gold_720.jsonl",
    "skill_catalog": "skill_catalog.json",
    "role_prototypes": "role_prototypes_20.json",
}

CITIES = [
    "北京",
    "上海",
    "深圳",
    "杭州",
    "广州",
    "成都",
    "武汉",
    "南京",
    "西安",
    "苏州",
    "重庆",
    "合肥",
    "长沙",
    "青岛",
    "厦门",
    "天津",
]
COMPANIES = [
    "星穹智算科技",
    "曜石模型科技",
    "云岭数据智能",
    "极光机器人",
    "澜舟企业智能",
    "启明云原生",
    "远辰数科",
    "瀚海AI安全",
    "图灵边缘计算",
    "北辰知识工程",
    "松果智能应用",
    "凌云机器学习",
    "青禾数字平台",
    "赤霄软件",
    "明川科技",
]
SCHOOLS = [
    "合成大学01号",
    "合成大学02号",
    "合成理工学院",
    "东洲科技大学",
    "南桥信息学院",
    "启明工程大学",
]
MAJORS = [
    "计算机科学与技术",
    "软件工程",
    "人工智能",
    "数据科学与大数据技术",
    "自动化",
    "电子信息工程",
    "信息安全",
    "统计学",
]
SURNAMES = "赵钱孙李周吴郑王冯陈褚卫蒋沈韩杨朱秦尤许何吕施张孔曹严华金魏陶姜谢邹喻柏水窦章云苏潘葛奚范彭郎鲁韦昌马苗凤花方俞任袁柳鲍史唐费廉岑薛雷贺倪汤滕殷罗毕郝邬安常乐于时傅皮卞齐康伍余元卜顾孟平黄和穆萧尹"
GIVEN_NAMES = [
    "沐辰",
    "子涵",
    "亦舟",
    "思源",
    "若曦",
    "景行",
    "星野",
    "知夏",
    "闻溪",
    "予安",
    "嘉树",
    "清越",
    "明远",
    "一诺",
    "言蹊",
    "云舒",
    "承宇",
    "以宁",
    "书恒",
    "芷若",
    "南乔",
    "砚秋",
    "行简",
    "初阳",
    "向晚",
    "知远",
    "可心",
    "景澄",
    "雨桐",
    "之昂",
]
LEVEL_NAMES = {1: "了解", 2: "独立应用", 3: "熟练", 4: "专家"}
SCENARIOS = {
    "direct": ("直接匹配：核心技能、等级、经验与项目证据充分", "high"),
    "transfer": ("可迁移匹配：硬门槛满足，一项能力由相邻技能迁移", "high"),
    "gap": ("可补齐缺口：硬门槛通过，但存在非核心能力缺口", "medium"),
    "weak": ("证据不足：技能名称命中，但项目证据与量化结果偏弱", "medium"),
    "hard_missing": ("硬门槛缺失：首要核心技能没有可靠证据", "low"),
    "keyword_trap": ("关键词陷阱：否定句出现岗位关键词，实际能力来自不相关方向", "low"),
}
RATIO_PATTERNS = [
    {"direct": 18, "transfer": 12, "gap": 20, "weak": 15, "hard_missing": 20, "keyword_trap": 15},
    {"direct": 24, "transfer": 16, "gap": 15, "weak": 15, "hard_missing": 15, "keyword_trap": 15},
    {"direct": 12, "transfer": 13, "gap": 15, "weak": 10, "hard_missing": 30, "keyword_trap": 20},
    {"direct": 30, "transfer": 20, "gap": 15, "weak": 15, "hard_missing": 10, "keyword_trap": 10},
    {"direct": 10, "transfer": 10, "gap": 25, "weak": 15, "hard_missing": 25, "keyword_trap": 15},
]
SPLITS_BY_VARIANT = ["dev"] * 8 + ["validation"] * 4 + ["blind_test"] * 4
FORMATS = ["structured", "semi_structured", "narrative", "mixed_zh_en", "sparse", "ocr_noise"]
DIFFICULTIES = ["easy", "medium", "hard"]
SENIORITY = [
    ("实习", -1, 0, 1),
    ("初级", -1, 1, 2),
    ("中级", 0, 3, 5),
    ("高级", 0, 5, 8),
    ("资深", 1, 8, 12),
    ("专家级", 1, 10, 15),
    ("企业级", 0, 4, 7),
    ("平台型", 0, 5, 9),
]


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def dataset_sha256(file_hashes: dict[str, str]) -> str:
    payload = "\n".join(f"{filename}:{file_hashes[filename]}" for filename in sorted(file_hashes))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def write_json(path: Path, value: Any) -> None:
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def write_jsonl(path: Path, records: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as stream:
        for record in records:
            stream.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")


def write_csv(path: Path, rows: list[dict[str, Any]], fields: list[str]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def line_span(text: str, needle: str) -> tuple[int, int, int, str]:
    start = text.find(needle)
    if start < 0:
        return -1, -1, 0, "not_located"
    return start, start + len(needle), text[:start].count("\n") + 1, "located"


def requirement_phrase(skill: dict[str, Any]) -> str:
    phrase = f"{skill['name']}达到{LEVEL_NAMES[skill['required_level']]}水平"
    if skill["hard_gate"]:
        phrase += "，核心门槛"
    return phrase


class Generator:
    def __init__(self, source_root: Path, output_root: Path, seed: int) -> None:
        self.source_root = source_root
        self.output_root = output_root
        self.rng = random.Random(seed)
        self.seed = seed
        self.roles = json.loads((source_root / LEGACY_FILENAMES["role_prototypes"]).read_text(encoding="utf-8"))
        base_skills = json.loads((source_root / LEGACY_FILENAMES["skill_catalog"]).read_text(encoding="utf-8"))
        self.skill_by_name = {item["canonical_name"]: dict(item) for item in base_skills}
        self.jd_inputs: list[dict[str, Any]] = []
        self.jd_gold: list[dict[str, Any]] = []
        self.resume_inputs: list[dict[str, Any]] = []
        self.resume_gold: list[dict[str, Any]] = []
        self.matching_gold: list[dict[str, Any]] = []
        self.jobs: list[dict[str, Any]] = []
        self.resumes_by_role_split: dict[tuple[str, str], list[dict[str, str]]] = defaultdict(list)

    def skill_id(self, name: str) -> str:
        if name not in self.skill_by_name:
            skill_id = "skill_" + hashlib.sha1(name.encode("utf-8")).hexdigest()[:12]
            self.skill_by_name[name] = {
                "skill_id": skill_id,
                "canonical_name": name,
                "aliases": [],
                "category": "expanded",
                "schema_version": "2.0-compatible",
                "synthetic": True,
            }
        return str(self.skill_by_name[name]["skill_id"])

    def role_skill_specs(self, role: dict[str, Any], level_delta: int) -> list[dict[str, Any]]:
        specs: list[dict[str, Any]] = []
        for index, item in enumerate(role.get("required") or [], start=1):
            level = max(1, min(4, int(item.get("level") or 2) + level_delta))
            specs.append(
                {
                    "name": item["name"],
                    "skill_id": self.skill_id(item["name"]),
                    "requirement_type": "required",
                    "hard_gate": bool(item.get("hardGate")),
                    "required_level": level,
                    "importance": float(item.get("importance") or 0.7),
                    "order": index,
                }
            )
        offset = len(specs)
        for index, item in enumerate(role.get("optional") or [], start=1):
            level = max(1, min(4, int(item.get("level") or 2) + max(0, level_delta)))
            specs.append(
                {
                    "name": item["name"],
                    "skill_id": self.skill_id(item["name"]),
                    "requirement_type": "optional",
                    "hard_gate": False,
                    "required_level": level,
                    "importance": float(item.get("importance") or 0.5),
                    "order": offset + index,
                }
            )
        return specs

    def display_skill(self, spec: dict[str, Any]) -> str:
        info = self.skill_by_name.get(spec["name"], {})
        aliases = info.get("aliases") or []
        return str(aliases[0]) if aliases and self.rng.random() < 0.25 else str(spec["name"])

    def make_jd_text(
        self,
        role: dict[str, Any],
        title: str,
        company: str,
        city: str,
        published: str,
        education: str,
        min_exp: int,
        max_exp: int,
        responsibilities: list[str],
        specs: list[dict[str, Any]],
        format_type: str,
    ) -> str:
        required = [item for item in specs if item["requirement_type"] == "required"]
        optional = [item for item in specs if item["requirement_type"] == "optional"]
        if format_type == "narrative":
            return "\n".join(
                [
                    f"{company}（虚构）正在{city}建设{role.get('family', '新一代信息技术')}团队，计划招聘{title}。",
                    f"岗位会围绕{'；'.join(responsibilities)}展开，要求候选人能把技术方案落到真实业务闭环。",
                    "任职要求包括：" + "；".join(requirement_phrase(item) for item in required) + "。",
                    "加分能力包括：" + "、".join(item["name"] for item in optional) + "。",
                    f"学历要求：{education}；经验要求：{min_exp}-{max_exp}年；发布日期：{published}。",
                    "数据说明：本岗位、企业与联系方式均为竞赛合成测试数据，不对应真实招聘主体。",
                ]
            )
        if format_type == "mixed_zh_en":
            return "\n".join(
                [
                    f"Role: {title}",
                    f"Company: {company}（虚构）",
                    f"Location: {city}",
                    f"PublishedAt: {published}",
                    "Responsibilities:",
                    *[f"- {item}" for item in responsibilities],
                    "Must Have:",
                    *[f"- {requirement_phrase(item)}" for item in required],
                    "Nice to Have: " + ", ".join(item["name"] for item in optional),
                    f"Education: {education}; Experience: {min_exp}-{max_exp} years.",
                    "Synthetic benchmark record only.",
                ]
            )
        if format_type == "sparse":
            return (
                f"岗位：{title}\n城市：{city}\n学历：{education}\n经验：{min_exp}-{max_exp}年\n职责："
                + "；".join(responsibilities)
                + "\n要求："
                + "；".join(item["name"] + ("（核心）" if item["hard_gate"] else "") for item in required)
                + "\n优先："
                + "、".join(item["name"] for item in optional)
            )
        if format_type == "ocr_noise":
            return "\n".join(
                [
                    f"岗 位：{title}",
                    f"企 业：{company}（虚构）   地 点：{city}",
                    f"薪 资：面议   发 布：{published}",
                    f"学 历：{education}  经 验：{min_exp}—{max_exp}年",
                    *[f"{index}、{item}" for index, item in enumerate(responsibilities, start=1)],
                    *[f"要求{index}：{requirement_phrase(item)}" for index, item in enumerate(required, start=1)],
                    "优 先：" + "、".join(item["name"] for item in optional),
                    "本记录为合成测试数据。",
                ]
            )
        lines = [
            f"岗位名称：{title}",
            f"企业名称：{company}（虚构）",
            f"工作地点：{city}（onsite）",
            f"发布日期：{published}",
            f"学历要求：{education}；经验要求：{min_exp}-{max_exp}年",
            "岗位职责：",
            *[f"{index}. {item}" for index, item in enumerate(responsibilities, start=1)],
            "任职要求：",
            *[f"{index}. {requirement_phrase(item)}" for index, item in enumerate(required, start=1)],
            "加分项：" + "、".join(item["name"] for item in optional),
            "数据说明：本岗位、企业与联系方式均为竞赛合成测试数据，不对应真实招聘主体。",
        ]
        return "\n".join(lines) if format_type == "structured" else "；".join(lines)

    def build_jobs(self) -> None:
        job_counter = 0
        for role_index, role in enumerate(self.roles, start=1):
            base_responsibilities = list(role.get("responsibilities") or [])[:4]
            while len(base_responsibilities) < 4:
                base_responsibilities.append(f"完成{role['name']}相关业务分析与交付")
            for variant in range(16):
                job_counter += 1
                job_id = f"JOBX-{job_counter:04d}"
                prefix, delta, min_exp, max_exp = SENIORITY[variant % len(SENIORITY)]
                split = SPLITS_BY_VARIANT[variant]
                format_type = FORMATS[(role_index + variant) % len(FORMATS)]
                title = f"{prefix}{role['name']}" if prefix not in {"企业级", "平台型"} else f"{role['name']}（{prefix}方向）"
                company = COMPANIES[(role_index + variant) % len(COMPANIES)]
                city = CITIES[(role_index * 2 + variant) % len(CITIES)]
                published = f"2026-{(variant % 8) + 1:02d}-{((role_index + variant) % 25) + 1:02d}"
                education = "本科及以上" if variant % 5 else "硕士优先，本科及以上可投递"
                specs = self.role_skill_specs(role, delta)
                raw_text = self.make_jd_text(
                    role,
                    title,
                    company,
                    city,
                    published,
                    education,
                    min_exp,
                    max_exp,
                    base_responsibilities,
                    specs,
                    format_type,
                )
                self.jd_inputs.append(
                    {
                        "jd_id": job_id,
                        "raw_text": raw_text,
                        "source_name": "synthetic:rolepulse-expanded",
                        "company_name": f"{company}（虚构）",
                        "published_at": published,
                        "split": split,
                        "format_type": format_type,
                        "difficulty": DIFFICULTIES[(role_index * 3 + variant) % len(DIFFICULTIES)],
                        "raw_hash": sha256_text(raw_text),
                    }
                )
                responsibilities: list[dict[str, Any]] = []
                for index, description in enumerate(base_responsibilities, start=1):
                    start, end, line, status = line_span(raw_text, description)
                    linked = [item["skill_id"] for item in specs[max(0, index - 1) : min(len(specs), index + 2)]]
                    responsibilities.append(
                        {
                            "responsibility_id": f"RESP-{job_id}-{index:02d}",
                            "job_id": job_id,
                            "role_id": role["id"],
                            "responsibility_name": description[:24],
                            "description": description,
                            "evidence_start": start,
                            "evidence_end": end,
                            "evidence_line": line,
                            "evidence_status": status,
                            "linked_skill_ids": linked or [specs[0]["skill_id"]],
                        }
                    )
                gold_skills: list[dict[str, Any]] = []
                for index, spec in enumerate(specs, start=1):
                    start, end, line, status = line_span(raw_text, spec["name"])
                    gold_skills.append(
                        {
                            "requirement_id": f"REQ-{job_id}-{index:02d}",
                            "job_id": job_id,
                            "role_id": role["id"],
                            "skill_id": spec["skill_id"],
                            "skill_name": spec["name"],
                            "surface_name": self.display_skill(spec),
                            "requirement_type": spec["requirement_type"],
                            "hard_gate": spec["hard_gate"],
                            "required_level": spec["required_level"],
                            "required_level_name": LEVEL_NAMES[spec["required_level"]],
                            "importance": round(spec["importance"], 3),
                            "years_required": min_exp if spec["hard_gate"] else max(0, min_exp - 1),
                            "evidence_start": start,
                            "evidence_end": end,
                            "evidence_line": line,
                            "evidence_text": spec["name"],
                            "evidence_status": status,
                        }
                    )
                self.jd_gold.append(
                    {
                        "jd_id": job_id,
                        "dataset_id": DATASET_ID,
                        "synthetic": True,
                        "source_anchors": {
                            "jd_ids": [],
                            "jd_titles": [],
                            "graph_ids": [role["id"]],
                            "graph_titles": [role["name"]],
                        },
                        "gold": {
                            "normalized_title": role["name"],
                            "role_id": role["id"],
                            "role_family": role.get("family"),
                            "responsibilities": responsibilities,
                            "skills": gold_skills,
                            "industry": (role.get("industries") or ["新一代信息技术"])[0],
                            "city": city,
                            "education_min": "bachelor",
                            "experience_min_years": min_exp,
                            "experience_max_years": max_exp,
                            "is_current": True,
                            "duplicate_cluster_id": role["id"],
                        },
                        "split": split,
                        "annotation_status": "synthetic_rule_gold_pending_two_annotators",
                    }
                )
                self.jobs.append(
                    {
                        "job_id": job_id,
                        "role_id": role["id"],
                        "role_index": role_index,
                        "variant": variant,
                        "split": split,
                        "skills": specs,
                        "title": title,
                        "role_name": role["name"],
                        "family": role.get("family"),
                    }
                )

    def build_resumes(self) -> None:
        resume_counter = 0
        # Each job receives 100 unique candidates. The largest per-scenario
        # bucket in a single job is 30, so every role/split keeps at least 30
        # candidates per scenario.
        split_counts_per_role = {"dev": 180, "validation": 180, "blind_test": 180}
        scenario_cycle = ["direct", "transfer", "gap", "weak", "hard_missing", "keyword_trap"]
        for role_index, role in enumerate(self.roles, start=1):
            base_specs = self.role_skill_specs(role, 0)
            hard = [item for item in base_specs if item["hard_gate"]] or base_specs[:1]
            nonhard = [item for item in base_specs if not item["hard_gate"]]
            optional = [item for item in base_specs if item["requirement_type"] == "optional"]
            industries = role.get("industries") or ["新一代信息技术"]
            for split, count in split_counts_per_role.items():
                for local_index in range(count):
                    resume_counter += 1
                    resume_id = f"RESX-{resume_counter:05d}"
                    scenario = scenario_cycle[(local_index + role_index) % len(scenario_cycle)]
                    label = SCENARIOS[scenario][1]
                    if scenario == "direct":
                        present = base_specs[:-1]
                        weak_ids: set[str] = set()
                        trap = False
                    elif scenario == "transfer":
                        target = (nonhard or base_specs[-1:])[0]
                        transfer_source = optional[-1] if optional else base_specs[-1]
                        present = [item for item in base_specs if item["skill_id"] != target["skill_id"]]
                        if transfer_source["skill_id"] not in {item["skill_id"] for item in present}:
                            present.append(transfer_source)
                        weak_ids = set()
                        trap = False
                    elif scenario == "gap":
                        present = hard + nonhard[: max(1, len(nonhard) // 2)]
                        weak_ids = set()
                        trap = False
                    elif scenario == "weak":
                        present = list(base_specs)
                        weak_ids = {item["skill_id"] for item in nonhard[: max(1, min(3, len(nonhard)))]}
                        trap = False
                    elif scenario == "hard_missing":
                        present = [item for item in base_specs if item["skill_id"] != hard[0]["skill_id"]]
                        weak_ids = set()
                        trap = False
                    else:
                        present = optional[:1] if optional else base_specs[-1:]
                        weak_ids = set()
                        trap = True
                    seen: set[str] = set()
                    present = [item for item in present if not (item["skill_id"] in seen or seen.add(item["skill_id"]))]
                    self._add_resume(role, role_index, split, local_index, resume_counter, resume_id, scenario, label, present, weak_ids, trap, industries)

    def _add_resume(
        self,
        role: dict[str, Any],
        role_index: int,
        split: str,
        local_index: int,
        resume_counter: int,
        resume_id: str,
        scenario: str,
        label: str,
        present: list[dict[str, Any]],
        weak_ids: set[str],
        trap: bool,
        industries: list[str],
    ) -> None:
        city = CITIES[(role_index + local_index) % len(CITIES)]
        preferred = [city, CITIES[(role_index + local_index + 3) % len(CITIES)]]
        name = SURNAMES[(resume_counter - 1) % len(SURNAMES)] + GIVEN_NAMES[(resume_counter + role_index) % len(GIVEN_NAMES)]
        experience = round(0.8 + ((local_index * 0.7 + role_index) % 10), 1)
        project1 = f"PRJ-{resume_id}-01"
        project2 = f"PRJ-{resume_id}-02"
        skill_lines: list[str] = []
        skill_gold: list[dict[str, Any]] = []
        for index, spec in enumerate(present, start=1):
            surface = self.display_skill(spec)
            level = max(1, min(4, spec["required_level"] + (1 if label == "high" else 0)))
            if spec["skill_id"] in weak_ids:
                sentence = f"- {surface}：仅在课程或调研中接触，尚无独立项目交付，证据等级C。"
                level = max(1, spec["required_level"] - 1)
                evidence_strength = 0.35
                evidence_grade = "C"
                verification = "self_reported"
            else:
                sentence = f"- {surface}：在{project1 if index % 2 else project2}中独立完成相关任务，证据等级A。"
                evidence_strength = 0.9
                evidence_grade = "A"
                verification = "user_confirmed"
            skill_lines.append(sentence)
            skill_gold.append(
                {
                    "resume_skill_id": f"RSK-{resume_id}-{spec['skill_id'][-6:]}",
                    "resume_id": resume_id,
                    "skill_id": spec["skill_id"],
                    "skill_name": spec["name"],
                    "surface_name": surface,
                    "proficiency_level": level,
                    "proficiency_name": LEVEL_NAMES[level],
                    "years": round(max(0.3, experience - (index % 4) * 0.4), 1),
                    "last_used": "2026-08" if label != "low" else "2025-11",
                    "evidence_strength": evidence_strength,
                    "evidence_grade": evidence_grade,
                    "verification_status": verification,
                    "project_id": project1 if index % 2 else project2,
                    "evidence_text": sentence,
                    "evidence_start": -1,
                    "evidence_end": -1,
                    "evidence_line": 0,
                    "evidence_status": "located",
                }
            )
        if trap:
            skill_lines.append(f"- 说明：没有使用目标岗位核心技能做过生产项目，只在求职调研中看到过相关关键词。")
        raw_text = "\n".join(
            [
                f"姓名：{name}",
                f"求职方向：{role['name']}",
                f"合成邮箱：{resume_id.lower()}@example.invalid",
                f"所在城市：{city}；期望城市：{'、'.join(preferred)}",
                f"教育背景：本科及以上，{MAJORS[(resume_counter + role_index) % len(MAJORS)]}，{SCHOOLS[(resume_counter + role_index) % len(SCHOOLS)]}",
                f"相关经验：{experience}年；行业经历：{industries[local_index % len(industries)]}",
                "核心技能与证据：",
                *skill_lines,
                "项目经历：",
                f"【{role['name']}能力验证项目】核心开发",
                ("使用" + "、".join(item["name"] for item in present[:4]) + "完成从方案、开发到验证的闭环。")
                if present
                else "主要参与通用业务支持，未形成目标岗位相关项目证据。",
                f"成果：覆盖{12 + local_index % 18}个测试场景，核心指标提升{5 + local_index % 21}%。",
                f"【{role.get('family', '新一代信息技术')}工程实践】模块负责人",
                ("基于" + "、".join(item["name"] for item in present[4:8]) + "解决稳定性与质量问题。")
                if len(present) > 4
                else "承担协作支持工作，目标岗位核心能力证据有限。",
                "隐私说明：本简历全部为竞赛合成信息，不含真实个人身份、电话、住址或证件号码。",
            ]
        )
        for item in skill_gold:
            start, end, line, status = line_span(raw_text, item["surface_name"])
            item.update({"evidence_start": start, "evidence_end": end, "evidence_line": line, "evidence_status": status})
        project_skills1 = [item["skill_id"] for item in present[::2]]
        project_skills2 = [item["skill_id"] for item in present[1::2]]
        projects = []
        for index, (project_id, linked) in enumerate([(project1, project_skills1), (project2, project_skills2)], start=1):
            if linked:
                projects.append(
                    {
                        "project_id": project_id,
                        "project_name": f"{role['name']}项目{index}",
                        "role": "核心开发" if index == 1 else "模块负责人",
                        "start_date": "2025-03",
                        "end_date": "2026-08" if label != "low" else "2025-11",
                        "linked_skill_ids": list(dict.fromkeys(linked)),
                        "description": f"围绕{role['name']}完成合成业务场景验证。",
                    }
                )
        document_format = ["searchable_pdf", "docx", "two_column_pdf", "scanned_pdf"][(resume_counter + role_index) % 4]
        self.resume_inputs.append(
            {
                "resume_id": resume_id,
                "filename": resume_id + (".docx" if document_format == "docx" else ".pdf"),
                "raw_text": raw_text,
                "document_format": document_format,
                "layout_type": "two_column" if document_format == "two_column_pdf" else "scan_like" if document_format == "scanned_pdf" else "single_column",
                "split": split,
                "difficulty": DIFFICULTIES[(local_index + role_index) % len(DIFFICULTIES)],
                "synthetic": True,
                "raw_hash": sha256_text(raw_text),
            }
        )
        self.resume_gold.append(
            {
                "resume_id": resume_id,
                "dataset_id": DATASET_ID,
                "synthetic": True,
                "gold": {
                    "basic_info": {
                        "name": name,
                        "target_role": role["name"],
                        "current_city": city,
                        "preferred_cities": preferred,
                    },
                    "education": [
                        {
                            "degree": "bachelor",
                            "major": MAJORS[(resume_counter + role_index) % len(MAJORS)],
                            "school_name": SCHOOLS[(resume_counter + role_index) % len(SCHOOLS)],
                        }
                    ],
                    "experience_years": experience,
                    "industries": industries,
                    "skills": skill_gold,
                    "projects": projects,
                },
                "split": split,
                "scenario_profile": scenario,
            }
        )
        self.resumes_by_role_split[(role["id"], split)].append({"resume_id": resume_id, "scenario": scenario})

    def build_matching(self) -> dict[str, Any]:
        pointers: dict[tuple[str, str, str], int] = defaultdict(int)
        resume_gold_by_id = {record["resume_id"]: record for record in self.resume_gold}
        jobs_by_id = {job["job_id"]: job for job in self.jobs}
        label_counts: Counter[str] = Counter()
        scenario_counts: Counter[str] = Counter()
        used_resume_ids: set[str] = set()
        case_counter = 0

        def pick_candidate(role_id: str, split: str, scenario: str, used_for_job: set[str]) -> str:
            pool = [
                item["resume_id"]
                for item in self.resumes_by_role_split[(role_id, split)]
                if item["scenario"] == scenario
            ]
            key = (role_id, split, scenario)
            for _ in range(len(pool) * 2):
                resume_id = pool[pointers[key] % len(pool)]
                pointers[key] += 1
                if resume_id not in used_for_job:
                    return resume_id
            raise RuntimeError(f"not enough candidates for {role_id} {split} {scenario}")

        for job in self.jobs:
            pattern = RATIO_PATTERNS[(job["role_index"] + job["variant"]) % len(RATIO_PATTERNS)]
            used_for_job: set[str] = set()
            for scenario, count in pattern.items():
                for _ in range(count):
                    resume_id = pick_candidate(job["role_id"], job["split"], scenario, used_for_job)
                    used_for_job.add(resume_id)
                    used_resume_ids.add(resume_id)
                    case_counter += 1
                    record = self.matching_record(
                        f"CASEX-{case_counter:05d}",
                        job,
                        resume_id,
                        scenario,
                        resume_gold_by_id,
                    )
                    self.matching_gold.append(record)
                    label_counts[record["gold"]["label"]] += 1
                    scenario_counts[scenario] += 1

        return {
            "per_job_candidate_count": {
                "min": min(sum(1 for item in self.matching_gold if item["job_id"] == job["job_id"]) for job in self.jobs),
                "max": max(sum(1 for item in self.matching_gold if item["job_id"] == job["job_id"]) for job in self.jobs),
            },
            "unique_candidate_count": len(self.resume_inputs),
            "covered_candidate_count": len(used_resume_ids),
            "uncovered_candidate_count": len(self.resume_inputs) - len(used_resume_ids),
            "scenario_counts": dict(scenario_counts),
            "label_counts": dict(label_counts),
            "split_label_counts": {
                split: dict(Counter(item["gold"]["label"] for item in self.matching_gold if item["split"] == split))
                for split in ["dev", "validation", "blind_test"]
            },
        }

    def matching_record(
        self,
        case_id: str,
        job: dict[str, Any],
        resume_id: str,
        scenario: str,
        resume_gold_by_id: dict[str, dict[str, Any]],
    ) -> dict[str, Any]:
        specs = job["skills"]
        job_skill_ids = [item["skill_id"] for item in specs]
        hard_ids = {item["skill_id"] for item in specs if item["hard_gate"]}
        resume_skill_ids = {
            item["skill_id"] for item in resume_gold_by_id[resume_id]["gold"]["skills"]
        }
        nonhard = [item for item in specs if not item["hard_gate"]]
        matched: set[str] = set()
        partial: set[str] = set()
        missing: set[str] = set()
        insufficient: set[str] = set()
        transfers: list[dict[str, Any]] = []
        if scenario == "direct":
            matched = resume_skill_ids & set(job_skill_ids)
            missing = set(job_skill_ids) - matched
        elif scenario == "transfer":
            target = (nonhard or specs[-1:])[0]
            source = next((item for item in specs if item["skill_id"] in resume_skill_ids and item["skill_id"] != target["skill_id"]), None)
            for skill_id in job_skill_ids:
                if skill_id == target["skill_id"]:
                    partial.add(skill_id)
                elif skill_id in resume_skill_ids:
                    matched.add(skill_id)
                else:
                    missing.add(skill_id)
            if source:
                transfers.append(
                    {
                        "target_skill_id": target["skill_id"],
                        "target_skill": target["name"],
                        "from_skill_id": source["skill_id"],
                        "from_skill": source["name"],
                        "transfer_credit": 0.82,
                    }
                )
        elif scenario == "weak":
            weak_targets = {item["skill_id"] for item in nonhard[: max(1, min(3, len(nonhard)))]}
            for skill_id in job_skill_ids:
                if skill_id in hard_ids and skill_id in resume_skill_ids:
                    matched.add(skill_id)
                elif skill_id in weak_targets:
                    insufficient.add(skill_id)
                elif skill_id in resume_skill_ids:
                    matched.add(skill_id)
                else:
                    missing.add(skill_id)
        else:
            matched = resume_skill_ids & set(job_skill_ids)
            missing = set(job_skill_ids) - matched
        assigned = matched | partial | missing | insufficient
        missing |= set(job_skill_ids) - assigned
        hard_gate_passed = not bool(hard_ids & (missing | insufficient))
        label = SCENARIOS[scenario][1]
        if not hard_gate_passed:
            label = "low"
        score = 88 if scenario == "direct" else 83 if label == "high" else 72 if scenario == "gap" else 67 if label == "medium" else 58 if scenario == "hard_missing" else 45
        return {
            "case_id": case_id,
            "dataset_id": DATASET_ID,
            "job_id": job["job_id"],
            "job_version_id": f"{job['job_id']}-V1",
            "resume_id": resume_id,
            "split": job["split"],
            "scenario": SCENARIOS[scenario][0],
            "gold": {
                "label": label,
                "hard_gate_passed": hard_gate_passed,
                "matched_skill_ids": sorted(matched),
                "partial_skill_ids": sorted(partial),
                "missing_skill_ids": sorted(missing),
                "insufficient_evidence_ids": sorted(insufficient),
                "transferable_skills": transfers,
                "critical_gaps": sorted(missing | insufficient),
                "explanation": "按技能覆盖、证据强度、硬门槛和可迁移关系生成的合成标准答案。",
            },
            "reference_rule": {
                "algorithm_version": "expanded-hybrid-match-1.0-compatible",
                "dimensions": {
                    "required_skill_coverage": 95 if label == "high" else 72 if label == "medium" else 48,
                    "optional_skill_coverage": 70 if label == "high" else 45 if label == "medium" else 20,
                    "proficiency": 90 if label == "high" else 65 if label == "medium" else 40,
                    "project_evidence": 90 if scenario in {"direct", "transfer"} else 55 if label == "medium" else 35,
                    "freshness": 95 if label != "low" else 60,
                    "industry_experience": 90 if label == "high" else 70 if label == "medium" else 35,
                    "development_potential": 82 if scenario == "transfer" else 65,
                },
                "raw_score": score,
                "score": score,
                "label": label,
            },
            "annotation_status": "synthetic_rule_gold_pending_two_annotators",
        }

    def write(self) -> dict[str, Any]:
        self.output_root.mkdir(parents=True, exist_ok=True)
        role_output = []
        for role in self.roles:
            item = dict(role)
            item["schema_version"] = "2.0-compatible"
            item["expanded_job_variants"] = 16
            role_output.append(item)
        skill_catalog = sorted(self.skill_by_name.values(), key=lambda item: item["skill_id"])
        write_jsonl(self.output_root / LEGACY_FILENAMES["jd_inputs"], self.jd_inputs)
        write_jsonl(self.output_root / LEGACY_FILENAMES["jd_gold"], self.jd_gold)
        write_jsonl(self.output_root / LEGACY_FILENAMES["resume_inputs"], self.resume_inputs)
        write_jsonl(self.output_root / LEGACY_FILENAMES["resume_gold"], self.resume_gold)
        write_jsonl(self.output_root / LEGACY_FILENAMES["matching_gold"], self.matching_gold)
        write_json(self.output_root / LEGACY_FILENAMES["skill_catalog"], skill_catalog)
        write_json(self.output_root / LEGACY_FILENAMES["role_prototypes"], role_output)
        write_csv(
            self.output_root / "jd_cases_320.csv",
            [
                {
                    "jd_id": job["job_id"],
                    "split": job["split"],
                    "role": job["role_name"],
                    "title": job["title"],
                    "family": job["family"],
                }
                for job in self.jobs
            ],
            ["jd_id", "split", "role", "title", "family"],
        )
        write_csv(
            self.output_root / "resume_cases_10800.csv",
            [
                {
                    "resume_id": record["resume_id"],
                    "split": record["split"],
                    "target_role": record["gold"]["basic_info"]["target_role"],
                    "scenario_profile": record.get("scenario_profile"),
                    "skill_count": len(record["gold"]["skills"]),
                }
                for record in self.resume_gold
            ],
            ["resume_id", "split", "target_role", "scenario_profile", "skill_count"],
        )
        write_csv(
            self.output_root / "matching_cases_32000.csv",
            [
                {
                    "case_id": record["case_id"],
                    "split": record["split"],
                    "job_id": record["job_id"],
                    "resume_id": record["resume_id"],
                    "label": record["gold"]["label"],
                    "hard_gate_passed": record["gold"]["hard_gate_passed"],
                    "scenario": record["scenario"],
                }
                for record in self.matching_gold
            ],
            ["case_id", "split", "job_id", "resume_id", "label", "hard_gate_passed", "scenario"],
        )
        quality = self.build_quality_audit()
        write_json(self.output_root / "quality_audits.json", quality)
        hashed_files = [
            *LEGACY_FILENAMES.values(),
            "quality_audits.json",
            "jd_cases_320.csv",
            "resume_cases_10800.csv",
            "matching_cases_32000.csv",
        ]
        file_hashes = {filename: sha256_file(self.output_root / filename) for filename in hashed_files}
        manifest = {
            "dataset_id": DATASET_ID,
            "dataset_version": "1.0-expanded",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "random_seed": self.seed,
            "privacy": "100% synthetic; no real candidate personal data",
            "source_basis": [
                str(self.source_root / LEGACY_FILENAMES["role_prototypes"]),
                str(self.source_root / LEGACY_FILENAMES["skill_catalog"]),
                str(self.source_root / "manifest.json"),
            ],
            "counts": {
                "role_prototypes": len(role_output),
                "jobs": len(self.jd_inputs),
                "job_requirements": sum(len(record["gold"]["skills"]) for record in self.jd_gold),
                "job_responsibilities": sum(len(record["gold"]["responsibilities"]) for record in self.jd_gold),
                "resumes": len(self.resume_inputs),
                "resume_skills": sum(len(record["gold"]["skills"]) for record in self.resume_gold),
                "resume_projects": sum(len(record["gold"]["projects"]) for record in self.resume_gold),
                "matching_cases": len(self.matching_gold),
            },
            "splits": {
                "jobs": self.split_counts(self.jd_inputs),
                "resumes": self.split_counts(self.resume_inputs),
                "matching_cases": self.split_counts(self.matching_gold),
            },
            "labels": dict(Counter(record["gold"]["label"] for record in self.matching_gold)),
            "design": {
                "job_variants_per_role_prototype": 16,
                "candidate_profiles_per_role_prototype": 540,
                "candidates_per_job": 100,
                "job_count_target": "300+",
                "candidate_count_target": "5000+",
            },
            "schema_versions": {
                "knowledge_graph_compatible": "2.0",
                "dataset_gold": "1.0-expanded",
                "matching_reference": "expanded-hybrid-match-1.0-compatible",
            },
            "annotation_notice": "The draft labels are synthetic rule gold. Official competition claims require two independent annotators plus adjudication on the frozen blind set.",
            "file_sha256": file_hashes,
        }
        manifest["dataset_sha256"] = dataset_sha256(file_hashes)
        write_json(self.output_root / "manifest.json", manifest)
        readme = "\n".join(
            [
                "# RolePulse Expanded Synthetic Benchmark",
                "",
                f"- Dataset ID: `{DATASET_ID}`",
                f"- Dataset SHA-256: `{manifest['dataset_sha256']}`",
                f"- Jobs: {len(self.jd_inputs)}",
                f"- Resumes: {len(self.resume_inputs)}",
                f"- Matching cases: {len(self.matching_gold)}",
                "- Candidates per job: 100",
                f"- Role prototypes: {len(role_output)}",
                f"- Skills: {len(skill_catalog)}",
                "",
                "This package keeps the legacy file names required by `app.evaluation.dataset.BenchmarkDataset` while recording expanded counts in `manifest.json`.",
                "All people, companies, and documents are synthetic.",
                "",
            ]
        )
        (self.output_root / "README.md").write_text(readme, encoding="utf-8")
        return {"manifest": manifest, "quality": quality, "output": str(self.output_root)}

    @staticmethod
    def split_counts(records: list[dict[str, Any]]) -> dict[str, int]:
        counts = {split: 0 for split in ["blind_test", "dev", "validation"]}
        for record in records:
            counts[record["split"]] += 1
        return counts

    def build_quality_audit(self) -> dict[str, Any]:
        per_job = Counter(record["job_id"] for record in self.matching_gold)
        covered = {record["resume_id"] for record in self.matching_gold}
        return {
            "per_job_candidate_count": {
                "min": min(per_job.values()),
                "max": max(per_job.values()),
                "all_exactly_100": all(value == 100 for value in per_job.values()),
            },
            "unique_candidate_count": len(self.resume_inputs),
            "covered_candidate_count": len(covered),
            "uncovered_candidate_count": len(self.resume_inputs) - len(covered),
            "scenario_counts": dict(Counter(record["scenario"] for record in self.matching_gold)),
            "label_counts": dict(Counter(record["gold"]["label"] for record in self.matching_gold)),
            "split_label_counts": {
                split: dict(Counter(record["gold"]["label"] for record in self.matching_gold if record["split"] == split))
                for split in ["dev", "validation", "blind_test"]
            },
        }


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate expanded RolePulse synthetic benchmark data.")
    parser.add_argument(
        "--source-dir",
        type=Path,
        default=Path("/Users/zhaoruixin/Desktop/graph/outputs/rolepulse_benchmark_20260826/machine_readable"),
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("/Users/zhaoruixin/Desktop/graph/outputs/rolepulse_benchmark_expanded_20260901/machine_readable"),
    )
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    args = parser.parse_args()
    generator = Generator(args.source_dir.expanduser().resolve(), args.output_dir.expanduser().resolve(), args.seed)
    generator.build_jobs()
    generator.build_resumes()
    generator.build_matching()
    result = generator.write()
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
