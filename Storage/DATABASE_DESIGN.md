# 数据采集与治理中心数据库设计

本文档说明 `jobgraph_kg` PostgreSQL 数据库的持久化结构，和统一 Alembic 链中的 [001_init_jobgraph_storage.sql](../backend/migrations/postgresql/001_init_jobgraph_storage.sql)、[002_add_source_taxonomy.sql](../backend/migrations/postgresql/002_add_source_taxonomy.sql)、[003_align_kg_schema.sql](../backend/migrations/postgresql/003_align_kg_schema.sql) 保持一致。

## 1. 总体思路

当前后端已经能输出完整流水线产物，但状态主要存在内存字典和 `Data/` 文件中：

```text
datasets
records
tasks
task_log_entries
reports
duplicate_groups
record_history
```

数据库要补的是“可查询、可恢复、可审核”，不是替代所有阶段文件。因此采用：

```text
1. 原始/阶段产物层: Data/ 文件目录
2. 结构化主库层: PostgreSQL，同库双 schema
3. 后续增强层: Neo4j / pgvector，可晚一点接
```

## 2. Schema 划分

数据库只建一个：

```text
jobgraph_kg
```

库内分两个 schema：

```text
core: 长期核心业务数据
ops: 运行态和工程支撑数据
```

`core` 存系统功能必需且会被后续模块长期复用的数据。`ops` 存任务、日志、产物索引和模型调用记录。这种拆法不会产生跨库事务问题，但后端代码和权限可以清晰地区分核心数据与运行数据。

来源体系采用“分类树 + 采集配置”的组合：

```text
dynamic
└── dynamic_source: 技术博客、社区、资讯站、论文/报告订阅等动态来源

static
└── platform: 通用招聘/资料平台
    └── technology: 某项技术或技术方向
        └── leading_company: 该技术方向下的龙头企业
```

`core.source_taxonomy_nodes` 负责表达这棵树，`core.data_sources` 负责表达具体如何采集或上传。这样同一个平台可以挂多个技术方向，同一个 JD 也可以通过关联表同时标记“主要来源、技术方向、龙头企业”等关系。

岗位知识图谱结构以 [KNOWLEDGE_GRAPH_SCHEMA(1).md](../docs/KNOWLEDGE_GRAPH_SCHEMA(1).md) 为字段权威。当前数据库采用“完整 JSON 快照 + 关键结构化表”的方式：

- `core.knowledge_graph_snapshots.graph_payload` 保存完整 KG JSON，并要求包含 `schema_version`、`graph_id`、`version_meta`、`role`、`responsibilities`、`skills`、`requirements`、`prerequisites`、`responsibility_skills`、`related_roles`、`evidences`、`emerging_metrics` 这些顶层 key。
- `core.roles`、`core.skills`、`core.responsibilities`、`core.role_skill_requirements`、`core.responsibility_skills`、`core.skill_prerequisites`、`core.related_roles`、`core.evidence_items` 按 KG 文档拆成结构化表，字段、必填项和枚举尽量用数据库约束收紧。
- `version_meta.change_summary` 和 `emerging_metrics` 当前仍以 JSONB 保存；其中跨数组引用、`evidence_ids` 是否存在、`prerequisites` 是否形成环，需要由图谱导入/导出校验器检查。

## 3. core 表结构

### 3.1 core.data_sources

用途：存数据源配置，例如招聘平台、企业官网、人工上传来源、LLM 脚本抓取来源。

| 字段 | 类型 | 约束/默认值 | 说明 |
| --- | --- | --- | --- |
| `source_id` | `TEXT` | Primary Key | 数据源 ID |
| `taxonomy_id` | `TEXT` | FK -> `core.source_taxonomy_nodes.taxonomy_id`, `ON DELETE SET NULL` | 默认挂载的来源分类节点 |
| `source_name` | `TEXT` | `NOT NULL` | 数据源名称 |
| `source_type` | `TEXT` | `NOT NULL` | 数据源类型，如 job_board、company_site、manual_upload |
| `source_mode` | `TEXT` | `NOT NULL DEFAULT 'static'`, CHECK in `dynamic/static` | 来源大类：动态来源或静态来源 |
| `source_layer` | `TEXT` | `NOT NULL DEFAULT 'platform'`, CHECK in `dynamic_source/platform/technology/leading_company/manual_upload` | 来源层级 |
| `source_domain` | `TEXT` |  | 来源域名 |
| `base_url` | `TEXT` |  | 数据源基础 URL |
| `compliance_status` | `TEXT` | `NOT NULL DEFAULT 'unknown'` | 合规状态 |
| `crawler_name` | `TEXT` |  | 采集器名称 |
| `parser_version` | `TEXT` |  | 解析器版本 |
| `refresh_policy` | `TEXT` |  | 刷新策略，如 manual、scheduled、on_demand |
| `crawl_frequency_days` | `INTEGER` | `CHECK IS NULL OR >= 0` | 建议采集间隔天数 |
| `metadata` | `JSONB` | `NOT NULL DEFAULT '{}'` | 扩展配置 |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | 创建时间 |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | 更新时间 |

### 3.2 core.source_taxonomy_nodes

用途：存数据来源分类树，表达动态来源和静态三层来源结构。

| 字段 | 类型 | 约束/默认值 | 说明 |
| --- | --- | --- | --- |
| `taxonomy_id` | `TEXT` | Primary Key | 分类节点 ID |
| `parent_taxonomy_id` | `TEXT` | FK -> `core.source_taxonomy_nodes.taxonomy_id`, `ON DELETE SET NULL` | 父分类节点 |
| `taxonomy_name` | `TEXT` | `NOT NULL` | 分类显示名称 |
| `normalized_name` | `TEXT` |  | 标准化名称，用于去重和匹配 |
| `taxonomy_kind` | `TEXT` | `NOT NULL`, CHECK in `dynamic/static` | 分类大类 |
| `taxonomy_level` | `TEXT` | `NOT NULL`, CHECK in `dynamic_source/platform/technology/leading_company` | 分类层级 |
| `source_domain` | `TEXT` |  | 分类关联域名 |
| `base_url` | `TEXT` |  | 分类关联基础 URL |
| `technology_domain` | `TEXT` |  | 技术方向，如 AI、云计算、数据库、网络安全 |
| `company_name` | `TEXT` |  | 龙头企业名称 |
| `is_active` | `BOOLEAN` | `NOT NULL DEFAULT true` | 是否启用 |
| `sort_order` | `INTEGER` | `NOT NULL DEFAULT 0` | 前端展示排序 |
| `metadata` | `JSONB` | `NOT NULL DEFAULT '{}'` | 扩展信息 |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | 创建时间 |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | 更新时间 |

### 3.3 core.datasets

用途：存一次上传或一次采集形成的数据集批次。

