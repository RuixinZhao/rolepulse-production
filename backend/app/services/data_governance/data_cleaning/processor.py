import hashlib
import html
import re
from collections.abc import Callable
from typing import Any

from app.services.data_governance.data_cleaning.company import CompanyNormalizer
from app.services.data_governance.data_cleaning.location import LocationNormalizer
from app.services.data_governance.data_cleaning.requirements import RequirementNormalizer
from app.services.data_governance.data_cleaning.salary import SalaryNormalizer


SKILL_ALIASES: dict[str, str] = {
    "large language model": "LLM",
    "llm": "LLM",
    "大语言模型": "LLM",
    "大模型": "LLM",
    "rag": "RAG",
    "agent": "Agent",
    "ai agent": "Agent",
    "tool use": "Tool Use",
    "memory": "Memory",
    "python": "Python",
    "pytorch": "PyTorch",
    "tensorflow": "TensorFlow",
    "spark": "Spark",
    "flink": "Flink",
    "hadoop": "Hadoop",
    "kubernetes": "Kubernetes",
    "k8s": "Kubernetes",
    "cuda": "CUDA",
    "triton": "Triton",
    "vllm": "vLLM",
    "deeplearning": "Deep Learning",
    "deep learning": "Deep Learning",
    "机器学习": "Machine Learning",
    "深度学习": "Deep Learning",
    "知识图谱": "Knowledge Graph",
    "物联网": "IoT",
    "iot": "IoT",
    "边缘计算": "Edge Computing",
    "数据标注": "Data Annotation",
    "人工智能标注": "Data Annotation",
    "ai标注": "Data Annotation",
    "标注师": "Data Annotation",
    "文本标注": "Text Annotation",
    "图片标注": "Image Annotation",
    "图像标注": "Image Annotation",
    "语音标注": "Speech Annotation",
    "视频标注": "Video Annotation",
    "图像分割": "Image Segmentation",
    "图片分割": "Image Segmentation",
    "2d": "2D Annotation",
    "3d": "3D Annotation",
    "4d": "4D Annotation",
    "雷达频谱图": "Radar Data Analysis",
    "数据处理": "Data Processing",
    "ai短剧剪辑": "AI Video Editing",
    "短剧剪辑": "Video Editing",
    "短视频剪辑": "Video Editing",
    "剪辑": "Video Editing",
    "剪映": "Jianying",
    "pr": "Premiere Pro",
    "premiere": "Premiere Pro",
    "premiere pro": "Premiere Pro",
    "ai 剪辑": "AI Video Editing",
    "ai剪辑": "AI Video Editing",
    "ai 绘图": "AI Image Generation",
    "ai绘图": "AI Image Generation",
    "ai 配音": "AI Voiceover",
    "ai配音": "AI Voiceover",
    "自动配音": "AI Voiceover",
    "字幕生成": "Subtitle Generation",
    "素材筛选": "Asset Selection",
    "画面修复": "Video Restoration",
    "色调": "Color Grading",
    "滤镜": "Color Grading",
    "转场": "Video Transition",
    "水印": "Video Post-processing",
    "杂音": "Audio Cleanup",
    "成片": "Video Production",
    # 通用编程语言与前后端技术
    "java": "Java",
    "c++": "C++",
    "c#": "C#",
    "golang": "Go",
    "go": "Go",
    "go语言": "Go",
    "javascript": "JavaScript",
    "typescript": "TypeScript",
    "node.js": "Node.js",
    "nodejs": "Node.js",
    "html": "HTML",
    "html5": "HTML5",
    "css": "CSS",
    "css3": "CSS3",
    "vue": "Vue",
    "vue.js": "Vue",
    "react": "React",
    "react.js": "React",
    "angular": "Angular",
    "jquery": "jQuery",
    "spring": "Spring",
    "spring boot": "Spring Boot",
    "spring cloud": "Spring Cloud",
    "mybatis": "MyBatis",
    "django": "Django",
    "flask": "Flask",
    "fastapi": "FastAPI",
    ".net": ".NET",
    "php": "PHP",
    "laravel": "Laravel",
    # 数据库、数据工程与云原生
    "sql": "SQL",
    "mysql": "MySQL",
    "postgresql": "PostgreSQL",
    "postgres": "PostgreSQL",
    "oracle": "Oracle",
    "sql server": "SQL Server",
    "mongodb": "MongoDB",
    "redis": "Redis",
    "elasticsearch": "Elasticsearch",
    "clickhouse": "ClickHouse",
    "hive": "Hive",
    "kafka": "Kafka",
    "airflow": "Airflow",
    "etl": "ETL",
    "数据仓库": "Data Warehouse",
    "数据建模": "Data Modeling",
    "数据治理": "Data Governance",
    "数据分析": "Data Analysis",
    "bi": "BI",
    "business intelligence": "BI",
    "数据挖掘": "数据挖掘",
    "data mining": "数据挖掘",
    # 业务核心评测中常见、但旧词典缺失的中文技能概念
    "算法": "算法",
    "数据结构": "数据结构",
    "模型训练": "模型训练",
    "模型推理": "模型推理",
    "风控": "风控",
    "高并发": "高并发",
    "分布式系统": "分布式系统",
    "微服务": "微服务",
    "可观测性": "可观测性",
    "多模态": "多模态",
    "容灾": "容灾",
    "机器人": "机器人",
    "支付": "支付",
    "运营": "运营",
    "数据中心": "数据中心",
    "预训练": "预训练",
    "推荐系统": "推荐系统",
    "混沌工程": "混沌工程",
    "供应链": "供应链",
    "产品规划": "产品规划",
    "product planning": "产品规划",
    "数据可视化": "Data Visualization",
    "tableau": "Tableau",
    "power bi": "Power BI",
    "excel": "Excel",
    "docker": "Docker",
    "linux": "Linux",
    "unix": "Unix",
    "nginx": "Nginx",
    "git": "Git",
    "jenkins": "Jenkins",
    "ci/cd": "CI/CD",
    "devops": "DevOps",
    "ansible": "Ansible",
    "terraform": "Terraform",
    "prometheus": "Prometheus",
    "grafana": "Grafana",
    "aws": "AWS",
    "azure": "Azure",
    # 移动端、游戏与图形图像
    "android": "Android",
    "kotlin": "Kotlin",
    "ios": "iOS",
    "swift": "Swift",
    "objective-c": "Objective-C",
    "unity": "Unity",
    "unity3d": "Unity",
    "unreal engine": "Unreal Engine",
    "ue4": "Unreal Engine",
    "ue5": "Unreal Engine",
    "opengl": "OpenGL",
    "opencv": "OpenCV",
    "计算机视觉": "计算机视觉",
    "cv": "计算机视觉",
    "自然语言处理": "自然语言处理",
    "nlp": "自然语言处理",
    "natural language processing": "自然语言处理",
    "aigc": "AIGC",
    "语音识别": "Speech Recognition",
    "推荐系统": "Recommendation System",
    "强化学习": "Reinforcement Learning",
    "slam": "SLAM",
    "游戏开发": "游戏开发",
    "game development": "游戏开发",
    # UI、交互、视觉与音视频设计工具
    "figma": "Figma",
    "sketch": "Sketch",
    "photoshop": "Photoshop",
    "adobe photoshop": "Photoshop",
    "illustrator": "Illustrator",
    "adobe illustrator": "Illustrator",
    "after effects": "After Effects",
    "aftereffects": "After Effects",
    "axure": "Axure",
    "principle": "Principle",
    "invision": "InVision",
    "zeplin": "Zeplin",
    "dreamweaver": "Dreamweaver",
    "coreldraw": "CorelDRAW",
    "corel draw": "CorelDRAW",
    "flash": "Adobe Flash",
    "maya": "Maya",
    "3ds max": "3ds Max",
    "cinema 4d": "Cinema 4D",
    "c4d": "Cinema 4D",
    "blender": "Blender",
    "界面设计": "UI Design",
    "交互设计": "Interaction Design",
    "用户体验": "User Experience",
    "原型设计": "Prototyping",
    "视觉设计": "Visual Design",
    "平面设计": "Graphic Design",
    "网页设计": "Web Design",
    "动效设计": "Motion Design",
    "用户研究": "User Research",
    "可用性测试": "Usability Testing",
    "a/b测试": "A/B Testing",
    "ab测试": "A/B Testing",
    # 产品、项目与测试质量
    "需求分析": "Requirements Analysis",
    "竞品分析": "Competitive Analysis",
    "市场调研": "Market Research",
    "产品规划": "产品规划",
    "产品设计": "Product Design",
    "产品运营": "Product Operations",
    "项目管理": "Project Management",
    "敏捷开发": "Agile",
    "scrum": "Scrum",
    "jira": "Jira",
    "接口测试": "API Testing",
    "自动化测试": "Test Automation",
    "性能测试": "Performance Testing",
    "压力测试": "压力测试",
    "load testing": "压力测试",
    "测试开发": "测试开发",
    "test development": "测试开发",
    "安全测试": "安全测试",
    "security testing": "安全测试",
    "硬件测试": "硬件测试",
    "hardware testing": "硬件测试",
    "云计算": "云计算",
    "cloud computing": "云计算",
    "单元测试": "Unit Testing",
    "集成测试": "Integration Testing",
    "selenium": "Selenium",
    "pytest": "pytest",
    "jmeter": "JMeter",
    "postman": "Postman",
    # 安全、网络、嵌入式与硬件
    "网络安全": "Cybersecurity",
    "信息安全": "Information Security",
    "数据安全": "Data Security",
    "渗透测试": "Penetration Testing",
    "漏洞挖掘": "Vulnerability Research",
    "密码学": "Cryptography",
    "tcp/ip": "TCP/IP",
    "网络协议": "Network Protocols",
    "嵌入式": "Embedded Systems",
    "单片机": "MCU",
    "arm": "ARM",
    "stm32": "STM32",
    "fpga": "FPGA",
    "verilog": "Verilog",
    "vhdl": "VHDL",
    "pcb": "PCB",
    "pcb design": "PCB",
    "soc": "SoC",
    "altium designer": "Altium Designer",
    "cadence": "Cadence",
    "matlab": "MATLAB",
    "simulink": "Simulink",
    # 工业设计、机械、电子与地理信息专业工具
    "cad": "CAD",
    "autocad": "AutoCAD",
    "solidworks": "SolidWorks",
    "solid works": "SolidWorks",
    "catia": "CATIA",
    "pro/e": "Pro/ENGINEER",
    "proe": "Pro/ENGINEER",
    "pro engineer": "Pro/ENGINEER",
    "creo": "Creo",
    "ug": "Siemens NX",
    "ug nx": "Siemens NX",
    "siemens nx": "Siemens NX",
    "mastercam": "Mastercam",
    "ansys": "ANSYS",
    "abaqus": "Abaqus",
    "adams": "MSC Adams",
    "labview": "LabVIEW",
    "multisim": "Multisim",
    "proteus": "Proteus",
    "protel": "Protel",
    "powerpcb": "PowerPCB",
    "pads": "PADS",
    "orcad": "OrCAD",
    "keil": "Keil",
    "iar": "IAR Embedded Workbench",
    "arcgis": "ArcGIS",
    "mapgis": "MapGIS",
    "qgis": "QGIS",
    "supermap": "SuperMap",
    "envi": "ENVI",
    "erdas": "ERDAS IMAGINE",
}

