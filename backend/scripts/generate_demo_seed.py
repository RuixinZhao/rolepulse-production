"""Generate deterministic, reviewable demo data for the three talent modules."""

from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SEED_DIR = ROOT / "data" / "seed"

CATEGORIES: dict[str, list[str]] = {
    "软件工程": ["Python", "C++", "Java", "TypeScript", "Go", "Rust", "SQL", "Linux Shell", "Git", "数据结构与算法", "面向对象设计", "并发编程", "网络编程", "性能优化", "软件测试"],
    "机器学习": ["PyTorch", "TensorFlow", "scikit-learn", "机器学习基础", "深度学习", "特征工程", "模型训练管线", "超参数调优", "模型部署", "模型可解释性", "时间序列", "强化学习", "图神经网络", "联邦学习", "AutoML"],
    "大模型应用": ["Transformer", "Prompt 工程", "RAG", "向量数据库", "文本向量化", "检索重排序", "大模型微调", "LoRA", "模型量化", "Agent 编排", "Tool Calling", "LangGraph", "大模型评测", "大模型安全护栏", "多模态大模型"],
    "数据工程": ["Pandas", "Apache Spark", "Apache Flink", "Kafka", "Airflow", "dbt", "ETL", "数据仓库", "湖仓一体", "数据质量评估", "数据治理", "CDC", "实时数据管道", "特征平台", "元数据管理"],
    "云原生": ["Docker", "Kubernetes", "CI/CD", "可观测性", "分布式追踪", "微服务", "REST API", "gRPC", "云平台", "基础设施即代码", "Service Mesh", "Serverless", "密钥管理", "高可用设计", "FinOps"],
    "机器人系统": ["ROS2 通信机制", "TF 坐标系统", "Gazebo 仿真", "运动规划", "SLAM", "传感器融合", "机器人控制", "机器人标定", "Nav2", "嵌入式开发", "实时系统", "点云处理", "机器人数据采集", "仿真数据清洗", "机器人任务评测"],
    "计算机视觉": ["OpenCV", "目标检测", "图像分割", "目标跟踪", "姿态估计", "图像增强", "OCR", "视觉语言模型", "三维视觉", "NeRF", "扩散模型", "相机标定", "图像数据标注", "视觉模型评测", "边缘视觉推理"],
    "网络安全": ["网络安全", "应用安全", "渗透测试", "威胁建模", "SIEM", "漏洞管理", "身份与访问管理", "零信任", "密码学", "软件供应链安全", "云安全", "隐私计算", "安全事件响应", "安全合规", "数据脱敏"],
    "技术产品": ["需求分析", "敏捷开发", "产品指标设计", "A/B 测试", "用户研究", "技术文档", "干系人管理", "产品路线图", "风险管理", "成本管理", "商业分析", "项目管理", "跨团队协作", "创新管理", "AI 伦理"],
    "模型评测": ["测试用例设计", "单元测试", "API 测试", "端到端测试", "性能测试", "模型效果评测", "评测集设计", "数据标注规范", "在线实验", "模型漂移监控", "评测可观测性", "Prompt 测试", "模型红队", "指标体系", "错误案例分析"],
    "数据科学": ["统计学", "NumPy", "数据可视化", "BI 分析", "因果推断", "实验设计", "运筹优化", "图数据分析", "自然语言处理", "推荐系统", "预测建模", "地理空间分析", "用户行为分析", "分析报告", "决策支持"],
    "具身智能": ["VLA 数据闭环", "模仿学习", "机器人强化学习", "遥操作采集", "轨迹数据治理", "具身数据集", "任务规划", "Sim2Real", "世界模型", "多模态动作生成", "行为克隆", "具身数据飞轮", "机器人基础模型", "具身安全", "具身智能基准测试"],
}

ALIASES = {
    "PyTorch": ["torch"], "Kubernetes": ["k8s"], "Prompt 工程": ["提示词工程"],
    "RAG": ["检索增强生成"], "向量数据库": ["Vector DB"], "Agent 编排": ["智能体编排"],
    "Tool Calling": ["工具调用", "Function Calling"], "ROS2 通信机制": ["ROS2", "ROS 2"],
    "TF 坐标系统": ["TF2"], "VLA 数据闭环": ["VLA"], "Apache Spark": ["Spark"],
    "Apache Flink": ["Flink"], "可观测性": ["Observability"], "持续集成与交付": ["CI/CD"],
    "视觉语言模型": ["VLM"], "大模型评测": ["LLM Eval"], "模型红队": ["AI Red Team"],
}