| 字段 | 类型 | 约束/默认值 | 说明 |
| --- | --- | --- | --- |
| `dataset_id` | `TEXT` | Primary Key | 数据集 ID |
| `source_id` | `TEXT` | FK -> `core.data_sources.source_id`, `ON DELETE SET NULL` | 来源配置 ID |
| `taxonomy_id` | `TEXT` | FK -> `core.source_taxonomy_nodes.taxonomy_id`, `ON DELETE SET NULL` | 数据集默认来源分类 |
| `name` | `TEXT` | `NOT NULL` | 数据集名称 |
| `source_type` | `TEXT` | `NOT NULL` | 来源类型 |
| `source_mode` | `TEXT` | `NOT NULL DEFAULT 'static'`, CHECK in `dynamic/static` | 来源大类 |
| `source_layer` | `TEXT` | CHECK NULL or in `dynamic_source/platform/technology/leading_company/manual_upload` | 来源层级快照 |
| `file_name` | `TEXT` |  | 上传文件名或采集文件名 |
| `file_type` | `TEXT` |  | 文件类型 |
| `file_size_bytes` | `BIGINT` |  | 文件大小 |
| `record_count` | `INTEGER` | `NOT NULL DEFAULT 0`, `CHECK >= 0` | 记录数量 |
| `status` | `TEXT` | `NOT NULL DEFAULT 'uploaded'` | 数据集状态 |
| `raw_records` | `JSONB` |  | 短期兼容当前上传解析后的原始记录 |
| `metadata` | `JSONB` | `NOT NULL DEFAULT '{}'` | 扩展信息 |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | 创建时间 |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | 更新时间 |

### 3.4 core.source_documents

用途：存原始来源文档或网页记录，保留原始 URL、公司、岗位名、hash 和快照引用。

| 字段 | 类型 | 约束/默认值 | 说明 |
| --- | --- | --- | --- |
| `source_document_id` | `TEXT` | Primary Key | 原始文档 ID |
| `dataset_id` | `TEXT` | FK -> `core.datasets.dataset_id`, `ON DELETE CASCADE` | 所属数据集 |
| `source_id` | `TEXT` | FK -> `core.data_sources.source_id`, `ON DELETE SET NULL` | 来源配置 |
| `taxonomy_id` | `TEXT` | FK -> `core.source_taxonomy_nodes.taxonomy_id`, `ON DELETE SET NULL` | 原始文档默认来源分类 |
| `source_mode` | `TEXT` | `NOT NULL DEFAULT 'static'`, CHECK in `dynamic/static` | 来源大类 |
| `source_layer` | `TEXT` | CHECK NULL or in `dynamic_source/platform/technology/leading_company/manual_upload` | 来源层级快照 |
| `source_name` | `TEXT` |  | 来源名称 |
| `source_domain` | `TEXT` |  | 来源域名 |
| `source_url` | `TEXT` |  | 原始 URL |
| `normalized_source_url` | `TEXT` |  | 标准化后的 URL |
| `source_job_key` | `TEXT` |  | 来源内岗位唯一键 |
| `platform_job_id` | `TEXT` |  | 平台岗位 ID |
| `company_name` | `TEXT` |  | 原始公司名 |
| `job_title` | `TEXT` |  | 原始岗位名 |
| `published_at` | `DATE` |  | 发布时间 |
| `crawled_at` | `TIMESTAMPTZ` |  | 采集时间 |
| `date_confidence` | `TEXT` |  | 日期置信度 |
| `raw_hash` | `TEXT` |  | 原文 hash |
| `normalized_hash` | `TEXT` |  | 标准化文本 hash |
| `content_hash` | `TEXT` |  | 内容 hash |
| `raw_text` | `TEXT` |  | 原始文本 |
| `raw_snapshot_artifact_id` | `UUID` | FK -> `ops.artifacts.artifact_id`, `ON DELETE SET NULL` | 原始快照文件引用 |
| `compliance_status` | `TEXT` | `NOT NULL DEFAULT 'unknown'` | 合规状态 |
| `metadata` | `JSONB` | `NOT NULL DEFAULT '{}'` | 扩展信息 |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | 创建时间 |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | 更新时间 |

### 3.5 core.source_document_taxonomies

用途：存原始文档和来源分类节点的多对多关系。用于支持一个 JD 同时属于某个动态来源话题、某个平台、某项技术和某家龙头企业。

| 字段 | 类型 | 约束/默认值 | 说明 |
| --- | --- | --- | --- |
| `source_document_id` | `TEXT` | PK part, FK -> `core.source_documents.source_document_id`, `ON DELETE CASCADE` | 原始文档 ID |
| `taxonomy_id` | `TEXT` | PK part, FK -> `core.source_taxonomy_nodes.taxonomy_id`, `ON DELETE CASCADE` | 来源分类节点 ID |
| `relation_type` | `TEXT` | PK part, CHECK in `primary/platform/technology/leading_company/dynamic_topic` | 分类关系类型 |
| `confidence` | `NUMERIC(6,4)` | `NOT NULL DEFAULT 1`, `CHECK >= 0 AND <= 1` | 分类置信度 |
| `metadata` | `JSONB` | `NOT NULL DEFAULT '{}'` | 扩展信息 |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | 创建时间 |

### 3.6 core.normalized_jds

用途：最核心的 JD 表，存清洗、标准化、去重、时效性、来源独立性和历史版本信息。

