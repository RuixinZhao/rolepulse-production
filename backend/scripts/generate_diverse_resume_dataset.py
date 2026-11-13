"""Build a privacy-safe, diverse 100-resume extraction benchmark.

The generated source facts are the single authority for every resume and for
the Excel gold file.  Do not manually edit a resume without updating its
source model and regenerating the gold annotations.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import date
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from textwrap import wrap
from typing import Iterable

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas


ROOT = Path(__file__).resolve().parents[2]
DATASET = ROOT / "resume_extraction_accuracy"
RESUMES = DATASET / "resumes"
GOLD = DATASET / "gold" / "简历人工标准答案.xlsx"
MANIFEST = DATASET / "manifests" / "resume_manifest.jsonl"
SUMMARY = DATASET / "dataset_summary.json"
FONT_NAME = "SimSun"
FONT_PATH = Path("C:/Windows/Fonts/simsun.ttc")
TOTAL = 100
PDF_COUNT = 55
DOCX_COUNT = 30
DOC_COUNT = 15


@dataclass(frozen=True)
class RoleSpec:
    title: str
    skills: tuple[str, ...]
    projects: tuple[tuple[str, str, tuple[str, ...]], ...]


ROLES = (
    RoleSpec("C++ 后端开发工程师", ("C++17", "STL", "并发编程", "Epoll", "TCP/IP", "MySQL", "Redis", "GDB", "CMake"), (
        ("高并发设备接入平台", "后端核心开发", ("C++17", "Epoll", "线程池", "Redis")),
        ("分布式日志采集服务", "后端开发", ("C++", "Kafka", "MySQL", "Linux")),
        ("轻量级 RPC 框架", "独立开发", ("C++", "Protobuf", "ZooKeeper", "CMake")),
    )),
    RoleSpec("Java 后端开发工程师", ("Java 17", "Spring Boot", "MyBatis", "MySQL", "Redis", "RabbitMQ", "Docker", "JVM", "Git"), (
        ("高并发积分权益平台", "后端核心开发", ("Spring Boot", "MyBatis", "MySQL", "Redis")),
        ("商城订单中心", "后端开发", ("Java", "Redis", "RocketMQ", "MySQL")),
        ("统一配置与任务调度中心", "后端开发", ("Spring Boot", "Nacos", "XXL-Job", "Docker")),
    )),
    RoleSpec("Go 后端开发工程师", ("Go", "Goroutine", "gRPC", "Gin", "Kafka", "etcd", "Redis", "Kubernetes", "Prometheus"), (
        ("设备遥测数据平台", "后端开发", ("Go", "gRPC", "Kafka", "ClickHouse")),
        ("多租户 API 网关", "独立开发", ("Go", "Gin", "Redis", "etcd")),
        ("服务配置中心", "后端开发", ("Go", "etcd", "MySQL", "Docker")),
    )),
    RoleSpec("Python 后端开发工程师", ("Python", "FastAPI", "Django", "Celery", "PostgreSQL", "Redis", "Docker", "Pytest", "Linux"), (
        ("智能文档处理平台", "后端开发", ("Python", "FastAPI", "Celery", "PostgreSQL")),
        ("异步任务编排系统", "后端开发", ("Python", "Redis", "RabbitMQ", "Docker")),
        ("企业知识库服务", "独立开发", ("Django", "PostgreSQL", "Elasticsearch", "Pytest")),
    )),
    RoleSpec("算法工程师", ("Python", "PyTorch", "深度学习", "特征工程", "OpenCV", "Pandas", "模型部署", "SQL", "Git"), (
        ("工业缺陷识别平台", "算法工程师", ("Python", "PyTorch", "OpenCV", "ONNX")),
        ("用户流失预测系统", "算法开发", ("Python", "LightGBM", "Pandas", "SQL")),
        ("模型推理部署工具", "算法工程师", ("PyTorch", "FastAPI", "Docker", "Prometheus")),
    )),
    RoleSpec("数据开发工程师", ("Python", "SQL", "Spark", "Flink", "Kafka", "Hive", "Airflow", "ClickHouse", "Linux"), (
        ("经营数据分析平台", "数据开发", ("Spark", "Hive", "MySQL", "Airflow")),
        ("实时数据质量监控系统", "后端开发", ("Flink", "Kafka", "ClickHouse", "Python")),
        ("离线任务调度工具", "独立开发", ("Python", "Airflow", "SQL", "Docker")),
    )),
    RoleSpec("前端开发工程师", ("TypeScript", "Vue 3", "React", "Vite", "ECharts", "Pinia", "Playwright", "Webpack", "Git"), (
        ("运营数据可视化平台", "前端开发", ("Vue 3", "TypeScript", "ECharts", "Vite")),
        ("知识图谱交互系统", "前端核心开发", ("React", "TypeScript", "G6", "Zustand")),
        ("组件自动化测试平台", "独立开发", ("Vue 3", "Playwright", "Vitest", "Docker")),
    )),
    RoleSpec("测试开发工程师", ("Python", "Pytest", "Playwright", "JMeter", "Jenkins", "MySQL", "Redis", "Docker", "Allure"), (
        ("交易结算自动化测试平台", "测试开发", ("Python", "Pytest", "Jenkins", "MySQL")),
        ("运营后台 Web 质量保障", "测试开发", ("Playwright", "TypeScript", "JMeter", "Docker")),
        ("移动端版本质量保障", "测试开发", ("Appium", "Python", "Charles", "Jenkins")),
    )),
    RoleSpec("嵌入式软件工程师", ("C", "C++", "FreeRTOS", "Linux", "ARM", "CAN", "UART", "Git", "GDB"), (
        ("车载控制器通信软件", "嵌入式开发", ("C", "CAN", "FreeRTOS", "STM32")),
        ("智能传感器采集系统", "嵌入式开发", ("C++", "UART", "I2C", "ARM")),
        ("设备远程升级模块", "独立开发", ("C", "Linux", "TCP/IP", "Git")),
    )),
    RoleSpec("DevOps / SRE 工程师", ("Linux", "Docker", "Kubernetes", "Jenkins", "Terraform", "Prometheus", "Grafana", "Shell", "Nginx"), (
        ("微服务发布运维平台", "DevOps 开发", ("Kubernetes", "Jenkins", "Docker", "Helm")),
        ("应用可观测性平台", "SRE 工程师", ("Prometheus", "Grafana", "Loki", "OpenTelemetry")),
        ("基础设施自动化工具", "独立开发", ("Terraform", "Ansible", "Shell", "Nginx")),
    )),
    RoleSpec("Android 开发工程师", ("Kotlin", "Java", "Android SDK", "Jetpack", "Retrofit", "Room", "Git", "Gradle", "JUnit"), (
        ("智慧校园移动应用", "Android 开发", ("Kotlin", "Jetpack", "Retrofit", "Room")),
        ("设备巡检移动终端", "Android 开发", ("Kotlin", "BLE", "MQTT", "SQLite")),
        ("离线数据同步组件", "独立开发", ("Java", "WorkManager", "Room", "JUnit")),
    )),
    RoleSpec("数据分析师", ("SQL", "Python", "Pandas", "Tableau", "Power BI", "Excel", "统计分析", "A/B 测试", "可视化"), (
        ("用户增长分析看板", "数据分析", ("SQL", "Python", "Tableau", "Excel")),
        ("营销活动效果评估", "数据分析师", ("Python", "Pandas", "A/B 测试", "Power BI")),
        ("经营指标预警系统", "独立开发", ("SQL", "Python", "ClickHouse", "可视化")),
    )),
)

SCHOOLS = (
    ("华东理工大学", "软件工程"), ("南京信息工程大学", "计算机科学与技术"),
    ("哈尔滨工业大学", "计算机技术"), ("北京邮电大学", "网络工程"),
    ("华中科技大学", "软件工程"), ("西安电子科技大学", "电子信息工程"),
    ("重庆邮电大学", "计算机科学与技术"), ("杭州电子科技大学", "数据科学与大数据技术"),
)
SURNAMES = "赵钱孙李周吴郑王冯陈褚卫蒋沈韩杨朱秦许何吕施张孔曹严华金魏陶姜"
GIVEN = ("子涵", "宇轩", "浩然", "雨桐", "思远", "嘉宁", "俊杰", "雅琪", "泽宇", "晨曦", "瑞雪", "明哲")
LAYOUTS = ("classic", "gray_red", "sidebar", "table")

# These facts drive prose variation while the structured fields remain stable.
# Each role has three domain-specific contexts, so the three projects in one
# resume do not read like copies of the same generic template.
ROLE_CONTEXTS = {
    "C++ 后端开发工程师": (("设备长连接接入", "突发连接洪峰", "连接复用与线程调度"), ("日志采集链路", "高频消息堆积", "批量写入与背压控制"), ("RPC 服务治理", "跨服务调用抖动", "超时重试与连接池")),
    "Java 后端开发工程师": (("订单与库存协同", "峰值流量下的数据一致性", "幂等校验与事务边界"), ("营销规则服务", "规则配置频繁变更", "缓存更新与灰度发布"), ("统一任务调度", "长任务排队延迟", "分片执行与失败补偿")),
    "Go 后端开发工程师": (("实时消息网关", "连接数快速增长", "协程调度与限流"), ("云原生服务编排", "服务实例弹性波动", "服务发现与优雅退出"), ("配置中心", "多环境配置漂移", "版本校验与回滚")),
    "Python 后端开发工程师": (("智能文档处理", "异步任务积压", "任务编排与结果回调"), ("知识库检索服务", "多格式内容检索", "索引增量更新与权限过滤"), ("企业问答接口", "模型响应波动", "缓存策略与接口降级")),
    "算法工程师": (("工业视觉检测", "样本分布不均", "数据增强与误检分析"), ("用户流失预测", "特征时效性不足", "特征构建与离线评估"), ("模型推理服务", "线上推理延迟", "批量推理与版本监控")),
    "数据开发工程师": (("经营数据仓库", "多源口径不一致", "分层建模与指标校验"), ("实时质量监控", "流式数据延迟", "窗口计算与异常告警"), ("离线调度平台", "依赖链路复杂", "任务编排与失败重跑")),
    "前端开发工程师": (("运营数据看板", "大数据量图表卡顿", "数据分片与渐进渲染"), ("知识图谱交互", "多级节点关系复杂", "状态管理与交互性能"), ("组件测试平台", "跨浏览器行为差异", "组件抽象与自动化回归")),
    "测试开发工程师": (("交易结算质量保障", "核心链路组合爆炸", "接口模型与数据构造"), ("运营后台质量平台", "页面流程变化频繁", "端到端回归与失败归因"), ("移动端版本验证", "弱网设备差异", "兼容性矩阵与日志采集")),
    "嵌入式软件工程师": (("车载控制器通信", "总线报文突发", "中断处理与缓存保护"), ("智能传感器采集", "采样噪声和丢包", "滤波策略与低功耗管理"), ("设备远程升级", "升级中断风险", "分片传输与断点续传")),
    "DevOps / SRE 工程师": (("微服务发布运维", "多集群发布窗口", "流水线编排与回滚"), ("应用可观测性", "故障信号分散", "指标日志链路关联"), ("基础设施自动化", "环境配置漂移", "声明式资源与变更审计")),
    "Android 开发工程师": (("校园移动应用", "多端交互状态复杂", "本地缓存与页面性能"), ("设备巡检终端", "现场网络不稳定", "离线队列与数据同步"), ("离线同步组件", "重复提交和冲突", "任务恢复与一致性合并")),
    "数据分析师": (("用户增长看板", "指标口径分散", "用户分群与漏斗分析"), ("营销活动评估", "活动效果受季节影响", "实验设计与增量评估"), ("经营预警系统", "异常波动发现滞后", "阈值策略与趋势分解")),
}

SKILL_SENTENCE_TEMPLATES = (
    "{verb}{skills}，能够独立完成模块拆分、接口设计与代码实现。",
    "{verb}{skills}，有性能分析、故障定位和问题复盘经验。",
    "{verb}{skills}，熟悉从需求评审、联调到发布验收的交付流程。",
    "{verb}{skills}，可结合业务场景完成技术选型、编码和工程化落地。",
)

OPEN_SOURCE_VARIANTS = (
    "参与技术社团的代码评审与主题分享，维护示例工程并整理问题清单。",
    "围绕岗位方向维护个人练习项目，补充自动化脚本、部署说明和版本记录。",
    "参加校园创新项目，负责需求拆分、接口联调和阶段成果演示。",
    "为开源组件提交文档或测试改进，能够根据反馈完善实现和使用说明。",
)

AWARD_VARIANTS = (
    "校级学业奖学金　｜　程序设计类竞赛奖项　｜　英语 CET-6",
    "优秀学生干部　｜　软件创新类竞赛奖项　｜　英语 CET-6",
    "综合奖学金　｜　开源实践项目优秀成果　｜　普通话水平测试",
    "专业奖学金　｜　数据分析或工程实践竞赛奖项　｜　英语 CET-6",
)

PROJECT_SIGNALS = (
    "把关键链路拆成可观测的阶段指标",
    "将异常样本沉淀为可回放的回归数据",
    "为后续扩容预留配置化和灰度开关",
    "通过变更单和检查清单降低发布风险",
    "把现场反馈整理成下一轮迭代输入",
    "补充边界场景说明，方便团队复用",
    "以小流量验证方案后再逐步放量",
    "将排查过程整理为故障定位路径",
    "为关键接口增加可追踪的请求标识",
    "把重复操作封装为脚本并纳入流水线",
    "按版本保留实验记录和验收截图",
    "同步维护接口约定与数据字典",
)


def clean_previous_generated_files() -> None:
    """Remove only generated dataset artifacts, retaining docs and templates."""
    for directory in (RESUMES, GOLD.parent, MANIFEST.parent):
        directory.mkdir(parents=True, exist_ok=True)
    for path in RESUMES.glob("resume_*"):
        if path.is_file():
            path.unlink()
    for path in (GOLD, GOLD.parent / "gold_facts.json", MANIFEST, SUMMARY):
        if path.exists():
            path.unlink()


def candidate_name(index: int) -> str:
    return SURNAMES[index % len(SURNAMES)] + GIVEN[(index * 3) % len(GIVEN)]


def compact_lines(text: str, width: int = 73) -> list[str]:
    """Wrap Chinese and mixed text deterministically without splitting words when possible."""
    if len(text) <= width:
        return [text]
    parts: list[str] = []
    current = ""
    for char in text:
        current += char
        if len(current) >= width and char in "，；。、：）":
            parts.append(current)
            current = ""
    if current:
        parts.extend(wrap(current, width=width, break_long_words=True, break_on_hyphens=False))
    return parts


def project_details(
    project: tuple[str, str, tuple[str, ...]],
    index: int,
    role_title: str,
    project_slot: int,
) -> dict[str, object]:
    name, role, technologies = project
    context, challenge, focus = ROLE_CONTEXTS[role_title][project_slot]
    start_year = 2025 - (index % 3)
    start_month = (index * 3) % 9 + 1
    end_month = min(start_month + 3, 12)
    metric = 18 + (index * 7 + project_slot * 3) % 18
    volume = 30 + (index * 29 + project_slot * 17) % 970
    summary_templates = (
        f"围绕{context}建设{name}，负责从需求拆解到模块落地，重点解决{challenge}，形成可持续迭代的交付方案，并沉淀接口规范、监控看板与回滚预案；项目日均处理约{volume}万条记录。",
        f"针对{challenge}，在{name}中设计{focus}方案，串联数据处理、异常兜底和上线验证，支撑业务稳定运行，方便后续版本平滑扩展；阶段验收覆盖约{volume}万条样本。",
        f"以{name}为载体，完成{context}相关能力建设；通过边界梳理、链路压测和故障复盘，提升系统的可观测性、可维护性与问题响应效率，峰值流量按约{volume}万次请求验证。",
        f"参与{name}的架构设计与工程实现，聚焦{focus}，将关键流程沉淀为可复用组件，同时补齐权限、配置和操作文档等配套能力，累计维护约{volume}项测试记录。",
        f"从业务流程和技术约束出发推进{name}，优先治理{challenge}，让核心功能具备明确的监控、回滚和验收标准，并支持多环境部署；本轮完成约{volume}条数据核对。",
        f"负责{name}的核心迭代，围绕{context}完成方案评审、编码联调与发布复盘，保证需求按阶段稳定交付并可追踪验证，覆盖约{volume}个业务接口或指标。",
    )
    duty_templates = (
        f"拆分{focus}相关模块，完成{technologies[0]}接口、参数校验和异常分支设计，补充关键链路日志，并为高频路径增加可观测字段；",
        f"针对{challenge}建立数据或状态处理方案，使用{technologies[1]}串联服务协同，覆盖超时、重试、幂等和边界数据，确保失败请求可恢复；",
        f"围绕{focus}补齐自动化验证与监控指标，通过压测、现场日志和慢请求分析定位瓶颈，使核心指标改善约{metric}%，并形成回归基线；",
        f"整理配置、部署和回滚流程，推动代码评审、联调验收与问题复盘，将关键操作写入检查清单，降低后续维护成本；",
        f"沉淀{context}的接口约定与故障排查手册，配合上下游完成版本切换、数据核对和异常告警验证；",
    )
    duties = (
        tuple(
            duty_templates[(index + project_slot + offset) % len(duty_templates)]
            + f"{PROJECT_SIGNALS[(index + project_slot + offset * 3) % len(PROJECT_SIGNALS)]}。"
            for offset in range(3)
        )
    )
    return {
        "name": name,
        "role": role,
        "start_date": f"{start_year}-{start_month:02d}",
        "end_date": f"{start_year}-{end_month:02d}",
        "technologies": technologies,
        "description": summary_templates[(index + project_slot) % len(summary_templates)],
        "responsibilities": duties,
        "result": f"交付结果：{focus}相关能力完成验收，核心指标改善约{metric}%，并保留压测记录、版本变更单和回滚路径。",
    }


def resume_model(index: int) -> dict[str, object]:
    role = ROLES[(index - 1) % len(ROLES)]
    school, major = SCHOOLS[(index * 5 - 1) % len(SCHOOLS)]
    degree = "硕士" if index % 4 == 0 else "本科"
    education = [{
        "school": school,
        "major": major,
        "degree": degree,
        "start_date": "2023-09" if degree == "硕士" else "2019-09",
        "end_date": "2026-06" if degree == "硕士" else "2023-06",
    }]
    if degree == "硕士":
        bachelor_school, bachelor_major = SCHOOLS[(index * 5 + 2) % len(SCHOOLS)]
        education.append({"school": bachelor_school, "major": bachelor_major, "degree": "本科", "start_date": "2019-09", "end_date": "2023-06"})
    return {
        "resume_id": f"resume_{index:03d}",
        "name": candidate_name(index - 1),
        "gender": "女" if index % 3 == 0 else "男",
        "phone": f"139-0000-{index:04d}",
        "email": f"candidate{index:03d}@example.test",
        "title": role.title,
        "education": education,
        "skills": role.skills[:6 + index % 4],
        "projects": [
            project_details(project, index + project_index, role.title, project_index)
            for project_index, project in enumerate(role.projects)
        ],
        "layout": LAYOUTS[(index - 1) % len(LAYOUTS)],
        "difficulty": "standard" if index <= 40 else "realistic" if index <= 75 else "challenging",
    }


def resume_text(model: dict[str, object]) -> list[tuple[str, str]]:
    education = model["education"]
    lines: list[tuple[str, str]] = [
        ("header", str(model["name"])),
        ("contact", f"应聘岗位：{model['title']}"),
        ("contact", f"性别：{model['gender']}　电话：{model['phone']}　邮箱：{model['email']}"),
        ("section", "教育背景"),
    ]
    for item in education:  # type: ignore[union-attr]
        lines.append(("body", f"{item['start_date']} - {item['end_date']}　{item['school']}　{item['major']}　{item['degree']}"))
    lines.extend([("section", "专业技能")])
    skill_groups = [model["skills"][i:i + 2] for i in range(0, len(model["skills"]), 2)]  # type: ignore[index]
    verbs = ("熟悉", "掌握", "了解", "能够使用")
    template_offset = int(str(model["resume_id"])[-3:])
    for position, skills in enumerate(skill_groups):
        template = SKILL_SENTENCE_TEMPLATES[(template_offset + position) % len(SKILL_SENTENCE_TEMPLATES)]
        lines.append(("bullet", template.format(verb=verbs[min(position, len(verbs) - 1)], skills="、".join(skills))))
    lines.append(("section", "项目经历"))
    for number, project in enumerate(model["projects"], 1):  # type: ignore[union-attr]
        lines.append(("project", f"({number}) {project['start_date']} - {project['end_date']}　{project['name']}　{project['role']}"))
        lines.append(("body", f"应用技术：{'、'.join(project['technologies'])}"))
        lines.append(("body", f"项目描述：{project['description']}"))
        for duty_number, duty in enumerate(project["responsibilities"], 1):
            lines.append(("body", f"主要工作 {duty_number}：{duty}"))
        lines.append(("body", f"项目成果：{project['result']}"))
    variant = template_offset % len(OPEN_SOURCE_VARIANTS)
    lines.extend([
        ("section", "开源及校园经历"),
        ("bullet", OPEN_SOURCE_VARIANTS[variant]),
        ("bullet", OPEN_SOURCE_VARIANTS[(variant + 1) % len(OPEN_SOURCE_VARIANTS)]),
        ("bullet", OPEN_SOURCE_VARIANTS[(variant + 2) % len(OPEN_SOURCE_VARIANTS)]),
        ("section", "奖项荣誉及证书"),
        ("body", AWARD_VARIANTS[variant]),
        ("body", "技能证书与作品集：岗位方向专项认证、课程设计成果及可复现实验记录。"),
    ])
    return lines


def pdf_style(layout: str) -> tuple[HexColor, HexColor, HexColor]:
    # All variants share the reference resume's restrained black/gray/red
    # system; layout remains varied for extraction testing.
    if layout == "gray_red":
        return HexColor("#222222"), HexColor("#dedede"), HexColor("#b40000")
    if layout == "sidebar":
        return HexColor("#222222"), HexColor("#e7e7e7"), HexColor("#b40000")
    if layout == "table":
        return HexColor("#222222"), HexColor("#e3e3e3"), HexColor("#b40000")
    return HexColor("#222222"), HexColor("#dedede"), HexColor("#b40000")


def draw_pdf(path: Path, model: dict[str, object]) -> None:
    accent, section_fill, rule = pdf_style(str(model["layout"]))
    canvas = Canvas(str(path), pagesize=A4, pageCompression=1)
    width, height = A4
    left, right, top, bottom = 35, width - 35, height - 31, 25
    y = top
    if model["layout"] == "sidebar":
        canvas.setFillColor(accent); canvas.rect(0, 0, 27, height, fill=1, stroke=0)
    canvas.setFillColor(accent)
    canvas.setFont(FONT_NAME, 22)
    canvas.drawString(left, y, str(model["name"]))
    canvas.setFillColor(HexColor("#222222")); canvas.setFont(FONT_NAME, 11)
    canvas.drawCentredString(width * 0.56, y + 2, f"应聘职位：{model['title']}")
    y -= 18
    canvas.setFillColor(HexColor("#333333")); canvas.setFont(FONT_NAME, 8.6)
    canvas.drawString(left, y, f"性别：{model['gender']}　电话：{model['phone']}　邮箱：{model['email']}")
    y -= 11
    for kind, text in resume_text(model)[3:]:
        if kind == "section":
            y -= 3
            canvas.setFillColor(section_fill); canvas.rect(left, y - 2.5, right - left, 13, fill=1, stroke=0)
            canvas.setFillColor(rule); canvas.rect(left, y - 3, right - left, 0.9, fill=1, stroke=0)
            canvas.setFillColor(HexColor("#171717")); canvas.setFont(FONT_NAME, 10.8)
            canvas.drawString(left + 4, y + 1, text)
            y -= 14
            continue
        font_size = 10.2 if kind == "body" else 10.4
        if kind == "project":
            canvas.setFillColor(HexColor("#171717")); canvas.setFont(FONT_NAME, 10.5)
            fields = text.split("　")
            if len(fields) >= 3:
                canvas.drawString(left, y, fields[0])
                canvas.drawCentredString(width * 0.52, y, fields[1])
                canvas.drawRightString(right, y, "　".join(fields[2:]))
                y -= 11.8
                continue
        else:
            canvas.setFillColor(HexColor("#1e1e1e")); canvas.setFont(FONT_NAME, font_size)
        prefix = "➢ " if kind == "bullet" else ""
        # Keep a safety gutter on the right.  Chinese glyphs and mixed
        # Latin/CJK strings do not have identical widths, so a character-only
        # limit of 49 can still run past the printable area.  The tighter
        # limits below leave room for the widest glyphs and punctuation.
        line_width = 44 if model["layout"] != "sidebar" else 41
        for line_index, line in enumerate(compact_lines(prefix + text, line_width)):
            if y < bottom:
                raise RuntimeError(f"{path.name} exceeded one A4 page; shorten content before regeneration")
            canvas.drawString(left + (3 if kind == "bullet" else 0), y, line)
            y -= 11.5
        if kind == "project":
            y -= 1
    canvas.save()


def scan_pdf(source: Path, target: Path) -> None:
    import pypdfium2 as pdfium

    document = pdfium.PdfDocument(str(source))
    page = document[0]
    image = page.render(scale=1.45).to_pil()
    page.close()
    document.close()
    canvas = Canvas(str(target), pagesize=A4, pageCompression=1)
    canvas.drawImage(ImageReader(image), 0, 0, width=A4[0], height=A4[1])
    canvas.save()


def set_docx_font(run, name: str = "Microsoft YaHei", size: float = 8.5, color: RGBColor | None = None, bold: bool = False) -> None:
    run.font.name = name
    run._element.rPr.rFonts.set(qn("w:eastAsia"), "微软雅黑")
    run.font.size = Pt(size)
    run.font.bold = bold
    if color:
        run.font.color.rgb = color


def style_docx_section(paragraph) -> None:
    p_pr = paragraph._p.get_or_add_pPr()
    shading = OxmlElement("w:shd")
    shading.set(qn("w:fill"), "DEDEDE")
    p_pr.append(shading)
    borders = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), "8")
    bottom.set(qn("w:space"), "1")
    bottom.set(qn("w:color"), "B40000")
    borders.append(bottom)
    p_pr.append(borders)


def draw_docx(path: Path, model: dict[str, object]) -> None:
    document = Document()
    section = document.sections[0]
    section.top_margin = Inches(0.18)
    section.bottom_margin = Inches(0.16)
    section.left_margin = Inches(0.45)
    section.right_margin = Inches(0.45)
    normal = document.styles["Normal"]
    normal.font.name = "SimSun"
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "宋体")
    normal.font.size = Pt(7.1)
    normal.paragraph_format.space_after = Pt(0)
    accent = RGBColor(34, 34, 34)

    heading = document.add_paragraph()
    heading.alignment = WD_ALIGN_PARAGRAPH.LEFT
    run = heading.add_run(str(model["name"]))
    set_docx_font(run, name="SimSun", size=17, color=accent, bold=True)
    heading.paragraph_format.space_after = Pt(0)
    target = heading.add_run(f"　　应聘职位：{model['title']}")
    set_docx_font(target, name="SimSun", size=8.8, color=RGBColor(35, 35, 35), bold=True)
    contact = document.add_paragraph()
    run = contact.add_run(f"性别：{model['gender']}　电话：{model['phone']}　邮箱：{model['email']}")
    set_docx_font(run, name="SimSun", size=7.4)
    contact.paragraph_format.space_after = Pt(2)

    for kind, text in resume_text(model)[3:]:
        # Keep the editable Office variants comfortably on one A4 page. The
        # PDF carries the explicit result line; DOCX keeps the same three
        # responsibility bullets for consistent project evidence.
        if text.startswith("项目成果："):
            continue
        paragraph = document.add_paragraph()
        if kind == "section":
            paragraph.paragraph_format.space_before = Pt(2)
            paragraph.paragraph_format.space_after = Pt(0)
            style_docx_section(paragraph)
            run = paragraph.add_run(text)
            set_docx_font(run, name="SimSun", size=8.2, color=accent, bold=True)
        else:
            prefix = "➢ " if kind == "bullet" else ""
            run = paragraph.add_run(prefix + text)
            set_docx_font(run, name="SimSun", size=7.0, color=accent, bold=kind == "project")
            paragraph.paragraph_format.space_after = Pt(0)
    document.core_properties.author = "Resume evaluation benchmark"
    document.core_properties.subject = "Privacy-safe evaluation fixture"
    document.save(path)


def find_soffice() -> Path:
    candidates = (
        Path("C:/Program Files/LibreOffice/program/soffice.exe"),
        Path("C:/Program Files (x86)/LibreOffice/program/soffice.exe"),
    )
    for candidate in candidates:
        if candidate.exists():
            return candidate
    raise RuntimeError("LibreOffice is required to generate actual .doc fixtures but soffice.exe was not found")


def convert_legacy_docs(sources: Iterable[Path]) -> None:
    soffice = find_soffice()
    source_list = list(sources)
    with tempfile.TemporaryDirectory(prefix="jobgraph-lo-profile-") as profile:
        command = [
            str(soffice), f"-env:UserInstallation={Path(profile).as_uri()}", "--headless",
            "--convert-to", "doc:MS Word 97", "--outdir", str(RESUMES), *map(str, source_list),
        ]
        result = subprocess.run(command, capture_output=True, text=True, timeout=180, check=False)
    if result.returncode != 0:
        raise RuntimeError(f"LibreOffice conversion failed: {result.stderr.strip() or result.stdout.strip()}")
    missing = [source.with_suffix(".doc").name for source in source_list if not (RESUMES / source.with_suffix(".doc").name).exists()]
    if missing:
        raise RuntimeError(f"LibreOffice did not create: {', '.join(missing)}")
    for source in source_list:
        output = RESUMES / source.with_suffix(".doc").name
        if not output.read_bytes().startswith(bytes.fromhex("D0CF11E0")):
            raise RuntimeError(f"{output.name} is not a valid legacy OLE .doc file")


def add_gold_rows(rows: list[list[str]], model: dict[str, object]) -> None:
    resume_id = str(model["resume_id"])
    for label, value in (("姓名", model["name"]), ("应聘岗位", model["title"]), ("手机号", model["phone"]), ("邮箱", model["email"]), ("性别", model["gender"])):
            rows.append([resume_id, "基本信息", "基本信息", label, str(value), "简历原文结构化记录"])
    for number, item in enumerate(model["education"], 1):  # type: ignore[union-attr]
        for label, value in (("学校", item["school"]), ("专业", item["major"]), ("学历", item["degree"]), ("学位", item["degree"]), ("开始时间", item["start_date"]), ("结束时间", item["end_date"])):
            rows.append([resume_id, "教育经历", f"教育{number}", label, str(value), "简历原文结构化记录"])
    for number, project in enumerate(model["projects"], 1):  # type: ignore[union-attr]
        for label, value in (("项目名称", project["name"]), ("项目角色", project["role"]), ("开始时间", project["start_date"]), ("结束时间", project["end_date"]), ("项目描述", project["description"])):
            rows.append([resume_id, "项目经历", f"项目{number}", label, str(value), "简历原文结构化记录"])
        for technology in project["technologies"]:
            rows.append([resume_id, "项目经历", f"项目{number}", "技术栈", str(technology), "简历原文结构化记录"])
    for skill in model["skills"]:  # type: ignore[union-attr]
            rows.append([resume_id, "专业技能", "技能", "技能名称", str(skill), "简历原文结构化记录"])


def write_gold(rows: list[list[str]]) -> None:
    workbook = Workbook()
    guide = workbook.active
    guide.title = "填写说明"
    guide.append(["说明", "本文件由结构化源数据自动生成；不得脱离简历原文手工修改标准答案。"])
    guide.append(["评测范围", "基本信息、教育经历、项目经历、专业技能"])
    sheet = workbook.create_sheet("标准答案")
    headers = ["简历编号", "模块", "记录编号", "字段", "人工标准答案", "标注说明"]
    sheet.append(headers)
    for row in rows:
        sheet.append(row)
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F4E78")
        cell.alignment = Alignment(horizontal="center")
    for column, width in {"A": 15, "B": 15, "C": 12, "D": 14, "E": 34, "F": 22}.items():
        sheet.column_dimensions[column].width = width
    sheet.freeze_panes = "A2"
    workbook.save(GOLD)


def main() -> None:
    if not FONT_PATH.exists():
        raise RuntimeError(f"Chinese font not found: {FONT_PATH}")
    pdfmetrics.registerFont(TTFont(FONT_NAME, str(FONT_PATH), subfontIndex=0))
    if PDF_COUNT + DOCX_COUNT + DOC_COUNT != TOTAL:
        raise RuntimeError("Format totals must equal TOTAL")
    clean_previous_generated_files()
    rows: list[list[str]] = []
    records: list[dict[str, object]] = []
    legacy_sources: list[Path] = []
    with tempfile.TemporaryDirectory(prefix="jobgraph-resume-source-", dir=DATASET) as temporary:
        temp_dir = Path(temporary)
        for index in range(1, TOTAL + 1):
            model = resume_model(index)
            resume_id = str(model["resume_id"])
            if index <= PDF_COUNT:
                extension, format_name = ".pdf", "scanned_pdf" if index > 45 else "searchable_pdf"
                target = RESUMES / f"{resume_id}{extension}"
                if format_name == "scanned_pdf":
                    source = temp_dir / f"{resume_id}_source.pdf"
                    draw_pdf(source, model)
                    scan_pdf(source, target)
                else:
                    draw_pdf(target, model)
            elif index <= PDF_COUNT + DOCX_COUNT:
                extension, format_name = ".docx", "docx"
                target = RESUMES / f"{resume_id}{extension}"
                draw_docx(target, model)
            else:
                extension, format_name = ".doc", "legacy_doc"
                source = temp_dir / f"{resume_id}.docx"
                draw_docx(source, model)
                legacy_sources.append(source)
                target = RESUMES / f"{resume_id}{extension}"
            add_gold_rows(rows, model)
            records.append({
                "resume_id": resume_id, "file": target.name, "format": format_name,
                "layout": model["layout"], "difficulty": model["difficulty"],
                "role": model["title"], "project_count": 3, "skill_count": len(model["skills"]),
                "contains_real_pii": False,
            })
        convert_legacy_docs(legacy_sources)
    write_gold(rows)
    MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST.write_text("\n".join(json.dumps(record, ensure_ascii=False) for record in records) + "\n", encoding="utf-8")
    summary = {
        "generated_at": date.today().isoformat(), "count": TOTAL,
        "formats": dict(Counter(str(record["format"]) for record in records)),
        "roles": dict(Counter(str(record["role"]) for record in records)),
        "layouts": dict(Counter(str(record["layout"]) for record in records)),
        "difficulties": dict(Counter(str(record["difficulty"]) for record in records)),
        "gold_fact_count": len(rows), "privacy": "privacy-safe; no real resumes or contact details",
    }
    SUMMARY.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