JOB_BLUEPRINTS = [
    ("role_001", "具身智能数据工程师", "智能制造", ["Python", "Pandas", "ROS2 通信机制", "机器人数据采集", "仿真数据清洗", "VLA 数据闭环", "轨迹数据治理", "机器人任务评测"]),
    ("role_002", "AI Agent 编排工程师", "人工智能", ["Python", "Prompt 工程", "RAG", "Agent 编排", "Tool Calling", "LangGraph", "REST API", "大模型安全护栏"]),
    ("role_003", "模型评测运营工程师", "人工智能", ["Python", "大模型评测", "评测集设计", "数据标注规范", "Prompt 测试", "指标体系", "错误案例分析", "评测可观测性"]),
    ("role_004", "大模型应用工程师", "人工智能", ["Python", "Transformer", "RAG", "向量数据库", "检索重排序", "大模型微调", "Docker", "模型部署"]),
    ("role_005", "机器人算法工程师", "智能制造", ["C++", "Python", "ROS2 通信机制", "运动规划", "SLAM", "传感器融合", "机器人控制", "Gazebo 仿真"]),
    ("role_006", "实时数据平台工程师", "数字经济", ["Java", "SQL", "Apache Flink", "Kafka", "实时数据管道", "数据质量评估", "Kubernetes", "可观测性"]),
    ("role_007", "多模态算法工程师", "人工智能", ["Python", "PyTorch", "视觉语言模型", "多模态大模型", "模型训练管线", "图像数据标注", "视觉模型评测", "模型部署"]),
    ("role_008", "AI 安全评测工程师", "网络安全", ["Python", "大模型安全护栏", "模型红队", "威胁建模", "数据脱敏", "评测集设计", "错误案例分析", "AI 伦理"]),
    ("role_009", "云原生平台工程师", "云计算", ["Go", "Linux Shell", "Docker", "Kubernetes", "CI/CD", "基础设施即代码", "Service Mesh", "高可用设计"]),
    ("role_010", "机器学习平台工程师", "人工智能", ["Python", "PyTorch", "特征平台", "模型训练管线", "模型部署", "Kubernetes", "可观测性", "模型漂移监控"]),
    ("role_011", "数据治理工程师", "数字经济", ["SQL", "Python", "ETL", "数据仓库", "数据质量评估", "数据治理", "元数据管理", "数据脱敏"]),
    ("role_012", "智能产品经理", "人工智能", ["需求分析", "产品指标设计", "用户研究", "Prompt 工程", "大模型评测", "产品路线图", "风险管理", "AI 伦理"]),
]


def dump(name: str, value: object) -> None:
    SEED_DIR.mkdir(parents=True, exist_ok=True)
    (SEED_DIR / name).write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def main() -> None:
    skills = []
    skill_ids: dict[str, str] = {}
    for index, (category, names) in enumerate(CATEGORIES.items()):
        for offset, name in enumerate(names):
            skill_id = f"skill_{index * 15 + offset + 1:03d}"
            skill_ids[name] = skill_id
            skills.append({
                "id": skill_id, "name": name, "aliases": ALIASES.get(name, []),
                "category": category, "difficulty": min(5, 1 + offset // 3),
                "estimated_hours": 8 + offset * 3, "source_type": "demo_curated",
                "source_note": "竞赛演示技能词典，需在生产使用前由领域专家复核。",
                "version": "2026.1", "verified_at": "2026-07-30T00:00:00+08:00",
            })

    aliases = [
        {"alias": alias, "skill_id": skill["id"], "canonical_name": skill["name"]}
        for skill in skills for alias in skill["aliases"]
    ]
    relations = []
    for category_index, names in enumerate(CATEGORIES.values()):
        for offset in range(len(names) - 1):
            relations.append({
                "id": f"rel_pre_{category_index:02d}_{offset:02d}",
                "source_skill_id": skill_ids[names[offset]],
                "target_skill_id": skill_ids[names[offset + 1]],
                "relation_type": "prerequisite", "weight": 1.0,
            })
    for index in range(0, 36, 3):
        relations.append({
            "id": f"rel_transfer_{index:03d}",
            "source_skill_id": skills[index]["id"],
            "target_skill_id": skills[index + 60]["id"],
            "relation_type": "transfer", "weight": 0.65,
        })

    jobs = []
    for job_id, name, industry, names in JOB_BLUEPRINTS:
        current = []
        previous = []
        for index, skill_name in enumerate(names):
            item = {
                "skill_id": skill_ids[skill_name], "name": skill_name,
                "requirement": "required" if index < 5 else "optional",
                "level_required": "advanced" if index < 2 else "intermediate",
                "importance": round(0.92 - index * 0.06, 2), "hard_gate": index < 2,
            }
            current.append(item)
            if index < 6:
                previous.append({**item, "importance": max(0.4, round(item["importance"] - 0.08, 2))})
        jobs.append({
            "id": job_id, "name": name, "industry": industry,
            "description": f"面向{industry}场景的{name}，强调可验证项目证据与持续学习能力。",
            "source_type": "demo_curated",
            "versions": [
                {"id": f"{job_id}_v1", "version": "2025.1", "target_level": "mid", "requirements": previous},
                {"id": f"{job_id}_v2", "version": "2026.1", "target_level": "mid", "requirements": current},
            ],
        })

    resources = []
    for index, skill in enumerate(skills[:36]):
        resources.append({
            "id": f"resource_{index + 1:03d}", "skill_id": skill["id"],
            "title": f"{skill['name']} 官方资料与实践", "provider": "官方文档/开放课程",
            "resource_type": "course", "url": None,
            "estimated_hours": skill["estimated_hours"], "cost_level": "free",
            "difficulty": ["low", "medium", "high"][min(2, skill["difficulty"] - 1)],
            "project_template": f"完成一个使用{skill['name']}解决真实问题的可运行项目，并提交说明与测试结果。",
        })

    projects = [
        {"id": f"project_{index + 1:03d}", "skill_id": skill["id"],
         "title": f"{skill['name']}能力验证项目",
         "deliverable": "源代码、README、测试结果和关键设计说明",
         "evidence_strength": 0.8}
        for index, skill in enumerate(skills[:24])
    ]

    dump("skills.json", skills)
    dump("skill_aliases.json", aliases)
    dump("skill_relations.json", relations)
    dump("jobs.json", jobs)
    dump("learning_resources.json", resources)
    dump("learning_projects.json", projects)
    print(f"Generated {len(skills)} skills, {len(jobs)} jobs and {len(relations)} relations in {SEED_DIR}")


if __name__ == "__main__":
    main()