| 字段 | 类型 | 约束/默认值 | 说明 |
| --- | --- | --- | --- |
| `record_id` | `TEXT` | Primary Key | JD 记录 ID |
| `source_document_id` | `TEXT` | FK -> `core.source_documents.source_document_id`, `ON DELETE SET NULL` | 原始文档引用 |
| `dataset_id` | `TEXT` | FK -> `core.datasets.dataset_id`, `NOT NULL`, `ON DELETE CASCADE` | 所属数据集 |
| `source_task_id` | `TEXT` | FK -> `ops.ingestion_tasks.task_id`, `ON DELETE SET NULL` | 生成该记录的任务 |
| `taxonomy_id` | `TEXT` | FK -> `core.source_taxonomy_nodes.taxonomy_id`, `ON DELETE SET NULL` | JD 默认来源分类 |
| `source_mode` | `TEXT` | `NOT NULL DEFAULT 'static'`, CHECK in `dynamic/static` | 来源大类 |
| `source_layer` | `TEXT` | CHECK NULL or in `dynamic_source/platform/technology/leading_company/manual_upload` | 来源层级快照 |
| `source_name` | `TEXT` |  | 来源名称 |
| `source_domain` | `TEXT` |  | 来源域名 |
| `source_url` | `TEXT` |  | 来源 URL |
| `normalized_source_url` | `TEXT` |  | 标准化来源 URL |
| `source_job_key` | `TEXT` |  | 来源岗位唯一键 |
| `company_name` | `TEXT` |  | 原始公司名 |
| `normalized_company_name` | `TEXT` |  | 标准化公司名 |
| `company_group` | `TEXT` |  | 公司集团/归并名称 |
| `company_normalization_method` | `TEXT` |  | 公司名归一化方法 |
| `company_normalization_confidence` | `NUMERIC(5,4)` |  | 公司名归一化置信度 |
| `platform_job_id` | `TEXT` |  | 平台岗位 ID |
| `job_title` | `TEXT` | `NOT NULL` | 原始岗位名 |
| `normalized_title` | `TEXT` |  | 标准化岗位名 |
| `recruitment_type` | `TEXT` |  | 招聘类型 |
| `city` | `TEXT` |  | 原始城市 |
| `province` | `TEXT` |  | 省份 |
| `normalized_city` | `TEXT` |  | 标准化城市 |
| `district` | `TEXT` |  | 区县 |
| `location_type` | `TEXT` |  | 工作地点类型 |
| `location_confidence` | `NUMERIC(5,4)` |  | 地点解析置信度 |
| `locations` | `JSONB` | `NOT NULL DEFAULT '[]'` | 多地点结构 |
| `salary` | `TEXT` |  | 原始薪资 |
| `salary_min` | `NUMERIC(12,2)` |  | 最低薪资 |
| `salary_max` | `NUMERIC(12,2)` |  | 最高薪资 |
| `salary_period` | `TEXT` |  | 薪资周期 |
| `salary_is_negotiable` | `BOOLEAN` | `NOT NULL DEFAULT false` | 是否面议 |
| `normalized_salary` | `TEXT` |  | 标准化薪资文本 |
| `salary_confidence` | `NUMERIC(5,4)` |  | 薪资解析置信度 |
| `industry` | `TEXT` |  | 行业 |
| `job_category` | `TEXT` |  | 岗位类别 |
| `domain` | `TEXT` |  | 技术领域 |
| `published_at` | `DATE` |  | 发布时间 |
| `crawled_at` | `TIMESTAMPTZ` |  | 采集时间 |
| `date_confidence` | `TEXT` |  | 日期置信度 |
| `responsibilities` | `JSONB` | `NOT NULL DEFAULT '[]'` | 职责列表 |
| `requirements` | `JSONB` | `NOT NULL DEFAULT '[]'` | 要求列表 |
| `education` | `TEXT` |  | 原始学历要求 |
| `normalized_education` | `TEXT` |  | 标准化学历 |
| `experience` | `TEXT` |  | 原始经验要求 |
| `experience_min_years` | `INTEGER` |  | 最少年限 |
| `experience_max_years` | `INTEGER` |  | 最大年限 |
| `experience_label` | `TEXT` |  | 经验标签 |
| `requirement_normalization_confidence` | `NUMERIC(5,4)` |  | 要求字段标准化置信度 |
| `skills` | `JSONB` | `NOT NULL DEFAULT '[]'` | 技能列表 |
| `raw_text` | `TEXT` |  | 原始文本 |
| `normalized_text` | `TEXT` |  | 标准化文本 |
| `raw_hash` | `TEXT` |  | 原文 hash |
| `normalized_hash` | `TEXT` |  | 标准化文本 hash |
| `content_hash` | `TEXT` |  | 内容 hash |
| `simhash` | `BIGINT` |  | SimHash 指纹 |
| `minhash_signature` | `BIGINT[]` |  | MinHash 签名 |
| `sentence_tokens` | `TEXT[]` |  | 句子 token |
| `responsibility_tokens` | `TEXT[]` |  | 职责 token |
| `requirement_tokens` | `TEXT[]` |  | 要求 token |
| `paragraph_signature` | `TEXT[]` |  | 段落签名 |
| `template_signature` | `TEXT` |  | 模板签名 |
| `invalid_char_count` | `INTEGER` | `NOT NULL DEFAULT 0` | 异常字符数量 |
| `abnormal_text_reasons` | `JSONB` | `NOT NULL DEFAULT '[]'` | 异常文本原因 |
| `template_score` | `NUMERIC(5,4)` |  | 模板化分数 |
| `soft_noise_count` | `INTEGER` | `NOT NULL DEFAULT 0` | 软性噪声数量 |
| `compliance_status` | `TEXT` | `NOT NULL DEFAULT 'unknown'` | 合规状态 |
| `cleaning_status` | `TEXT` | `NOT NULL DEFAULT 'valid'` | 清洗状态 |
| `duplicate_group_id` | `TEXT` |  | 重复组 ID |
| `discard_reason` | `TEXT` |  | 丢弃原因 |
| `quality_score` | `NUMERIC(5,4)` |  | 质量分 |
| `is_recruitment_agency` | `BOOLEAN` | `NOT NULL DEFAULT false` | 是否招聘中介 |
| `source_independence_weight` | `NUMERIC(6,4)` | `NOT NULL DEFAULT 1` | 来源独立性权重 |
| `source_cluster_key` | `TEXT` |  | 来源聚合键 |
| `history_key` | `TEXT` |  | 历史版本链键 |
| `history_version_number` | `INTEGER` | `NOT NULL DEFAULT 1` | 历史版本号 |
| `previous_record_id` | `TEXT` | FK -> `core.normalized_jds.record_id`, `ON DELETE SET NULL` | 上一个版本记录 |
| `next_record_id` | `TEXT` |  | 下一个版本记录 |
| `is_latest_version` | `BOOLEAN` | `NOT NULL DEFAULT true` | 是否最新版本 |
| `raw_payload` | `JSONB` | `NOT NULL DEFAULT '{}'` | 完整原始 payload 兜底 |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | 创建时间 |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | 更新时间 |

### 3.7 core.cleaning_reports

用途：存清洗报告统计，支撑清洗漏斗、来源统计和治理质量展示。

| 字段 | 类型 | 约束/默认值 | 说明 |
| --- | --- | --- | --- |
| `report_id` | `TEXT` | Primary Key | 报告 ID |
| `task_id` | `TEXT` | FK -> `ops.ingestion_tasks.task_id`, `NOT NULL`, `ON DELETE CASCADE` | 任务 ID |
| `dataset_id` | `TEXT` | FK -> `core.datasets.dataset_id`, `NOT NULL`, `ON DELETE CASCADE` | 数据集 ID |
| `raw_count` | `INTEGER` | `NOT NULL DEFAULT 0` | 原始数量 |
| `invalid_format_count` | `INTEGER` | `NOT NULL DEFAULT 0` | 格式异常数量 |
| `exact_duplicate_count` | `INTEGER` | `NOT NULL DEFAULT 0` | 完全重复数量 |
| `near_duplicate_count` | `INTEGER` | `NOT NULL DEFAULT 0` | 近重复数量 |
| `template_count` | `INTEGER` | `NOT NULL DEFAULT 0` | 模板化 JD 数量 |
| `expired_count` | `INTEGER` | `NOT NULL DEFAULT 0` | 过期 JD 数量 |
| `soft_noise_count` | `INTEGER` | `NOT NULL DEFAULT 0` | 软性噪声数量 |
| `valid_count` | `INTEGER` | `NOT NULL DEFAULT 0` | 有效数量 |
| `independent_evidence_cluster_count` | `INTEGER` | `NOT NULL DEFAULT 0` | 独立证据簇数量 |
| `source_stats` | `JSONB` | `NOT NULL DEFAULT '[]'` | 来源统计 |
| `time_window_stats` | `JSONB` | `NOT NULL DEFAULT '{}'` | 时间窗口统计 |
| `history_version_count` | `INTEGER` | `NOT NULL DEFAULT 0` | 历史版本数量 |
| `recruitment_agency_count` | `INTEGER` | `NOT NULL DEFAULT 0` | 招聘中介数量 |
| `metadata` | `JSONB` | `NOT NULL DEFAULT '{}'` | 扩展信息 |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | 创建时间 |