SOFT_SKILL_PHRASES = {
    "沟通能力",
    "责任心",
    "抗压能力",
    "团队合作",
    "学习能力",
    "执行力",
    "完成领导安排",
}

TEMPLATE_PHRASES = {
    "具备良好的沟通能力",
    "具备较强的责任心",
    "完成领导交办的其他工作",
    "有团队合作精神",
    "具备良好的学习能力",
}


class JdCleaningProcessor:
    """4.1.2 数据清洗：字段归一、文本清洗、模板/软性描述识别。"""

    def __init__(
        self,
        new_id: Callable[[str], str],
        now: Callable[[], str],
    ) -> None:
        self._new_id = new_id
        self._now = now
        self.company_normalizer = CompanyNormalizer()
        self.location_normalizer = LocationNormalizer()
        self.salary_normalizer = SalaryNormalizer()
        self.requirement_normalizer = RequirementNormalizer()

    def normalize_record(self, raw: dict[str, Any], dataset_id: str, index: int) -> dict[str, Any]:
        raw_text = self._pick(
            raw,
            "raw_text",
            "jd_text",
            "description",
            "job_description",
            "岗位描述",
            "职位描述",
            "原始文本",
        )
        responsibilities = self._list_value(
            self._pick(raw, "responsibilities", "岗位职责", "职责")
        )
        requirements = self._list_value(
            self._pick(raw, "requirements", "任职要求", "岗位要求", "要求")
        )
        if not raw_text:
            raw_text = "\n".join(responsibilities + requirements)
        raw_text = str(raw_text or "")
        if not responsibilities or not requirements:
            inferred_responsibilities, inferred_requirements = self._split_jd_sections(raw_text)
            responsibilities = responsibilities or inferred_responsibilities
            requirements = requirements or inferred_requirements
        else:
            # LLM output can omit optional/bonus requirements. Deterministically merge
            # requirement-section lines while keeping the model's semantic splitting.
            _, inferred_requirements = self._split_jd_sections(raw_text)
            requirements = self._merge_text_items(requirements, inferred_requirements)
        requirements = [item for item in requirements if self._is_candidate_requirement(item)]

        company_name = self._pick(raw, "company_name", "company", "企业名称") or ""
        location = self._pick(raw, "city", "location", "城市") or ""
        salary = self._pick(raw, "salary", "薪资") or ""
        education = self._pick(raw, "education", "学历") or ""
        experience = self._pick(raw, "experience", "经验", "工作年限") or ""
        normalized_text = self.normalize_text(raw_text)
        company_info = self.company_normalizer.normalize(str(company_name))
        is_manual_upload = str(raw.get("normalization_input") or "").strip() == "manual_upload"
        location_info = self.location_normalizer.normalize(str(location))
        salary_info = self.salary_normalizer.normalize(str(salary))
        requirement_info = self.requirement_normalizer.normalize(
            str(education), str(experience), raw_text
        )
        abnormal_reasons = self.abnormal_text_reasons(raw_text, normalized_text)
        skills = self._list_value(self._pick(raw, "skills", "extracted_skills", "技能"))
        title_text = str(self._pick(raw, "normalized_title", "job_title", "title", "岗位名称") or "")
        explicit_skills = self.normalize_skills(skills)
        contextual_skills = self.extract_skills(
            f"{title_text}\n{raw_text}"
        )
        skills = sorted(set(explicit_skills) | set(contextual_skills))

        published_at = self._pick(raw, "published_at", "发布时间", "发布日期")
        crawled_at = self._pick(raw, "crawled_at", "采集时间") or self._now()
        record_id = self._new_id("doc")
        return {
            "id": record_id,
            "record_id": record_id,
            "dataset_id": dataset_id,
            "source_name": self._pick(raw, "source_name", "source_platform", "来源平台")
            or "upload",
            "source_domain": self._domain(
                self._pick(raw, "source_domain", "source_url", "原始链接")
            ),
            "source_url": self._pick(raw, "source_url", "url", "原始链接") or "",
            "company_name": company_name,
            # Curated manual-upload metadata is authoritative. Do not shorten a supplied
            # brand (e.g. 商汤科技 -> 商汤), because that loses evaluation and audit identity.
            "normalized_company_name": str(company_name).strip() if is_manual_upload else company_info.normalized_name,
            "company_group": company_info.company_group,
            "company_normalization_method": company_info.method,
            "company_normalization_confidence": company_info.confidence,
            "job_id": self._pick(raw, "job_id", "position_id", "岗位ID") or f"row_{index}",
            "job_title": self._pick(raw, "job_title", "title", "岗位名称", "职位名称") or "",
            "normalized_title": self.normalize_title(
                self._pick(raw, "normalized_title", "job_title", "title", "岗位名称") or ""
            ),
            "recruitment_type": self._pick(raw, "recruitment_type", "招聘类型") or "",
            "city": location,
            **location_info,
            "salary": salary,
            "salary_min": salary_info.salary_min,
            "salary_max": salary_info.salary_max,
            "salary_period": salary_info.period,
            "salary_is_negotiable": salary_info.is_negotiable,
            "normalized_salary": salary_info.label,
            "salary_confidence": salary_info.confidence,
            "industry": self._pick(raw, "industry", "行业") or "",
            "job_category": self._pick(raw, "job_category", "岗位类别") or "",
            "domain": self._pick(raw, "domain", "技术领域") or "",
            "published_at": published_at,
            "crawled_at": crawled_at,
            "date_confidence": "high" if published_at else "low",
            "responsibilities": responsibilities,
            "requirements": requirements,
            "education": education,
            "experience": experience,
            "normalized_education": requirement_info.education,
            "experience_min_years": requirement_info.experience_min_years,
            "experience_max_years": requirement_info.experience_max_years,
            "experience_label": requirement_info.experience_label,
            "requirement_normalization_confidence": requirement_info.confidence,
            "skills": skills,
            "raw_text": raw_text,
            "normalized_text": normalized_text,
            "raw_hash": self.hash_text(raw_text),
            "normalized_hash": self.hash_text(normalized_text),
            "content_hash": self.hash_text(normalized_text),
            "invalid_char_count": self.invalid_char_count(raw_text),
            "abnormal_text_reasons": abnormal_reasons,
            "template_score": self.template_score(normalized_text),
            "soft_noise_count": self.soft_noise_count(raw_text),
            "compliance_status": self._pick(raw, "compliance_status", "合规状态")
            or "manual_review_required",
            "cleaning_status": "valid",
            "duplicate_group_id": None,
            "discard_reason": None,
            "quality_score": 0,
            "created_at": self._now(),
            "updated_at": self._now(),
        }

    def mark_invalid(self, records: list[dict[str, Any]]) -> None:
        for record in records:
            severe_reasons = {"empty_content", "too_many_replacement_chars"}
            if severe_reasons & set(record.get("abnormal_text_reasons", [])):
                record["cleaning_status"] = "invalid_format"
            if not record["raw_text"].strip() and not record["job_title"].strip():
                record["cleaning_status"] = "invalid_format"

    def apply_cleaning_rules(self, record: dict[str, Any]) -> None:
        if record["cleaning_status"] != "valid":
            return
        if record["template_score"] >= 0.75:
            record["cleaning_status"] = "template_jd"

    def template_score(self, normalized_text: str) -> float:
        if not normalized_text:
            return 1.0
        phrase_hits = sum(1 for phrase in TEMPLATE_PHRASES if phrase in normalized_text)
        boilerplate_ratio = min(1.0, phrase_hits / 3)
        skill_density = min(1.0, len(self.extract_skills(normalized_text)) / 5)
        low_skill_density = 1 - skill_density
        short_text_penalty = 0.4 if len(normalized_text) < 80 else 0
        return round(0.45 * boilerplate_ratio + 0.35 * low_skill_density + short_text_penalty, 4)

    def soft_noise_count(self, text: str) -> int:
        return sum(1 for phrase in SOFT_SKILL_PHRASES if phrase in text)

    def abnormal_text_reasons(self, raw_text: str, normalized_text: str) -> list[str]:
        reasons = []
        if not raw_text.strip():
            reasons.append("empty_content")
        if raw_text.count("\ufffd") >= 3:
            reasons.append("too_many_replacement_chars")
        if normalized_text and len(re.findall(r"[^\w\s\u4e00-\u9fa5.,;:!?()/-]", normalized_text)) > 50:
            reasons.append("too_many_symbols")
        if 0 < len(normalized_text) < 30:
            reasons.append("too_short")
        if self.template_score(normalized_text) >= 0.75:
            reasons.append("template_like")
        if self.soft_noise_count(raw_text) >= 3:
            reasons.append("soft_skill_heavy")
        return reasons

    def invalid_char_count(self, text: str) -> int:
        return sum(
            1
            for char in text
            if char == "\ufffd" or (ord(char) < 32 and char not in "\n\r\t")
        )

    def extract_skills(self, text: str) -> list[str]:
        lowered = text.lower()
        skills = []
        for alias, canonical in SKILL_ALIASES.items():
            normalized_alias = alias.lower()
            if self._contains_skill_alias(lowered, normalized_alias):
                skills.append(canonical)
        return sorted(set(skills))

    @staticmethod
    def _contains_skill_alias(lowered_text: str, alias: str) -> bool:
        # Latin abbreviations and short technology names need token boundaries:
        # e.g. "pr" must not match "product", and "git" must not match "digital".
        if re.fullmatch(r"[a-z0-9][a-z0-9 .+#/_-]*", alias):
            pattern = rf"(?<![a-z0-9]){re.escape(alias)}(?![a-z0-9])"
            return re.search(pattern, lowered_text) is not None
        return alias in lowered_text

    def normalize_skills(self, skills: list[str]) -> list[str]:
        normalized = []
        for skill in skills:
            key = skill.strip().lower()
            if key in {phrase.lower() for phrase in SOFT_SKILL_PHRASES}:
                continue
            normalized.append(SKILL_ALIASES.get(key, skill.strip()))
        return sorted({skill for skill in normalized if skill})

    def _merge_text_items(self, primary: list[str], additions: list[str]) -> list[str]:
        merged = [item.strip() for item in primary if item.strip()]
        normalized = {self._text_item_key(item) for item in merged}
        for item in additions:
            value = item.strip()
            key = self._text_item_key(value)
            if len(key) < 4 or key in normalized:
                continue
            if any(key in existing or existing in key for existing in normalized if len(existing) >= 8):
                continue
            merged.append(value)
            normalized.add(key)
        return merged[:30]

    @staticmethod
    def _text_item_key(value: str) -> str:
        return re.sub(r"[^\w+#]+", "", value.casefold())

    @staticmethod
    def _is_candidate_requirement(value: str) -> bool:
        text = str(value or "").strip()
        if not text:
            return False
        noise = re.compile(
            r"(?:个人信息|隐私|知情同意|刑事定罪|工会成员|种族|宗教|医疗健康|司法管辖|"
            r"ICP备|公网安备|版权所有|copyright|&copy;|cookie|职位申请知情同意书|"
            r"jobIntentions|jobRank|locationIds|departmentIds|campusSiteIds|storeIds|"
            r"cityId|provinceName|countryDescription|publishedAt|pipelineId|postRequestResult|"
            r"recommendAccessTimes|recommendShareTimes|recommendationBonus|multiLocale|orgId)",
            re.I,
        )
        if noise.search(text):
            return False
        if re.fullmatch(r"[\[\]{}(),:\"'\d\s._/-]+", text):
            return False
        if re.match(r'^\s*"?[A-Za-z][A-Za-z0-9_]*"?\s*:', text):
            return False
        if text.rstrip("：:") in {
            "岗位职责", "职位职责", "工作职责", "任职要求", "岗位要求",
            "职位要求", "基本素质", "技能要求", "知识要求", "加分项",
        }:
            return False
        cues = re.compile(
            r"(?:要求|具备|具有|熟悉|熟练|掌握|精通|了解|能够|能力|经验|学历|本科|硕士|博士|大专|"
            r"专业|院校|毕业|应届|年龄|户籍|党员|性别|身高|驾照|出差|优先|加分|证书|认证|语言|英语|"
            r"年限|年以上|责任心|沟通|协作|学习|抗压|热爱|擅长|善于|接受|适应|愿意|基础|背景|思维|"
            r"意识|素质|资格|编程|开发|设计|算法|技术)"
        )
        return cues.search(text) is not None

    def normalize_title(self, title: str) -> str:
        value = title.strip()
        replacements = {
            "大语言模型": "大模型",
            "LLM": "大模型",
            "Code Agent": "代码智能体",
            "AI Agent": "智能体",
        }
        for old, new in replacements.items():
            value = value.replace(old, new)
        value = re.sub(r"\s+", "", value)
        return value

    def normalize_text(self, text: str) -> str:
        text = html.unescape(text or "")
        text = re.sub(r"<script.*?</script>", " ", text, flags=re.S | re.I)
        text = re.sub(r"<style.*?</style>", " ", text, flags=re.S | re.I)
        text = re.sub(r"<[^>]+>", " ", text)
        text = self._to_half_width(text)
        text = "".join(
            char if ord(char) >= 32 or char in "\n\r\t" else " "
            for char in text
        )
        text = re.sub(r"https?://\S+", " URL ", text)
        text = re.sub(r"[\w.-]+@[\w.-]+", " EMAIL ", text)
        text = re.sub(r"\d{3,4}[- ]?\d{7,8}", " PHONE ", text)
        text = re.sub(r"\s+", " ", text)
        return text.strip().lower()

    def hash_text(self, value: str) -> str:
        return hashlib.sha256((value or "").encode("utf-8")).hexdigest()

    def _split_jd_sections(self, text: str) -> tuple[list[str], list[str]]:
        lines = [line.strip("- ：:") for line in text.splitlines() if line.strip()]
        responsibilities = []
        requirements = []
        current = responsibilities
        metadata_labels = {
            "所属行业",
            "涉及领域",
            "公司性质",
            "公司规模",
            "公司网址",
            "所在地址",
            "企业性质",
            "企业规模",
            "企业网址",
            "公司地址",
            "所在地区",
            "工作地点",
        }
        metadata_values = {
            "民营企业",
            "国有企业",
            "外资企业",
            "合资企业",
            "事业单位",
            "机关单位",
            "上市公司",
            "计算机软件",
        }
        tail_noise_labels = {
            "面试评价",
            "查看该公司全部评价",
            "该公司其他职位",
            "全部",
            "相似职位",
            "推荐职位",
            "职位列表",
        }
        skip_next_metadata_value = False
        for line in lines:
            if skip_next_metadata_value:
                skip_next_metadata_value = False
                continue
            if line in tail_noise_labels:
                break
            if (
                line in metadata_labels
                or line in metadata_values
                or line in {"", "-", "--"}
                or re.fullmatch(r"[A-Za-z0-9]{12,}", line)
                or (line.startswith("[") and line.endswith("]"))
                or re.fullmatch(r"\d+\s*-\s*\d+人", line)
                or re.fullmatch(r"\d+人以下", line)
                or re.fullmatch(r"\d+人以上", line)
                or line.endswith("有限公司")
                or line.endswith("股份有限公司")
                or line.endswith("集团")
            ):
                if line in metadata_labels:
                    skip_next_metadata_value = True
                continue
            if self._is_section_heading(
                line,
                ("任职要求", "岗位要求", "职位要求", "任职资格", "资格要求", "基本要求", "加分项", "优先条件", "Requirements", "Qualifications"),
            ):
                current = requirements
                content = self._strip_section_heading(
                    line,
                    ("任职要求", "岗位要求", "职位要求", "任职资格", "资格要求", "基本要求", "加分项", "优先条件", "Requirements", "Qualifications"),
                )
                if content:
                    current.append(content)
            elif self._is_section_heading(
                line,
                ("岗位职责", "工作职责", "工作内容", "职位职责", "职责描述", "Responsibilities"),
            ):
                current = responsibilities
                content = self._strip_section_heading(
                    line,
                    ("岗位职责", "工作职责", "工作内容", "职位职责", "职责描述", "Responsibilities"),
                )
                if content:
                    current.append(content)
            elif line:
                current.append(self._strip_list_marker(line))
        if not responsibilities and text:
            responsibilities = [text[:500]]
        return responsibilities[:20], requirements[:20]

    def _is_section_heading(self, line: str, headings: tuple[str, ...]) -> bool:
        value = line.strip()
        for heading in headings:
            if re.match(rf"^{re.escape(heading)}\s*[:：]?\s*$", value, flags=re.I):
                return True
            if re.match(rf"^{re.escape(heading)}\s*[:：]\s*.+", value, flags=re.I):
                return True
        return False

    def _strip_section_heading(self, line: str, headings: tuple[str, ...]) -> str:
        value = line.strip()
        for heading in headings:
            value = re.sub(rf"^{re.escape(heading)}\s*[:：]?\s*", "", value, flags=re.I)
        if value in headings:
            return ""
        return value.strip()

    def _strip_list_marker(self, line: str) -> str:
        return re.sub(r"^\s*(?:\d+[\.\、\)]?|[（(]?\d+[）)]|[一二三四五六七八九十]+[、\.]|[-*•])\s*", "", line).strip()

    def _to_half_width(self, text: str) -> str:
        chars = []
        for char in text:
            code = ord(char)
            if code == 0x3000:
                code = 32
            elif 0xFF01 <= code <= 0xFF5E:
                code -= 0xFEE0
            chars.append(chr(code))
        return "".join(chars)

    def _pick(self, raw: dict[str, Any], *keys: str) -> Any:
        lowered = {str(key).lower(): value for key, value in raw.items()}
        for key in keys:
            if key in raw and raw[key] not in (None, ""):
                return raw[key]
            value = lowered.get(key.lower())
            if value not in (None, ""):
                return value
        return None

    def _list_value(self, value: Any) -> list[str]:
        if value is None:
            return []
        if isinstance(value, list):
            return [str(item).strip() for item in value if str(item).strip()]
        return [
            item.strip()
            for item in re.split(r"[;\n|、]+", str(value))
            if item.strip()
        ]

    def _domain(self, url_or_domain: str | None) -> str:
        if not url_or_domain:
            return ""
        value = str(url_or_domain)
        value = re.sub(r"^https?://", "", value)
        return value.split("/", 1)[0]
