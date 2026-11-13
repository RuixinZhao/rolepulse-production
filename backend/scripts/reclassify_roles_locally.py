#!/usr/bin/env python
"""Locally reclassify unresolved JD titles without calling an external LLM."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sys
from typing import Any

from sqlalchemy import create_engine, text

for parent in Path(__file__).resolve().parents:
    if (parent / "app").is_dir():
        sys.path.insert(0, str(parent))
        break

from app.repositories.data_governance.role_normalization import TAXONOMY_VERSION, _id, normalize_role_title


RULES: tuple[tuple[str, str], ...] = (
    ("AI Agent 编排工程师", r"agent|智能体|codingagent"),
    ("AI产品经理", r"ai.*产品|产品经理.*ai|aigc产品经理|agent产品经理"),
    ("AI 安全评测工程师", r"ai.*安全|大模型.*安全|智能体安全|ai攻防|ai.*评测|ai.*测试|大模型.*评测|agent.*评测|模型.*测评|大模型eval"),
    ("AI现场应用工程师", r"\bfde\b|前线部署|现场.*ai|ai.*现场"),
    ("大模型应用工程师", r"aigc.*工程|ai.?native|ai应用|ai产品开发|大模型.*应用|模型应用|人工智能.*应用|智能应用开发"),
    ("AI研发工程师", r"ai研发|人工智能研发|人工智能研究|通用人工智能研究|aiengineer|ai模型工程|ai算法|ai开放平台|ai系统能力|ai知识管理|ai辅助研发|新技术研发.*人工智能"),
    ("AI架构师", r"ai架构|人工智能架构|ai系统架构"),
    ("AI平台工程师", r"aihub|ai平台工程|人工智能平台工程"),
    ("端侧AI架构师", r"端侧.*ai|ai.*端侧|端云协同"),
    ("AI Infra工程师", r"ai.?infra|训练infra|智算.*平台|算力.*平台|训练.*平台|训推.*平台|大模型.*平台"),
    ("大模型训练系统工程师", r"训练系统|训练框架|并行计算|强化学习.*框架"),
    ("大模型推理优化工程师", r"推理.*优化|推理.*系统|推理.*平台|模型服务化|端侧.*推理|模型性能优化"),
    ("大模型算法工程师", r"大模型.*算法|模型.*预训练|后训练|rlhf|语言大模型|代码大模型|基座.*模型"),
    ("多模态算法工程师", r"多模态|音视频理解|音视频生成|图像视频生成|3d生成"),
    ("计算机视觉算法工程师", r"cv算法|计算机视觉|机器视觉|图形图像算法|影像.*算法|图像.*算法|屏显算法|isp算法"),
    ("语音算法工程师", r"语音算法|音频算法|语音交互|语音大模型"),
    ("自然语言处理算法工程师", r"nlp|自然语言处理"),
    ("强化学习算法工程师", r"强化学习|agenticrl"),
    ("推荐算法工程师", r"推荐算法|搜广推|搜索推荐|智能投放算法"),
    ("搜索算法工程师", r"搜索算法|ai搜索算法"),
    ("广告算法工程师", r"广告.*算法|反作弊.*算法|营销算法"),
    ("风控算法工程师", r"风控.*算法|反作弊策略|内容安全.*算法"),
    ("自动驾驶算法工程师", r"自动驾驶|泊车.*算法|端到端.*规控|端到端.*感知"),
    ("机器人算法工程师", r"机器人.*算法|具身智能算法|关节电机驱动算法|动作生成.*算法"),
    ("量子算法研究员", r"量子算法"),
    ("算法工程师", r"算法工程师|算法专家|算法研究员|研究算法工程师|算法研发|算法应用工程|端到端算法实习|高性能网络算法"),
    ("机器学习工程师", r"机器学习.*工程师|机器学习模型研发|数据挖掘"),
    ("数据科学家", r"数据科学家|数据科学岗|数据科学工程师|数据智能研究"),
    ("数据分析师", r"数据分析|经营分析|运营分析|人力分析|数据经营"),
    ("数据产品经理", r"数据产品|bi数据产品|大数据产品|产品经理.*数据平台"),
    ("数据工程师", r"数据工程|数据开发|数仓开发|数据架构|大数据架构|大数据平台|数据平台研发|数据信息整合|数据技术经理|数据闭环"),
    ("数据库工程师", r"数据库工程师|数据库开发|数据库架构|dba|postgresql"),
    ("数据运营", r"数据运营|数据标注.*运营|数据资源运营"),
    ("信息安全工程师", r"信息安全|网络安全|渗透测试|安全攻防|客户端安全|终端安全|产品安全架构"),
    ("云原生平台工程师", r"云原生|k8s|kubernetes|maas平台|云平台研发|云计算技术研发"),
    ("SRE工程师", r"sre|可观测性"),
    ("运维开发工程师", r"运维开发|devops|自动化运维开发|游戏运维开发"),
    ("系统运维工程师", r"系统运维|信息化运维|it运维|桌面运维|集群运维|机房运维|服务器运维|基础设施运维|^运维工程师|系统&运维"),
    ("网络运维工程师", r"网络运维|ip网运维|接入网.*运维|网络运营与支撑"),
    ("通信网络工程师", r"通信网络|通信协议|5g核心网|网络开发工程师|数据通信网络"),
    ("解决方案架构师", r"解决方案架构|解决方案工程师|售前方案顾问|集成方案经理|云架构工程师|智算解决方案"),
    ("系统架构师", r"系统架构|软件架构师|应用架构师|互联网app端架构|负载均衡架构"),
    ("GIS开发工程师", r"gis|地理信息.*开发"),
    ("人机交互工程师", r"人机交互|hci"),
    ("前端开发工程师", r"前端|web.*开发|跨端研发|小程序"),
    ("Android开发工程师", r"android|安卓"),
    ("iOS开发工程师", r"\bios\b|ios开发"),
    ("移动端开发工程师", r"移动端|app端"),
    ("游戏客户端开发工程师", r"unity|unreal|客户端开发|cocos|游戏客户端"),
    ("游戏服务器开发工程师", r"游戏服务器|服务器开发工程师|服务器储备主程"),
    ("游戏引擎开发工程师", r"引擎开发|渲染开发|图形.*引擎|跨端渲染引擎"),
    ("影像软件工程师", r"影像软件|影像效果"),
    ("嵌入式软件工程师", r"嵌入式.*软件|嵌入式开发|bmc软件|驱动软件|底层软件|linux开发|windows开发"),
    ("嵌入式硬件工程师", r"嵌入式硬件"),
    ("后端开发工程师", r"java|golang|python|后端|后台开发|服务端研发|软件开发工程师|应用开发工程师|研发工程师"),
    ("全栈开发工程师", r"全栈"),
    ("软件工程师", r"软件开发|软件研发|软件产品开发|软件开发岗|信息科技类"),
    ("测试开发工程师", r"测试开发|测开|qa测开|自动化测试"),
    ("软件测试工程师", r"软件测试|系统测试|性能测试|功能测试|游戏测试|测试工程师|测试经理|软件验证|算法测试|平台测试|服务器sit"),
    ("硬件测试工程师", r"硬件测试|服务器硬件测试|电性测试|ate测试|slt测试|芯片测试|产品量产测试"),
    ("测试设备开发工程师", r"测试设备|测试工艺|测试段工程师"),
    ("芯片设计工程师", r"芯片设计|npuip架构|fpga研发"),
    ("芯片CAD工程师", r"芯片.*cad|工艺库"),
    ("硬件工程师", r"硬件工程师|硬件开发|电子/电路|服务器技术工程师|存储硬件"),
    ("服务器系统工程师", r"服务器架构|服务器管理工具|服务器生产测试"),
    ("机器人系统工程师", r"机器人机电一体化|机器人系统工程"),
    ("芯片逻辑开发工程师", r"逻辑开发|逻辑技术开发"),
    ("声学工程师", r"声学|音频低功耗"),
    ("电源工程师", r"电源完整性|电源/电池"),
    ("结构工程师", r"结构工程|结构仿真|散热工程|热设计"),
    ("射频天线工程师", r"天线开发|射频工程"),
    ("高性能计算工程师", r"高性能计算|高性能算子|高性能算法库|超算|算力专家"),
    ("编译器工程师", r"编译器|编译工具"),
    ("存储系统工程师", r"存储系统|存储产品|主机/存储"),
    ("研发效能工程师", r"研发效能|工程效能|构建开发|开发工具|工具链开发|工程效率|游戏效能工具"),
    ("模型部署工程师", r"模型部署|模型交付|模型服务工程"),
    ("仿真开发工程师", r"有限元求解器|仿真.*开发|仿真软件"),
    ("数据中心工程师", r"数据中心.*设计|数据中心.*运维|idc.*运维|idc选型|算力集群.*运维"),
    ("产品经理", r"产品经理|产品策划|产品工程师"),
    ("产品运营", r"产品运营|版本运营|社区产品运营"),
    ("项目经理", r"项目经理|项目管理|pmo|研发pm"),
    ("技术美术", r"技术美术|\bta\b|pipeline.?ta|动画ta|角色ta"),
    ("游戏策划", r"游戏策划|系统策划|战斗策划|数值策划|技术策划|playable.*策划"),
    ("交互设计师", r"交互设计|交互体验"),
    ("UI设计师", r"ui设计|gui设计|平面.*设计|品牌设计"),
)

NOISE = re.compile(r"未知岗位|了解更多|正式启动|未来领军人才招聘|^专业类$|^信息科技类$|^idc数据中心团队$|多个岗位|,.*工程师")
NON_TECH = re.compile(r"销售|客户经理|渠道经理|业务经理|法务|财务|财经|采购|行政|教务|劳动保障|监察|营销策划|市场营销|市场实习|摄影师|制片人|翻译|供应链管理|内控经理|运营助理|业务专员|区域营销|广告投放|内容运营|酒店|备件管理|造价|供应商管理|商家运维|消防|环保|esh|ehs|财富|汽车$|运营管理师|资产与资源运营")


def classify(title: str) -> tuple[str, str]:
    normalized = title.casefold().replace(" ", "")
    if NOISE.search(normalized):
        return "exclude", ""
    for canonical, pattern in RULES:
        if re.search(pattern, normalized, re.IGNORECASE):
            return "role", canonical
    if NON_TECH.search(normalized):
        return "exclude", ""
    # 不把未识别的业务修饰、内部职级或单个项目名称直接固化为标准岗位。
    # 独立岗位必须命中上面的可解释职业分类规则；未命中项记录为非目标/待扩展分类。
    return "exclude", ""


def load_env() -> None:
    path = Path(__file__).resolve().parents[1] / ".env"
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip() and not line.startswith("#") and "=" in line:
                key, value = line.strip().split("=", 1)
                os.environ.setdefault(key, value)


def build_plan(database_url: str) -> dict[str, Any]:
    engine = create_engine(database_url, pool_pre_ping=True)
    with engine.connect() as connection:
        roles = [dict(row) for row in connection.execute(text("SELECT role_id,name,normalized_name FROM core.roles WHERE status='published'" )).mappings()]
        rows = [dict(row) for row in connection.execute(text(
            "SELECT jd.record_id,jd.job_title,jd.normalized_title,jd.industry FROM core.normalized_jds jd "
            "WHERE jd.cleaning_status='valid' AND jd.is_latest_version=true AND NOT EXISTS (SELECT 1 FROM core.jd_role_assignments a "
            "WHERE a.record_id=jd.record_id AND a.taxonomy_version=:version AND a.audit_status IN ('approved','pending'))"
        ), {"version": TAXONOMY_VERSION}).mappings()]
    existing = {str(role["normalized_name"]): role for role in roles}
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        title = str(row["normalized_title"] or row["job_title"] or "").strip()
        groups[normalize_role_title(title)].append(row)
    items = []
    new_roles: dict[str, dict[str, str]] = {}
    for key, records in sorted(groups.items()):
        title = Counter(str(row["normalized_title"] or row["job_title"] or "").strip() for row in records).most_common(1)[0][0]
        decision, canonical = classify(title)
        target = None
        if decision == "role":
            canonical_key = normalize_role_title(canonical)
            target = existing.get(canonical_key)
            if target is None:
                target = new_roles.setdefault(canonical_key, {"role_id": _id("role", canonical_key, "local-semantic-v1"), "name": canonical, "normalized_name": canonical_key})
        items.append({"cluster_key": key, "title": title,
                      "title_variants": sorted({str(row["normalized_title"] or row["job_title"] or "").strip() for row in records}),
                      "decision": "exclude" if target is None else ("existing" if canonical_key in existing else "new"),
                      "canonical_name": canonical, "target_role_id": target["role_id"] if target else None,
                      "record_ids": [str(row["record_id"]) for row in records],
                      "industries": sorted({str(row["industry"]) for row in records if row.get("industry")})})
    return {"generated_at": datetime.now(timezone.utc).isoformat(), "items": items, "new_roles": list(new_roles.values()),
            "counts": dict(Counter(item["decision"] for item in items))}


def apply(database_url: str, plan: dict[str, Any]) -> None:
    engine = create_engine(database_url, pool_pre_ping=True)
    items = list(plan["items"])
    with engine.begin() as connection:
        out_of_scope_role_id = "role_out_of_scope"
        connection.execute(text(
            "INSERT INTO core.roles (role_id,name,normalized_name,definition,status,industries,metadata) "
            "VALUES (:id,'非目标岗位','非目标岗位','不属于当前新一代信息技术岗位分类范围，或岗位语义不足以形成独立标准岗位。','draft',ARRAY[]::text[],CAST(:metadata AS jsonb)) "
            "ON CONFLICT (role_id) DO NOTHING"
        ), {"id": out_of_scope_role_id, "metadata": json.dumps({"system_role": True, "selectable": False}, ensure_ascii=False)})
        for role in plan["new_roles"]:
            related = [item for item in items if item["target_role_id"] == role["role_id"]]
            industries = sorted({industry for item in related for industry in item["industries"]})
            connection.execute(text(
                "INSERT INTO core.roles (role_id,name,normalized_name,definition,status,industries,metadata) "
                "VALUES (:id,:name,:normalized,:definition,'published',:industries,CAST(:metadata AS jsonb)) ON CONFLICT (role_id) DO NOTHING"
            ), {"id": role["role_id"], "name": role["name"], "normalized": role["normalized_name"],
                "definition": f"基于JD岗位语义重新分类形成的标准岗位：{role['name']}。", "industries": industries,
                "metadata": json.dumps({"bootstrap_source": "codex_local_semantic_classification", "cluster_count": len(related),
                                         "record_count": sum(len(item["record_ids"]) for item in related)}, ensure_ascii=False)})
        for item in items:
            if item["decision"] == "exclude":
                for record_id in item["record_ids"]:
                    connection.execute(text(
                        "DELETE FROM core.jd_role_assignments WHERE record_id=:record_id AND taxonomy_version=:version AND audit_status='rejected'"
                    ), {"record_id": record_id, "version": TAXONOMY_VERSION})
                    connection.execute(text(
                        "INSERT INTO core.jd_role_assignments (assignment_id,record_id,role_id,assignment_type,raw_title,normalized_title,confidence,assignment_method,audit_status,rationale,taxonomy_version,metadata) "
                        "SELECT :id,:record_id,:role_id,'primary',job_title,:normalized,1.0,'manual','rejected',:rationale,:version,CAST(:metadata AS jsonb) "
                        "FROM core.normalized_jds WHERE record_id=:record_id ON CONFLICT (record_id,role_id,taxonomy_version) DO UPDATE SET audit_status='rejected',rationale=EXCLUDED.rationale,updated_at=now()"
                    ), {"id": _id("assign", record_id, out_of_scope_role_id, TAXONOMY_VERSION), "record_id": record_id,
                        "role_id": out_of_scope_role_id, "normalized": item["cluster_key"],
                        "rationale": f"Codex本地语义归类：{item['title']} 不属于当前技术岗位分类或语义不足",
                        "version": TAXONOMY_VERSION,
                        "metadata": json.dumps({"codex_local_semantic_classification": True, "excluded": True}, ensure_ascii=False)})
                continue
            role_id = str(item["target_role_id"])
            for record_id in item["record_ids"]:
                connection.execute(text("DELETE FROM core.jd_role_assignments WHERE record_id=:record_id AND taxonomy_version=:version AND audit_status='rejected'"),
                                   {"record_id": record_id, "version": TAXONOMY_VERSION})
                connection.execute(text(
                    "INSERT INTO core.jd_role_assignments (assignment_id,record_id,role_id,assignment_type,raw_title,normalized_title,confidence,assignment_method,audit_status,rationale,taxonomy_version,metadata) "
                    "SELECT :id,:record_id,:role_id,'primary',job_title,:normalized,0.9,'manual','approved',:rationale,:version,CAST(:metadata AS jsonb) "
                    "FROM core.normalized_jds WHERE record_id=:record_id ON CONFLICT (record_id,role_id,taxonomy_version) DO UPDATE SET audit_status='approved',updated_at=now()"
                ), {"id": _id("assign", record_id, role_id, TAXONOMY_VERSION), "record_id": record_id, "role_id": role_id,
                    "normalized": item["cluster_key"], "rationale": f"Codex本地语义归类：{item['title']} → {item['canonical_name']}", "version": TAXONOMY_VERSION,
                    "metadata": json.dumps({"codex_local_semantic_classification": True}, ensure_ascii=False)})
            for alias in item.get("title_variants", [item["title"]]):
                normalized_alias = normalize_role_title(alias)
                connection.execute(text(
                    "INSERT INTO core.role_aliases (alias_id,role_id,alias,normalized_alias,source,confidence,status,taxonomy_version) "
                    "VALUES (:id,:role_id,:alias,:normalized,'expert',0.9,'active',:version) ON CONFLICT (role_id,normalized_alias,taxonomy_version) DO UPDATE SET status='active',updated_at=now()"
                ), {"id": _id("alias", role_id, normalized_alias, TAXONOMY_VERSION), "role_id": role_id, "alias": alias, "normalized": normalized_alias, "version": TAXONOMY_VERSION})
        processed = [record_id for item in items for record_id in item["record_ids"]]
        if processed:
            connection.execute(text("UPDATE core.normalized_jds SET raw_payload=raw_payload-'role_normalization_hold'-'role_normalization_hold_reason',updated_at=now() WHERE record_id=ANY(:ids)"), {"ids": processed})


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    load_env()
    database_url = os.environ["GOVERNANCE_STORAGE_DATABASE_URL"]
    plan = build_plan(database_url)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"counts": plan["counts"], "new_roles": len(plan["new_roles"]), "output": str(args.output)}, ensure_ascii=False))
    if args.execute:
        apply(database_url, plan)
        print("applied")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