### 3.8 core.duplicate_clusters

用途：存重复或近重复 JD 分组。

| 字段 | 类型 | 约束/默认值 | 说明 |
| --- | --- | --- | --- |
| `group_id` | `TEXT` | Primary Key | 重复组 ID |
| `report_id` | `TEXT` | FK -> `core.cleaning_reports.report_id`, `ON DELETE CASCADE` | 报告 ID |
| `dataset_id` | `TEXT` | FK -> `core.datasets.dataset_id`, `NOT NULL`, `ON DELETE CASCADE` | 数据集 ID |
| `duplicate_type` | `TEXT` | `NOT NULL` | 重复类型，如 exact_duplicate、near_duplicate |
| `similarity` | `NUMERIC(6,4)` | `NOT NULL`, `CHECK 0..1` | 相似度 |
| `primary_record_id` | `TEXT` | FK -> `core.normalized_jds.record_id`, `ON DELETE SET NULL` | 主记录 ID |
| `reason` | `TEXT` |  | 判重原因 |
| `source_domains` | `TEXT[]` | `NOT NULL DEFAULT ARRAY[]` | 涉及来源域名 |
| `company_names` | `TEXT[]` | `NOT NULL DEFAULT ARRAY[]` | 涉及公司名 |
| `metadata` | `JSONB` | `NOT NULL DEFAULT '{}'` | 扩展信息 |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | 创建时间 |

### 3.9 core.duplicate_cluster_members

用途：存重复组成员关系。

| 字段 | 类型 | 约束/默认值 | 说明 |
| --- | --- | --- | --- |
| `group_id` | `TEXT` | PK part, FK -> `core.duplicate_clusters.group_id`, `ON DELETE CASCADE` | 重复组 ID |
| `record_id` | `TEXT` | PK part, FK -> `core.normalized_jds.record_id`, `ON DELETE CASCADE` | JD 记录 ID |
| `member_role` | `TEXT` | `NOT NULL DEFAULT 'duplicate'` | 成员角色，如 primary、duplicate |
| `similarity_to_primary` | `NUMERIC(6,4)` |  | 与主记录相似度 |
| `reason` | `TEXT` |  | 成员判重原因 |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | 创建时间 |

主键：`(group_id, record_id)`。

### 3.10 core.evidence_clusters

用途：存独立证据簇，避免重复 JD 错误放大证据权重。

| 字段 | 类型 | 约束/默认值 | 说明 |
| --- | --- | --- | --- |
| `cluster_id` | `TEXT` | Primary Key | 证据簇 ID |
| `dataset_id` | `TEXT` | FK -> `core.datasets.dataset_id`, `NOT NULL`, `ON DELETE CASCADE` | 数据集 ID |
| `report_id` | `TEXT` | FK -> `core.cleaning_reports.report_id`, `ON DELETE SET NULL` | 报告 ID |
| `source_cluster_key` | `TEXT` | `NOT NULL` | 来源聚合键 |
| `primary_record_id` | `TEXT` | FK -> `core.normalized_jds.record_id`, `ON DELETE SET NULL` | 主记录 |
| `record_count` | `INTEGER` | `NOT NULL DEFAULT 0` | 记录数量 |
| `independent_source_count` | `INTEGER` | `NOT NULL DEFAULT 0` | 独立来源数量 |
| `independent_company_count` | `INTEGER` | `NOT NULL DEFAULT 0` | 独立公司数量 |
| `independence_weight` | `NUMERIC(6,4)` | `NOT NULL DEFAULT 1` | 独立性权重 |
| `status` | `TEXT` | `NOT NULL DEFAULT 'active'` | 状态 |
| `metadata` | `JSONB` | `NOT NULL DEFAULT '{}'` | 扩展信息 |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | 创建时间 |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | 更新时间 |

### 3.11 core.evidence_items

用途：存具体证据片段，支撑“查看证据”和证据审计。

| 字段 | 类型 | 约束/默认值 | 说明 |
| --- | --- | --- | --- |
| `evidence_id` | `TEXT` | Primary Key, CHECK `^ev_[a-z0-9_]+$` | 证据 ID |
| `evidence_cluster_id` | `TEXT` | FK -> `core.evidence_clusters.cluster_id`, `ON DELETE SET NULL` | 证据簇 ID |
| `source_document_id` | `TEXT` | FK -> `core.source_documents.source_document_id`, `ON DELETE SET NULL` | 原始文档 ID |
| `record_id` | `TEXT` | FK -> `core.normalized_jds.record_id`, `ON DELETE SET NULL` | JD 记录 ID |
| `source_type` | `TEXT` | `NOT NULL`, CHECK in `jd/report/interview/other` | 证据来源类型 |
| `source_ref` | `TEXT` | `NOT NULL`, non-empty | 来源引用，如 URL 或外部 ID |
| `source_name` | `TEXT` |  | 来源名称 |
| `company` | `TEXT` |  | 来源企业；无法归属时为 NULL |
| `observed_at` | `DATE` | `NOT NULL` | 证据发布或采集日期 |
| `excerpt` | `TEXT` | `NOT NULL`, non-empty, `char_length <= 200` | 证据短摘录 |
| `stance` | `TEXT` | `NOT NULL DEFAULT 'support'`, CHECK in `support/oppose` | 证据立场 |
| `confidence` | `NUMERIC(6,4)` | `NOT NULL DEFAULT 0.5`, `CHECK 0..1` | 置信度 |
| `status` | `TEXT` | `NOT NULL DEFAULT 'active'` | 状态 |
| `metadata` | `JSONB` | `NOT NULL DEFAULT '{}'` | 扩展信息 |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | 创建时间 |

### 3.12 core.knowledge_graph_snapshots

用途：保存每次生成的岗位图谱完整 JSON 快照。

| 字段 | 类型 | 约束/默认值 | 说明 |
| --- | --- | --- | --- |
| `graph_id` | `TEXT` | Primary Key, CHECK `{role_name}_v{version}` | 图谱快照 ID |
| `task_id` | `TEXT` | FK -> `ops.ingestion_tasks.task_id`, `ON DELETE SET NULL` | 生成任务 |
| `dataset_id` | `TEXT` | FK -> `core.datasets.dataset_id`, `ON DELETE SET NULL` | 数据集 |
| `artifact_id` | `UUID` | FK -> `ops.artifacts.artifact_id`, `ON DELETE SET NULL` | 图谱文件产物 |
| `schema_version` | `TEXT` | `NOT NULL DEFAULT '2.0'`, CHECK `= '2.0'` | 图谱 schema 版本 |
| `role_id` | `TEXT` | `NOT NULL`, CHECK `^role_[a-z0-9_]+$` | 对应岗位 ID |
| `content_version` | `INTEGER` | `NOT NULL DEFAULT 1`, `CHECK >= 1` | 内容版本 |
| `status` | `TEXT` | `NOT NULL DEFAULT 'draft'`, CHECK in `draft/published` | 快照状态 |
| `effective_from` | `DATE` |  | 生效日期 |
| `version_meta` | `JSONB` | `NOT NULL DEFAULT '{}'` | 版本元信息 |
| `graph_payload` | `JSONB` | `NOT NULL`, CHECK 包含 KG 顶层必填 key | 完整图谱 JSON |
| `emerging_metrics` | `JSONB` |  | 新兴岗位指标 |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | 创建时间 |

### 3.13 core.roles

用途：存岗位实体。

| 字段 | 类型 | 约束/默认值 | 说明 |
| --- | --- | --- | --- |
| `role_id` | `TEXT` | Primary Key, CHECK `^role_[a-z0-9_]+$` | 岗位 ID |
| `current_graph_id` | `TEXT` | FK -> `core.knowledge_graph_snapshots.graph_id`, `ON DELETE SET NULL` | 当前图谱快照 |
| `node_type` | `TEXT` | `NOT NULL DEFAULT 'role'`, CHECK `= 'role'` | 节点类型，对应 KG `type` |
| `name` | `TEXT` | `NOT NULL`, non-empty | 岗位名称 |
| `normalized_name` | `TEXT` |  | 标准化岗位名 |
| `definition` | `TEXT` | `NOT NULL`, non-empty | 岗位定义 |
| `status` | `TEXT` | `NOT NULL DEFAULT 'draft'`, CHECK in `draft/published` | 岗位状态 |
| `experience_years_min` | `INTEGER` |  | 最少年限 |
| `experience_years_max` | `INTEGER` | CHECK null or `>= experience_years_min` | 最大年限 |
| `education_min` | `TEXT` | CHECK null or in `none/associate/bachelor/master/phd` | 最低学历 |
| `industries` | `TEXT[]` | `NOT NULL DEFAULT ARRAY[]` | 行业列表 |
| `metadata` | `JSONB` | `NOT NULL DEFAULT '{}'` | 扩展信息 |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | 创建时间 |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | 更新时间 |

### 3.14 core.role_versions

用途：存岗位版本，支持岗位能力演化。

| 字段 | 类型 | 约束/默认值 | 说明 |
| --- | --- | --- | --- |
| `role_version_id` | `TEXT` | Primary Key | 岗位版本 ID |
| `role_id` | `TEXT` | FK -> `core.roles.role_id`, `NOT NULL`, `ON DELETE CASCADE` | 岗位 ID |
| `graph_id` | `TEXT` | FK -> `core.knowledge_graph_snapshots.graph_id`, `ON DELETE SET NULL` | 图谱快照 |
| `content_version` | `INTEGER` | `NOT NULL`, `CHECK >= 1`, unique with `role_id` | 内容版本号 |
| `status` | `TEXT` | `NOT NULL DEFAULT 'draft'`, CHECK in `draft/published` | 版本状态 |
| `based_on_version_id` | `TEXT` | FK -> `core.role_versions.role_version_id`, `ON DELETE SET NULL` | 基于哪个旧版本 |
| `based_on_graph_id` | `TEXT` | FK -> `core.knowledge_graph_snapshots.graph_id`, `ON DELETE SET NULL` | KG `version_meta.based_on` 对应的图谱 ID |
| `effective_from` | `DATE` |  | 生效日期 |
| `change_summary` | `JSONB` | `NOT NULL DEFAULT '[]'`, CHECK array | 变更摘要 |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | 创建时间 |

唯一约束：`(role_id, content_version)`。

### 3.15 core.skills

用途：存技能实体和技能别名。

| 字段 | 类型 | 约束/默认值 | 说明 |
| --- | --- | --- | --- |
| `skill_id` | `TEXT` | Primary Key, CHECK `^skill_[a-z0-9_]+$` | 技能 ID |
| `node_type` | `TEXT` | `NOT NULL DEFAULT 'skill'`, CHECK `= 'skill'` | 节点类型，对应 KG `type` |
| `name` | `TEXT` | `NOT NULL`, non-empty | 技能名称 |
| `aliases` | `TEXT[]` | `NOT NULL DEFAULT ARRAY[]` | 技能别名 |
| `category` | `TEXT` | `NOT NULL`, CHECK in `programming_language/framework/tool/foundation/domain/soft_skill` | 技能分类 |
| `skill_type` | `TEXT` |  | 技能类型 |
| `alignment_status` | `TEXT` | `NOT NULL DEFAULT 'candidate'` | 对齐状态 |
| `confidence` | `NUMERIC(6,4)` |  | 置信度 |
| `metadata` | `JSONB` | `NOT NULL DEFAULT '{}'` | 扩展信息 |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | 创建时间 |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | 更新时间 |

### 3.16 core.responsibilities

用途：存岗位职责实体。

| 字段 | 类型 | 约束/默认值 | 说明 |
| --- | --- | --- | --- |
| `responsibility_id` | `TEXT` | Primary Key, CHECK `^resp_[a-z0-9_]+$` | 职责 ID |
| `role_id` | `TEXT` | FK -> `core.roles.role_id`, `NOT NULL`, `ON DELETE CASCADE` | 岗位 ID |
| `node_type` | `TEXT` | `NOT NULL DEFAULT 'responsibility'`, CHECK `= 'responsibility'` | 节点类型，对应 KG `type` |
| `name` | `TEXT` | `NOT NULL`, non-empty | 职责名称 |
| `description` | `TEXT` | `NOT NULL`, non-empty | 职责描述 |
| `evidence_ids` | `TEXT[]` | `NOT NULL DEFAULT ARRAY[]` | 支持证据 ID |
| `metadata` | `JSONB` | `NOT NULL DEFAULT '{}'` | 扩展信息 |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | 创建时间 |

### 3.17 core.role_skill_requirements

用途：存岗位和技能之间的要求关系。

| 字段 | 类型 | 约束/默认值 | 说明 |
| --- | --- | --- | --- |
| `requirement_id` | `TEXT` | Primary Key, CHECK `^req_[a-z0-9_]+$` | 要求关系 ID |
| `role_version_id` | `TEXT` | FK -> `core.role_versions.role_version_id`, `NOT NULL`, `ON DELETE CASCADE` | 岗位版本 ID |
| `role_id` | `TEXT` | FK -> `core.roles.role_id`, `NOT NULL`, `ON DELETE CASCADE` | 岗位 ID |
| `skill_id` | `TEXT` | FK -> `core.skills.skill_id`, `NOT NULL`, `ON DELETE CASCADE` | 技能 ID |
| `required_level` | `INTEGER` | `NOT NULL`, CHECK `1..4` | 要求等级 |
| `requirement_type` | `TEXT` | `NOT NULL DEFAULT 'required'`, CHECK in `required/optional` | 必需性 |
| `weight` | `NUMERIC(6,4)` | `NOT NULL DEFAULT 0.5`, `CHECK 0..1` | 权重 |
| `evidence_ids` | `TEXT[]` | `NOT NULL DEFAULT ARRAY[]` | 支持证据 ID |
| `audit_status` | `TEXT` | `NOT NULL DEFAULT 'pending'` | 审核状态 |
| `metadata` | `JSONB` | `NOT NULL DEFAULT '{}'` | 扩展信息 |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | 创建时间 |

### 3.18 core.responsibility_skills

用途：存职责和技能之间的关系。

| 字段 | 类型 | 约束/默认值 | 说明 |
| --- | --- | --- | --- |
| `responsibility_skill_id` | `TEXT` | Primary Key, CHECK `^rs_[a-z0-9_]+$` | 职责-技能关系 ID，对应 KG `id` |
| `responsibility_id` | `TEXT` | FK -> `core.responsibilities.responsibility_id`, `NOT NULL`, `ON DELETE CASCADE` | 职责 ID |
| `skill_id` | `TEXT` | FK -> `core.skills.skill_id`, `NOT NULL`, `ON DELETE CASCADE` | 技能 ID |
| `metadata` | `JSONB` | `NOT NULL DEFAULT '{}'` | 扩展信息 |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | 创建时间 |

唯一约束：`(responsibility_id, skill_id)`。

### 3.19 core.skill_prerequisites

用途：存技能前置关系，对应 KG Schema 顶层 `prerequisites`。

| 字段 | 类型 | 约束/默认值 | 说明 |
| --- | --- | --- | --- |
| `prerequisite_id` | `TEXT` | Primary Key, CHECK `^pre_[a-z0-9_]+$` | 前置关系 ID，对应 KG `id` |
| `from_skill_id` | `TEXT` | FK -> `core.skills.skill_id`, `NOT NULL`, `ON DELETE CASCADE` | 前置技能 |
| `to_skill_id` | `TEXT` | FK -> `core.skills.skill_id`, `NOT NULL`, `ON DELETE CASCADE` | 目标技能 |
| `evidence_ids` | `TEXT[]` | `NOT NULL DEFAULT ARRAY[]` | 支撑证据 ID |
| `metadata` | `JSONB` | `NOT NULL DEFAULT '{}'` | 扩展信息 |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | 创建时间 |

约束：`from_skill_id <> to_skill_id`，`(from_skill_id, to_skill_id)` 唯一。环路检测需要在应用层或校验器中完成。

### 3.20 core.related_roles

用途：存相邻岗位关系，对应 KG Schema 顶层 `related_roles`。

| 字段 | 类型 | 约束/默认值 | 说明 |
| --- | --- | --- | --- |
| `related_role_id` | `TEXT` | Primary Key, CHECK `^rel_[a-z0-9_]+$` | 相邻岗位关系 ID，对应 KG `id` |
| `from_role_id` | `TEXT` | FK -> `core.roles.role_id`, `NOT NULL`, `ON DELETE CASCADE` | 当前岗位 ID |
| `to_role_id` | `TEXT` | `NOT NULL`, CHECK `^role_[a-z0-9_]+$` | 目标岗位 ID，可指向库外岗位 |
| `relation_type` | `TEXT` | `NOT NULL`, CHECK in `similar_to/transition_to/evolved_from` | 关系类型 |
| `similarity` | `NUMERIC(6,4)` | CHECK null or `0..1` | 相似度 |
| `note` | `TEXT` | `NOT NULL DEFAULT ''` | 关系说明 |
| `evidence_ids` | `TEXT[]` | `NOT NULL DEFAULT ARRAY[]` | 支撑证据 ID |
| `metadata` | `JSONB` | `NOT NULL DEFAULT '{}'` | 扩展信息 |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | 创建时间 |

唯一约束：`(from_role_id, to_role_id, relation_type)`。

### 3.21 core.graph_nodes

用途：存图谱节点，给前端全景图谱按需加载使用。

| 字段 | 类型 | 约束/默认值 | 说明 |
| --- | --- | --- | --- |
| `graph_id` | `TEXT` | PK part, FK -> `core.knowledge_graph_snapshots.graph_id`, `ON DELETE CASCADE` | 图谱快照 ID |
| `node_id` | `TEXT` | PK part | 节点 ID |
| `node_type` | `TEXT` | `NOT NULL` | 节点类型 |
| `name` | `TEXT` | `NOT NULL` | 节点名称 |
| `status` | `TEXT` |  | 节点状态 |
| `confidence` | `NUMERIC(6,4)` |  | 置信度 |
| `importance` | `NUMERIC(6,4)` |  | 重要度 |
| `properties` | `JSONB` | `NOT NULL DEFAULT '{}'` | 节点属性 |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | 创建时间 |

主键：`(graph_id, node_id)`。

### 3.22 core.graph_edges

用途：存图谱边，给前端全景图谱按需加载使用。

| 字段 | 类型 | 约束/默认值 | 说明 |
| --- | --- | --- | --- |
| `graph_id` | `TEXT` | PK part, FK -> `core.knowledge_graph_snapshots.graph_id`, `ON DELETE CASCADE` | 图谱快照 ID |
| `edge_id` | `TEXT` | PK part | 边 ID |
| `source_node_id` | `TEXT` | `NOT NULL` | 起点节点 ID |
| `target_node_id` | `TEXT` | `NOT NULL` | 终点节点 ID |
| `edge_type` | `TEXT` | `NOT NULL` | 边类型 |
| `confidence` | `NUMERIC(6,4)` |  | 置信度 |
| `importance` | `NUMERIC(6,4)` |  | 重要度 |
| `evidence_ids` | `TEXT[]` | `NOT NULL DEFAULT ARRAY[]` | 支持证据 ID |
| `properties` | `JSONB` | `NOT NULL DEFAULT '{}'` | 边属性 |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | 创建时间 |

主键：`(graph_id, edge_id)`。

## 4. ops 表结构

### 4.1 ops.ingestion_tasks

用途：存上传、采集、LLM 标准化、清洗、去重、图谱写入等长任务状态。

| 字段 | 类型 | 约束/默认值 | 说明 |
| --- | --- | --- | --- |
| `task_id` | `TEXT` | Primary Key | 任务 ID |
| `task_type` | `TEXT` | `NOT NULL` | 任务类型 |
| `dataset_id` | `TEXT` | FK -> `core.datasets.dataset_id`, `ON DELETE SET NULL` | 关联数据集 |
| `parent_task_id` | `TEXT` | FK -> `ops.ingestion_tasks.task_id`, `ON DELETE SET NULL` | 父任务，用于 retry |
| `status` | `TEXT` | `NOT NULL`, `CHECK pending/running/success/failed/cancelled` | 任务状态 |
| `stage` | `TEXT` |  | 当前阶段 |
| `progress` | `INTEGER` | `NOT NULL DEFAULT 0`, `CHECK 0..100` | 进度百分比 |
| `message` | `TEXT` |  | 当前提示 |
| `total_records` | `INTEGER` | `NOT NULL DEFAULT 0`, `CHECK >= 0` | 总记录数 |
| `processed_records` | `INTEGER` | `NOT NULL DEFAULT 0`, `CHECK >= 0` | 已处理记录数 |
| `options` | `JSONB` | `NOT NULL DEFAULT '{}'` | 任务参数 |
| `result` | `JSONB` | `NOT NULL DEFAULT '{}'` | 任务结果 |
| `error` | `TEXT` |  | 错误信息 |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | 创建时间 |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | 更新时间 |
| `finished_at` | `TIMESTAMPTZ` |  | 完成时间 |

### 4.2 ops.task_events

用途：存任务进度事件，支撑 SSE 和页面刷新后的状态恢复。

| 字段 | 类型 | 约束/默认值 | 说明 |
| --- | --- | --- | --- |
| `event_id` | `UUID` | Primary Key, `DEFAULT gen_random_uuid()` | 事件 ID |
| `task_id` | `TEXT` | FK -> `ops.ingestion_tasks.task_id`, `NOT NULL`, `ON DELETE CASCADE` | 任务 ID |
| `event_type` | `TEXT` | `NOT NULL` | 事件类型 |
| `stage` | `TEXT` |  | 任务阶段 |
| `progress` | `INTEGER` | `CHECK NULL OR 0..100` | 进度 |
| `processed_records` | `INTEGER` |  | 已处理记录数 |
| `total_records` | `INTEGER` |  | 总记录数 |
| `message` | `TEXT` |  | 事件消息 |
| `payload` | `JSONB` | `NOT NULL DEFAULT '{}'` | 事件载荷 |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | 创建时间 |

### 4.3 ops.task_logs

用途：存任务日志，供系统状态页和调试查看。

| 字段 | 类型 | 约束/默认值 | 说明 |
| --- | --- | --- | --- |
| `log_id` | `TEXT` | Primary Key | 日志 ID |
| `task_id` | `TEXT` | FK -> `ops.ingestion_tasks.task_id`, `NOT NULL`, `ON DELETE CASCADE` | 任务 ID |
| `level` | `TEXT` | `NOT NULL` | 日志级别 |
| `stage` | `TEXT` |  | 所属阶段 |
| `message` | `TEXT` | `NOT NULL` | 日志内容 |
| `metadata` | `JSONB` | `NOT NULL DEFAULT '{}'` | 扩展信息 |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | 创建时间 |

### 4.4 ops.artifacts

用途：存 `Data/` 中所有文件产物的索引，不直接把大文件塞进数据库。

| 字段 | 类型 | 约束/默认值 | 说明 |
| --- | --- | --- | --- |
| `artifact_id` | `UUID` | Primary Key, `DEFAULT gen_random_uuid()` | 文件产物 ID |
| `task_id` | `TEXT` | FK -> `ops.ingestion_tasks.task_id`, `ON DELETE SET NULL` | 所属任务 |
| `dataset_id` | `TEXT` | FK -> `core.datasets.dataset_id`, `ON DELETE SET NULL` | 所属数据集 |
| `artifact_type` | `TEXT` | `NOT NULL` | 产物类型 |
| `storage_uri` | `TEXT` | `NOT NULL`, `UNIQUE` | 文件路径或对象存储 URI |
| `storage_backend` | `TEXT` | `NOT NULL DEFAULT 'local_file'` | 存储后端 |
| `sha256` | `TEXT` |  | 文件 SHA256 |
| `file_size_bytes` | `BIGINT` |  | 文件大小 |
| `record_count` | `INTEGER` |  | 文件内记录数 |
| `media_type` | `TEXT` |  | MIME 类型 |
| `schema_version` | `TEXT` |  | 产物 schema 版本 |
| `metadata` | `JSONB` | `NOT NULL DEFAULT '{}'` | 扩展信息 |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | 创建时间 |

### 4.5 ops.llm_runs

用途：存 LLM 调用记录，包括模型、输入输出产物、成功失败数量和 token 统计。

| 字段 | 类型 | 约束/默认值 | 说明 |
| --- | --- | --- | --- |
| `llm_run_id` | `UUID` | Primary Key, `DEFAULT gen_random_uuid()` | LLM 运行 ID |
| `task_id` | `TEXT` | FK -> `ops.ingestion_tasks.task_id`, `ON DELETE SET NULL` | 关联任务 |
| `provider` | `TEXT` | `NOT NULL` | 模型供应商 |
| `model` | `TEXT` | `NOT NULL` | 模型名称 |
| `base_url` | `TEXT` |  | API Base URL |
| `prompt_version` | `TEXT` |  | 提示词版本 |
| `input_artifact_id` | `UUID` | FK -> `ops.artifacts.artifact_id`, `ON DELETE SET NULL` | 输入产物 |
| `output_artifact_id` | `UUID` | FK -> `ops.artifacts.artifact_id`, `ON DELETE SET NULL` | 输出产物 |
| `input_count` | `INTEGER` | `NOT NULL DEFAULT 0` | 输入条数 |
| `success_count` | `INTEGER` | `NOT NULL DEFAULT 0` | 成功条数 |
| `failure_count` | `INTEGER` | `NOT NULL DEFAULT 0` | 失败条数 |
| `max_retries` | `INTEGER` |  | 最大重试次数 |
| `timeout_seconds` | `INTEGER` |  | 超时时间 |
| `token_usage` | `JSONB` | `NOT NULL DEFAULT '{}'` | token 使用统计 |
| `issues` | `JSONB` | `NOT NULL DEFAULT '[]'` | 失败或异常记录 |
| `started_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | 开始时间 |
| `finished_at` | `TIMESTAMPTZ` |  | 结束时间 |

### 4.6 ops.audit_logs

用途：存人工审核和系统操作记录，比如恢复 JD、丢弃 JD、审核通过、要求补证。

| 字段 | 类型 | 约束/默认值 | 说明 |
| --- | --- | --- | --- |
| `audit_id` | `UUID` | Primary Key, `DEFAULT gen_random_uuid()` | 审计日志 ID |
| `actor_id` | `TEXT` |  | 操作人 ID |
| `actor_role` | `TEXT` |  | 操作人角色 |
| `action` | `TEXT` | `NOT NULL` | 操作类型 |
| `target_type` | `TEXT` | `NOT NULL` | 操作对象类型 |
| `target_id` | `TEXT` | `NOT NULL` | 操作对象 ID |
| `before_payload` | `JSONB` |  | 操作前内容 |
| `after_payload` | `JSONB` |  | 操作后内容 |
| `reason` | `TEXT` |  | 操作原因 |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | 创建时间 |

## 5. 视图

### 5.1 ops.v_task_recovery

用途：给前端恢复任务进度使用。

字段：

```text
task_id
task_type
dataset_id
status
stage
progress
message
total_records
processed_records
result
error
created_at
updated_at
```

### 5.2 core.v_cleaning_report_summary

用途：给前端清洗漏斗和报告摘要使用。

字段：

```text
report_id
task_id
dataset_id
dataset_name
source_mode
source_layer
raw_count
valid_count
invalid_format_count
exact_duplicate_count
near_duplicate_count
template_count
expired_count
soft_noise_count
independent_evidence_cluster_count
valid_rate
created_at
```

### 5.3 core.v_record_evidence_trace

用途：给前端从 JD 追踪到证据片段使用。

字段：

```text
record_id
dataset_id
taxonomy_id
source_mode
source_layer
normalized_title
company_name
cleaning_status
duplicate_group_id
evidence_cluster_id
independence_weight
evidence_id
stance
confidence
excerpt
```

## 6. 索引和扩展

启用扩展：

```sql
CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS pg_trgm;
```

核心索引：

| 索引 | 表 | 用途 |
| --- | --- | --- |
| `idx_data_sources_taxonomy` | `core.data_sources` | 按来源分类、大类和层级查采集配置 |
| `idx_source_taxonomy_parent` | `core.source_taxonomy_nodes` | 按父节点和层级加载来源分类树 |
| `idx_source_taxonomy_kind_level` | `core.source_taxonomy_nodes` | 按动态/静态和层级筛选来源分类 |
| `idx_datasets_status_created` | `core.datasets` | 按状态和创建时间查数据集 |
| `idx_tasks_status_created` | `ops.ingestion_tasks` | 按状态和创建时间查任务 |
| `idx_task_events_task_created` | `ops.task_events` | 按任务查进度事件 |
| `idx_artifacts_task_type` | `ops.artifacts` | 按任务和产物类型查文件 |
| `idx_source_documents_taxonomy` | `core.source_documents` | 按来源分类、大类和层级查原始文档 |
| `idx_source_documents_url` | `core.source_documents` | 按标准化 URL 查来源 |
| `idx_source_documents_hash` | `core.source_documents` | 按内容 hash 查来源 |
| `idx_source_documents_company_title` | `core.source_documents` | 按公司和岗位名查来源 |
| `idx_source_document_taxonomies_taxonomy` | `core.source_document_taxonomies` | 通过分类节点反查原始文档 |
| `idx_normalized_jds_taxonomy` | `core.normalized_jds` | 按来源分类、大类和层级查 JD |
| `idx_normalized_jds_dataset_status` | `core.normalized_jds` | 按数据集和清洗状态查 JD |
| `idx_normalized_jds_title_trgm` | `core.normalized_jds` | 岗位名模糊搜索 |
| `idx_normalized_jds_company_trgm` | `core.normalized_jds` | 公司名模糊搜索 |
| `idx_normalized_jds_raw_payload` | `core.normalized_jds` | JSONB 查询 |
| `idx_normalized_jds_history_latest` | `core.normalized_jds` | 历史版本链查询 |
| `idx_normalized_jds_source_cluster` | `core.normalized_jds` | 来源聚类查询 |
| `idx_normalized_jds_source_url` | `core.normalized_jds` | 入库增量查重：按标准化 URL 召回候选 |
| `idx_normalized_jds_source_job_key` | `core.normalized_jds` | 入库增量查重：按来源岗位键召回候选 |
| `idx_normalized_jds_normalized_hash` | `core.normalized_jds` | 入库增量查重：按标准化正文 hash 召回候选 |
| `idx_normalized_jds_content_hash` | `core.normalized_jds` | 入库增量查重：按内容 hash 召回候选 |
| `idx_normalized_jds_company_title_city` | `core.normalized_jds` | 入库增量查重：按公司、岗位和城市召回候选 |
| `idx_normalized_jds_incremental_candidate_status` | `core.normalized_jds` | 入库增量查重：按状态、最新版本和发布时间筛候选 |
| `idx_duplicate_clusters_report` | `core.duplicate_clusters` | 按报告查重复组 |
| `idx_duplicate_members_record` | `core.duplicate_cluster_members` | 按记录查重复组 |
| `idx_evidence_clusters_dataset` | `core.evidence_clusters` | 按数据集查证据簇 |
| `idx_evidence_items_cluster` | `core.evidence_items` | 按证据簇查证据 |
| `idx_evidence_items_source_type` | `core.evidence_items` | 按证据类型和观察日期查证据 |
| `idx_evidence_items_excerpt_trgm` | `core.evidence_items` | 证据片段模糊搜索 |
| `idx_roles_name_trgm` | `core.roles` | 岗位名模糊搜索 |
| `idx_skills_name_trgm` | `core.skills` | 技能名模糊搜索 |
| `idx_skills_category` | `core.skills` | 按 KG 技能分类筛选技能 |
| `idx_requirements_role_skill` | `core.role_skill_requirements` | 岗位技能关系查询 |
| `idx_requirements_type_level` | `core.role_skill_requirements` | 按必需性和等级查岗位要求 |
| `idx_skill_prerequisites_from` | `core.skill_prerequisites` | 按前置技能查目标技能 |
| `idx_skill_prerequisites_to` | `core.skill_prerequisites` | 按目标技能查前置技能 |
| `idx_related_roles_from` | `core.related_roles` | 从当前岗位查相邻岗位 |
| `idx_related_roles_to` | `core.related_roles` | 从目标岗位反查关系 |
| `idx_graph_nodes_type` | `core.graph_nodes` | 按图谱和节点类型查节点 |
| `idx_graph_edges_source` | `core.graph_edges` | 按起点查边 |
| `idx_graph_edges_target` | `core.graph_edges` | 按终点查边 |

## 7. 最小接入策略

第一步只需要把现有内存数据写入数据库：

```text
upload_dataset()
-> core.datasets

create_ingestion_task()
-> ops.ingestion_tasks
-> ops.task_logs

_set_task()
-> update ops.ingestion_tasks
-> insert ops.task_events

_write_json()
-> ops.artifacts

_build_report()
-> core.cleaning_reports
-> core.duplicate_clusters

govern_normalized_file()
-> core.normalized_jds
-> core.evidence_clusters
-> core.knowledge_graph_snapshots
```

第二步再把读接口切到数据库：

```text
list_tasks()
get_task()
get_report()
list_duplicates()
get_duplicate_group()
```

这样前端 API 合同不用变。

## 8. 和 Docker 的关系

Docker 只负责运行环境，不负责自动同步数据。

推荐：

```text
PostgreSQL 数据 -> docker volume: jobgraph_postgres_data
文件产物 -> 宿主机 ./Data 挂载到容器 /app/Data
```

代码更新时重建镜像。数据不放进镜像，避免重建丢失。

## 9. 未来扩展

短期：

- PostgreSQL + pg_trgm 足够支持模糊查询和去重辅助。
- JSONB 足够承接 LLM 输出变化。

中期：

- 如果需要语义相似检索，增加 `pgvector`。
- 如果图谱多跳遍历很重，同步 `core.graph_nodes` / `core.graph_edges` 到 Neo4j。

长期：

- 简历原文和受限数据单独分库或加密存储。
- 对外演示数据和真实数据分环境隔离。
