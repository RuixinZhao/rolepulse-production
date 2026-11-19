# jobgraph-kg 前端 API 合同

> 本文档用于前后端联调和 Mock。接口统一以 `/api/v1` 为前缀。

## 1. 通用响应

```ts
export interface ApiResponse<T> {
  code: number;
  message: string;
  data: T;
  request_id: string;
  timestamp: string;
}
```

分页：

```ts
export interface PageResult<T> {
  items: T[];
  page: number;
  page_size: number;
  total: number;
  total_pages: number;
}
```

错误：

```json
{
  "code": 400102,
  "message": "简历文件格式不受支持",
  "details": {
    "supported_types": ["pdf", "doc", "docx", "txt", "jpg", "jpeg", "png", "webp"]
  },
  "request_id": "req_002"
}
```

---

## 1.1 统一认证

```http
POST   /api/v1/auth/register
POST   /api/v1/auth/login
POST   /api/v1/auth/logout
GET    /api/v1/auth/me
GET    /api/v1/auth/sessions
DELETE /api/v1/auth/sessions/{sessionId}
```

个人注册请求不接受角色字段，后端固定创建 `ROLE_USER`：

```json
{
  "account": "candidate@example.com",
  "password": "RolePulse2026!",
  "display_name": "候选人",
  "consent": true
}
```

登录入口只区分个人与机构，真实角色由后端账号决定：

```json
{
  "account": "hr@rolepulse.cn",
  "password": "********",
  "login_type": "organization",
  "remember_me": true
}
```

登录成功后通过 HttpOnly Cookie 维持会话，响应中的角色可能为
`ROLE_USER / ROLE_HR / ROLE_EXPERT / ROLE_ADMIN`。

---

## 2. Dashboard

```http
GET /api/v1/dashboard/summary
GET /api/v1/dashboard/trends
GET /api/v1/dashboard/recent-events
```

总览数据由 `GET /dashboard/summary` 返回。统计口径如下。

- JD 总数、有效数、重复数、企业数、来源数来自治理库。岗位数统计启用岗位，技能数统计技能目录条目。
- `radar` 包含治理 JD 快照的记录数、截止日、候选列表与月度序列。首次观察取同名岗位全部历史中的最早非未来发布日期。仅收录截止日后首次观察、仍有有效最新版招聘且有企业名的岗位。每个候选仅计入一个月份。快照不可读时返回 null，已读取的空快照返回空列表。
- 候选项的 `display_name` 和 `tags` 用于显示与检索。保留治理名称 `name` 和岗位标识 `id` 用于分组与证据关联。
- `pending_review_count` 统计处于 submitted 状态的岗位申请。
- `evidence_average` 为在用证据的入库置信分均值，分母为 `evidence_scored`。没有分值时返回 null。
- `evidence_midpoint_count` 统计入库分值恰为 0.5 的在用记录，含导入默认分。`evidence_verbatim_count` 统计来源 URL 与关联存档的 HTTP(S) URL 相同且非空摘录逐字出现在存档中的在用记录。原文核对率以全部在用证据为分母，分母为空或不可用时显示「—」。
- 暂未关联可复核评测报告的准确率与覆盖率字段返回 null。`last_updated_at` 是最近的岗位版本发布日期。
- `GET /dashboard/trends` 返回相同的月份与计数。快照不可用时返回 503。

---

## 3. 数据接入与任务

```http
POST /api/v1/datasets/upload
POST /api/v1/ingestion/tasks
GET  /api/v1/tasks
GET  /api/v1/tasks/{taskId}
GET  /api/v1/tasks/{taskId}/events
GET  /api/v1/tasks/{taskId}/logs
POST /api/v1/tasks/{taskId}/cancel
POST /api/v1/tasks/{taskId}/retry
```

`POST /api/v1/datasets/upload` 使用 `multipart/form-data` 的 `file` 字段，单文件最大
30MB。支持 JSON、CSV、TXT、MD、XLS、XLSX、PDF、DOC、DOCX，以及 PNG、JPG/JPEG、
WEBP、BMP、TIF/TIFF。JSON/CSV/Excel 先按结构化规则解析；PDF 和 DOCX 优先提取原生
文本，文本过少时使用 RapidOCR 兜底（DOCX 识别内嵌图片）；图片直接 OCR。解析结果的
原始记录包含 `extraction_method` 和 `ocr_used`，随后与其他手动上传数据共同进入并行
LLM 标准化及统一治理链路。旧版 DOC 依赖 LibreOffice 转换。

外部技术 Evidence 使用独立任务链路，不复用 JD 标准化脚本：

```http
POST /api/v1/external-evidence/tasks
GET  /api/v1/external-evidence/tasks/{taskId}
```

处理顺序固定为“不同来源并行采集（单来源串行）→ 全部来源进入终态 →
全局最多 5 路 LLM 标准化 → 单写入者按来源增量写 JSONL → Evidence 批内查重 →
PostgreSQL 历史候选增量查重 → 来源独立性聚类 → 技术 Evidence 时效性处理 → 合并并入库”。数据库候选查询失败时
降级为仅批内治理，并在任务结果的 `candidate_warning` 中记录原因，不中断采集任务。
原始与标准化结果保存在 `Data/external_evidence_{taskId}/`；技术来源在最终图谱
Evidence 契约中继续使用 `source_type=other`，平台信息保存在 `metadata`。

治理阶段额外生成：

```text
processed/evidence_duplicate_relations.jsonl
processed/evidence_independence_clusters.jsonl
processed/evidence_governance_summary.json
processed/evidence_freshness_results.jsonl
processed/evidence_freshness_summary.json
```

任务结果增加 `duplicate_relation_count / duplicate_relation_counts /
duplicate_record_count / independence_cluster_count / database_candidate_count`。重复治理的
内部关系和簇不会加入最终图谱 Evidence 字段。

时效阶段使用同一批次的 `analysis_time`，按 `published_at → observed_at →
crawled_at/collected_at → created_at` 选择参考时间。结果写入 Source Document 和
Evidence 的内部 `metadata.freshness`，任务结果同步返回 `freshness_status_counts /
freshness_expired_count / freshness_unknown_count / freshness_invalid_time_count`。过期记录只降权，
不会删除，也不会改写 Evidence 的 `confidence`。

Evidence 进入 LLM 标准化后，任务进度随单写入者完成的记录数从 48% 递增到 81%；
`message` 和 `logs` 同步返回 `completed/total`、最新来源以及累计成功/失败数，单条失败
记录为 warning 且不阻断其他记录，随后任务进入 82% 的重复治理阶段。

创建任务：

```json
{
  "dataset_id": "dataset_001",
  "options": {
    "deduplicate": true,
    "filter_soft_skills": true,
    "normalize_skills": true,
    "discover_emerging_roles": true,
    "write_graph": true,
    "persist_to_db": true,
    "llm_concurrency": 20
  }
}
```

手动上传 JD 与自动抓取 JD 使用相同的输出策略：任务始终在 `Data/task_xxx/`
保留 raw、normalized、governed、graph 和 report 文件；`persist_to_db=true` 时额外把
治理快照写入 PostgreSQL，设为 `false` 时只保留文件。

自动 JD 采集的企业来源还包括 `deepseek / unitree / catl / byd / sf / lenovo / zte`，
分别对应 DeepSeek、宇树科技、宁德时代、比亚迪、顺丰、联想和中兴通讯的公开招聘页。
这些来源与既有企业来源使用同一份任务、原始块、标准化、失败重试和治理契约。

手动上传 JD 的 LLM 标准化复用自动抓取 JD 的全局并发池，默认最多 20 并发；每条
完成后写入 `.partial.jsonl` 检查点，首次失败进入独立 JSONL 队列并使用更长超时自动
重试，最终再合并进入共享治理链路。

响应：

```json
{
  "task_id": "task_001",
  "status": "pending",
  "total_records": 1000,
  "created_at": "2026-07-14T20:30:00+08:00"
}
```

---

## 4. 清洗报告

```http
GET /api/v1/cleaning/reports/{reportId}
GET /api/v1/cleaning/duplicates
GET /api/v1/cleaning/duplicates/{groupId}
POST /api/v1/cleaning/records/{recordId}/restore
POST /api/v1/cleaning/records/{recordId}/discard
```

报告：

```json
{
  "report_id": "clean_001",
  "raw_count": 10000,
  "invalid_format_count": 320,
  "exact_duplicate_count": 1200,
  "near_duplicate_count": 930,
  "template_count": 260,
  "expired_count": 180,
  "soft_noise_count": 40,
  "valid_count": 7070,
  "independent_evidence_cluster_count": 4810,
  "source_stats": []
}
```

---

### 4.1 数据中心

```http
GET /api/v1/data-provenance/overview
GET /api/v1/data-provenance/batches
GET /api/v1/data-provenance/batches/{task_id}
GET /api/v1/data-provenance/batches/{task_id}/storage-receipt
GET /api/v1/data-provenance/batches/{task_id}/execution
```

这些接口仅允许 `ROLE_ADMIN`。全库概览返回 `jd` 和 `graphs` 两组汇总：

- `jd` 从 PostgreSQL `core.normalized_jds` 统计 `total`、`valid`、`duplicate`、
  `company_count`、`source_count`、`source_layers[]`（`layer`、`count`）和
  `companies[]`（`name`、`count`）。公司列表按入库条数降序，`top_companies[]` 为前 8 项。
  公司以非空标准化名称为优先，回退原始名称，去空格并忽略大小写后去重。
  数据来源按去空格、忽略大小写的来源名称计数，排除空值及 `unknown`。
  来源构成按存储的 `source_layer` 统计 JD 条数，空值归入 `unclassified`。
  `duplicate` 合计完全重复和近似重复，剩余 JD 归入其他状态。
- `graphs` 从 v2.0 图谱版本库统计 `role_count`、`version_count`、`published` 和 `draft`。
  岗位按 `role.id` 去重，发布和草稿按全部留存版本计数。
- 任一数据源无法读取时对应分组为 `null`，查询成功的空库返回零。

批次列表按报告时间倒序返回 `task_id`、`kind`
（`crawl | upload`）、报告和数据集 ID、报告时间及清洗指标。详情读取相同批次的
`Data/{task_id}/reports/governance_report.json` 和 `governed/_internal_governed_records.json`，
返回来源统计、逐条治理元数据、重复组、分阶段重复组计数、时效分布和产物计数。
不存在的批次返回 404。列表仅包含已生成治理报告的批次，重启后仍可读取挂载的 `Data`。

- `raw_count` 是进入清洗的标准化 JD 数，`raw_artifact_count` 是原始文件数。
  `expired_count`、`soft_noise_count` 等可以和清洗状态重叠。
- `records_available=false` 表示逐条快照缺失或不可读，`duplicate_stage_counts=null`
  表示没有留存重复组数据。详情使用字段白名单，仅返回溯源所需元数据。
- `acquisition.raw_record_count` 优先读取手动上传记录数，自动采集则统计留存原始 JD 块。
  `upload_file_type`、首轮失败、重试恢复、重试失败来自上传元数据、标准化结果或相应归档队列。
  对应归档或字段缺失时返回 `null`；文件数与记录数分开统计。
  `retry_failure_reasons` 只返回原因分类与次数，原始错误详情留在归档。
- `execution` 读取增量去重阶段留档，返回候选数量及查询降级标记。缺失时为 `null`。
  `quality_signals` 汇总来源域名覆盖、核心字段完整性及跨源转载组数。
  `source_stats[].domains` 来自治理快照中的来源字段和链接，仅返回域名。
- `has_database_export` 表示入库格式文件存在。 `graph_artifact_count` 统计任务图谱
  文件并排除单图的兼容副本。实际入库和正式图谱发布需分别核对。


#### 入库 JD 管理

```http
GET   /api/v1/data-provenance/jds
PATCH /api/v1/data-provenance/jds/status
PATCH /api/v1/data-provenance/jds/{record_id}
```

仅 `ROLE_ADMIN` 可读取或修改。列表返回 `PageResult`，默认第 1 页、每页 20 条（最多 100 条）。
`keyword` 搜索岗位、公司、城市、来源或记录 ID；`status=active|archived|all` 默认 `active`；
`freshness=all|fresh|aging|stale|expired|unknown|invalid_time` 默认 `all`。
时效以 UTC 当前日期和 JD 发布日期计算，缺失时使用采集日期，均缺失时返回 `unknown`。
结果仅包含 JD 摘要、来源批次、清洗状态、时效、入库状态、最近操作原因及时间。全库概览继续统计已入库总量。

状态请求使用 `{"record_ids":["jd_001"],"status":"archived","reason":"招聘信息已过期"}`，每批最多 100 条。
下架要求原因，恢复传 `active`。成功返回 `changed_count / status`；任一记录不存在则整批返回
404。重复提交相同状态为无操作。PostgreSQL 不可用或迁移缺失时返回 503。

下架状态按 `record_id` 独立保存，重写同一记录的批次快照不会重置状态。重新接入后生成的新 ID
拥有独立状态。下架保留记录、清洗状态、历史批次与 v2.0 图谱证据。后续 PostgreSQL 岗位归一化、
演化、匹配目录同步与图谱生成排除已下架记录，恢复后按原有业务门禁读取。文件模式和历史发布结果
仍使用各自的归档数据。

单条编辑提交 `changes`、列表返回的 `edit_version` 和必填的 `reason`。允许修改
`title`、`company` 和 `city` 中的一项或多项，保存到相应标准化列。每个修改值和原因
去除首尾空白后为 1～200 字符。成功返回 `changed`，同值重试返回 `false`，版本冲突返回 409，
记录不存在返回 404。服务端记录修改前后值、操作者、原因和时间，同一记录 ID 的批次重写会重新应用修正。
编辑保留原始字段、历史批次、岗位归属和已发布图谱。

JD 手动导入和自动采集在写入阶段结束后返回 `result.storage_receipt`，并将摘要留存到
`Data/{task_id}/reports/storage_receipt.json`。回执状态有 `verified`、`pending`、
`not_found`、`mismatch`、`file_only`、`write_failed`、`unavailable`。数据库回查成功但本批返回 0 条时使用 `not_found`。回执包含计划入库条数
`planned_count`、数据库回读条数 `stored_count`、匹配记录 ID 数 `matched_count` 和回查时间
`checked_at`，未知值返回 `null`。仅保留文件时计划入库为 0，数据库回读字段为空。
计划数量取治理入库快照（含治理状态标记的记录），有效 JD 数按清洗状态另行统计。
`verified` 要求提交后以批次和数据集 ID 读取 PostgreSQL，且记录 ID 集合完全一致。
专家管理员可以使用只读回执接口重新核验，返回最多三条匹配记录样本、精确匹配的记录 ID 集合
及匹配且当前清洗状态有效的记录数。任务摘要不返回记录 ID 集合。写入状态 `write_status`
与核验状态独立，已确认的提交结果可通过归档在数据库暂时不可用时回看。

---

## 5. 新岗位

```http
GET  /api/v1/emerging-roles
GET  /api/v1/emerging-roles/{id}
GET  /api/v1/emerging-roles/{id}/trend
GET  /api/v1/emerging-roles/{id}/similar-jobs
GET  /api/v1/emerging-roles/{id}/evidences
GET  /api/v1/emerging-roles/{id}/recruitment-evidence
GET  /api/v1/emerging-roles/{id}/agent-analysis
POST /api/v1/emerging-roles/{id}/agent-analysis
POST /api/v1/emerging-roles/{id}/review
POST /api/v1/emerging-roles/{id}/publish
```

岗位雏形是招聘形成前的独立弱信号池，不进入上述真实 JD 新岗位列表，也不写入旧岗位
RAG 基线：

```http
GET  /api/v1/role-prototypes
GET  /api/v1/role-prototypes/keyword-suggestions
POST /api/v1/role-prototypes/discovery-tasks
GET  /api/v1/role-prototypes/discovery-tasks/{taskId}
```

岗位雏形列表和关键词建议仅允许企业 HR 与专家管理员读取；创建发现任务及查询任务状态仅允许专家管理员，避免普通账号触发模型调用。

`keyword-suggestions` 只依据本地 `governed_jds` 近 180 天有效 JD 中能在原文回查的
技能生成 Evidence 搜索词，不由模型自由补词。`discovery-tasks` 读取 Evidence 采集任务的
`processed/source_documents.jsonl`，去除搜索壳、验证码页面和重复内容后按来源项目轮流抽样（至多 64 篇），调用已配置的模型，
每次最多抽取五种不同分工。一个仓库里的多条 issue / PR 只算一个来源；没有足够证据可以为空。未入样的合格条目保留在数据源库。

雏形的每项职责和能力必须附带可在原文逐字匹配的引用，并至少由两条独立文档支持；
随后复用旧岗位 RAG 的名称、职责、能力三维比较。`rename_only`、
`similar_existing_role`、`single_dimension_change`、`no_similar_role` 均不进入展示池，
其中有跨项目逐字证据但没有可比基线的 `no_similar_role` 可在独立的 `observations` 列表显示，不计入雏形数。
只有 `substantive_change` 可以作为 `pending` 雏形展示。模型不可用或证据不足时，接口禁止用规则猜测岗位。
使用 DeepSeek 的 JSON 输出模式时，系统提示须明确要求返回 JSON 对象。
模型拒绝请求时，任务记录失败原因，页面仍展示上次保存的报告。「刷新雏形池」读取该报告，「扫描最新 Evidence」会创建新的发现任务。

`recruitment-evidence`（`emerging-role-recruitment-evidence.v2`）返回候选岗位关联的
企业和治理后 JD。每条 JD 包含名称、完整职责、完整招聘要求、能力、薪资、学历、
经验、原文、来源、日期质量与匹配类型；`direct_title` 是同名直接证据，
`capability_related` 只代表能力关联。没有同名 JD 时返回 `evidence_gap`。
`statistics` 明确返回统计口径、首次/末次观察日期、已披露企业数、来源数、日期
异常数和可计算时的 180 天窗口增长率。无法从治理数据得出的涌现指数、新颖度等
字段不在雷达岗位响应中返回。

`evidences` 严格按岗位 ID 返回，证据类型为 `same_title_direct`、
`responsibility_related`、`capability_related` 或 `against_or_conflict`，不会在不同
岗位之间复用同一组固定证据。

`agent-analysis`（`emerging-role-agent.v3`）返回 RAG 三维岗位文档、星火大模型对名称/
职责/能力的候选相似度、最高相似旧岗位、逐维相同/相似/不同标签、技能与职责
差异、能力/时间新颖性以及人工审核状态。名称不同但职责和能力完全一致时返回
`rename_only`；职责与能力仅一个维度变化时返回 `single_dimension_change`；最高
相似度低于 45% 时返回 `no_similar_role` 且旧岗位基线为 `null`。GET 优先读取 v3
留存结果；POST 重新运行 Agent 并留存。未知 RAG 文档、候选缺失、重复文档或越界
分数会触发确定性三维规则兜底。

企业发起新增岗位申请：

```http
GET  /api/v1/role-applications
POST /api/v1/role-applications
GET  /api/v1/role-applications/{id}
POST /api/v1/role-applications/{id}/submit
POST /api/v1/role-applications/{id}/request-evidence
POST /api/v1/role-applications/{id}/approve
POST /api/v1/role-applications/{id}/reject
```

申请请求：

```json
{
  "role_name": "具身智能数据工程师",
  "applicant_company": "星河智能制造",
  "industry": "智能制造",
  "scenario": "机器人产线数据闭环和仿真评测",
  "reason": "传统数据工程岗位无法覆盖 VLA 评测、ROS2 数据链路和仿真数据质量职责。",
  "responsibilities": ["机器人数据采集与清洗", "VLA 评测集维护"],
  "tech_stacks": ["机器人中间件", "具身智能模型"],
  "skill_points": ["ROS2 通信机制", "VLA 数据闭环"],
  "evidence_summary": "来自企业 JD、公开招聘样本和岗位访谈纪要。",
  "evidence_count": 9
}
```

状态流转：

```text
draft
→ submitted
→ needs_evidence | approved | rejected
```

企业 HR 仅能管理本机构的岗位申请；`request-evidence`、`approve` 和 `reject`
仅允许专家管理员。申请获批后创建岗位图谱草稿；管理员发布通过校验的草稿时，系统
将图谱同步到岗位库、岗位版本和能力模型。同步操作幂等，不会重复创建岗位版本。

申请的 `evidence_summary` 和 `evidence_count` 是申请人陈述，审核后仍保留在申请记录中，
不自动转为已核验证据、置信度、独立来源数或有效 JD 数。新图谱草稿保留申请岗位、职责
和技能，但不自动生成职责—技能关系或证据节点，`emerging_metrics` 为 `null`。申请中未
明确的技能等级和权重使用草稿默认值，需专家在图谱治理中核实并补充证据。

从雷达发起申请时，可提供 `source_candidate_id`。后端在创建时核验候选并保存
`source_snapshot`：候选基本信息、提交时召回的招聘记录及原文、证据 ID、来源链接、
匹配类别，以及提交时已有的岗位分析完整报告与生成时间。若没有可用的已缓存分析，
`analysis` 为 `null`、`analysis_status` 为 `unavailable`，不生成虚假的分析。该快照由
服务端采集，仅代表提交时可获得的数据，不保证与申请人此前看到的页面内容完全一致。
重新提交保留最初快照，不能替换来源；手工或历史申请的来源字段为 `null`。读取申请
仍遵守原有的申请人和专家权限；快照中的证据及模型结论需要人工核验。

查询参数：

```text
keyword
stage
industry
city
min_confidence
min_company_count
start_date
end_date
page
page_size
```

岗位卡片：

```json
{
  "id": "role_001",
  "name": "具身智能数据工程师",
  "stage": "emerging",
  "emergence_index": 82.4,
  "confidence": 0.91,
  "first_seen_at": "2026-01",
  "company_count": 37,
  "source_count": 7,
  "effective_jd_count": 68,
  "growth_rate": 1.45,
  "core_skills": ["ROS2", "VLA", "PyTorch"],
  "most_similar_job": {
    "id": "role_010",
    "name": "机器人算法工程师",
    "similarity": 0.73
  },
  "audit_status": "pending"
}
```

---

## 6. 岗位和版本

```http
GET   /api/v1/jobs
GET   /api/v1/jobs/{jobId}
PATCH /api/v1/jobs/{jobId}
GET   /api/v1/jobs/{jobId}/skills
GET   /api/v1/jobs/{jobId}/evidences
GET   /api/v1/jobs/{jobId}/versions
GET   /api/v1/jobs/{jobId}/versions/{versionId}
POST  /api/v1/jobs/{jobId}/publish
```

企业 HR / 人才管理工作台：

```http
POST /api/v1/enterprise/jd/analyze
GET  /api/v1/enterprise/candidates/ranking
GET  /api/v1/enterprise/capability-models/{roleId}
PUT  /api/v1/enterprise/capability-models/{modelId}
POST /api/v1/enterprise/capability-models/{modelId}/submit-review
POST /api/v1/enterprise/reports/talent-analysis
GET  /api/v1/enterprise/reports/{reportId}
```

JD 标准化分析响应：

```json
{
  "id": "jd_analysis_001",
  "role_name": "具身智能数据工程师",
  "normalized_title": "具身智能数据工程师",
  "industry": "智能制造",
  "required_skills": ["ROS2 通信机制", "VLA 数据闭环"],
  "optional_skills": ["PyTorch 训练管线"],
  "responsibilities": ["机器人数据采集与清洗"],
  "standardization_score": 0.92,
  "duplicate_risk": 0.18,
  "evidence_gate_status": "passed"
}
```

---

## 7. 岗位演化

```http
GET  /api/v1/evolution/diff
GET  /api/v1/evolution/summary
GET  /api/v1/evolution/timeline
GET  /api/v1/evolution/events
GET  /api/v1/evolution/skills/{skillId}/trend
GET  /api/v1/evolution/events/{eventId}/evidences
GET  /api/v1/evolution/events/{eventId}/causes
GET  /api/v1/evolution/lineage
GET  /api/v1/evolution/segment-comparison
POST /api/v1/evolution/recompute
POST /api/v1/evolution/reports
POST /api/v1/evolution/ai-analysis
POST /api/v1/matching/version-comparison
```

`GET /evolution/diff` 参数：

```text
job_id
previous_period
current_period
industry
region
```

`GET /evolution/timeline`、`GET /evolution/events`、`GET /evolution/lineage`、`GET /evolution/segment-comparison` 可复用同一组筛选参数；`GET /evolution/skills/{skillId}/trend` 额外接收 `skillId`。

`GET /evolution/summary?job_id={jobId}` 返回标准岗位跨企业、跨来源聚合后的治理 JD 时间统计，不追踪单个招聘链接。接口返回 `adaptive / weekly / monthly / quarterly / yearly` 序列；自适应规则按真实样本日期跨度选择近 12 周、近 12 月或按自然年展示，兼顾短期稀疏数据与多年历史数据。当前周期只统计到服务端当天，发布日期晚于当前日期的记录会被隔离。没有样本的周期保留为空值，不按零需求解释。系统综合 `freshness_weight / source_independence_weight / quality_score / role_assignment_score` 计算有效 JD 数。没有足够同岗位有效日期样本时 `available=false`，不读取 SQLite 演示版本，也不生成虚假市场趋势。

`GET /evolution/timeline?job_id={jobId}&granularity=auto|week|month|quarter|year` 返回岗位能力结构时间轴。`auto` 为默认值；也可显式选择近 12 周、近 12 月、近 4 个季度或按自然年展示。主指标 `structure_change_index` 使用相邻有样本周期技能提及率的加权 Jaccard 距离，范围为 0～1；`sample_confidence` 综合 JD 数、独立企业数、来源数和技能抽取覆盖率，范围为 0～1。`jd_count / effective_jd_count / company_count / source_count / skill_coverage_rate` 只描述样本基础，不得解释为市场招聘总量或岗位需求热度。

`GET /evolution/skills/{skillId}/trend?job_id={jobId}&granularity=auto|week|month|quarter|year` 返回与岗位时间轴一致的技能提及率序列。提及率为“提及该技能的有效 JD 加权数 / 当期全部有效 JD 加权数”。`skillId=all` 时按提及率峰值返回最多 8 项技能；无 JD 样本的周期返回 `weight=null`，不得解释为技能需求为零。

版本对比接口除兼容字段外，还返回 `previous_sample / current_sample / sample_assessment / change_counts / summary`。趋势判断至少要求当前窗口 10 条 JD、3 家独立企业、2 个来源，且样本量不低于上一窗口的 40%；未达到门槛时技能缺失只能表述为“当前窗口未检出”。

`POST /evolution/recompute` 接收 `{ "job_id": "role_001" }`，从 PostgreSQL `core.normalized_jds` 重新计算，持久化至演化批次与事件表，并返回 `run_id`、`persisted`、`candidate / insufficient_signal`、时间窗口摘要、差分、变化事件和审核标记。它只生成审核候选，不直接覆盖正式岗位版本。

岗位名称归一化接口：

- `GET /jobs/normalization/summary`：返回有效 JD 的已归属、待审核、驳回和未归属数量。
- `GET /jobs/normalization/candidates?limit=100`：返回中置信度岗位归属候选。
- `GET /jobs/normalization/unassigned-clusters?limit=200`：把尚无岗位归属的有效 JD 按标准化标题形成初步审核簇，返回标题变体、JD/企业/来源数量、代表技能、最相似标准岗位和治理建议；该接口只读，不会自动创建或发布岗位。
- `POST /jobs/normalization/demo-triage`：生成或执行可审计的演示数据归类计划；正文传 `keep_unassigned_clusters / keep_pending_assignments / execute`。`execute=false` 仅 dry-run，`execute=true` 才会合并已有岗位、创建多企业多来源支持的新岗位、排除弱证据簇，并严格保留指定数量供审核演示。
- `POST /jobs/normalization/bootstrap`：按治理 JD 的标准化标题簇初始化岗位目录，正文可传 `min_records`（默认 2）；随后以 75% 候选阈值、85% 自动通过阈值重算自动归属。
- `POST /jobs/normalization/consolidate`：按可审计的岗位分类规则，将职级、实习、项目或业务前缀造成的招聘标题变体归并到标准岗位；迁移 JD 归属与别名，原岗位降为草稿以保留历史记录。
- `POST /jobs/normalization/assignments/{assignmentId}/review`：提交 `approved / rejected`；`promote_alias=true` 时把通过的原始标题沉淀为版本化岗位别名。

岗位能力演化接口以 PostgreSQL `core.roles`、`core.normalized_jds` 和岗位归属表为唯一读取来源。`GET /jobs/{jobId}/versions` 返回连续 JD 时间窗口而非 SQLite 演示版本；样本不足时 Diff、事件和趋势返回空结果，不得降级读取 `talent_job_versions`。

标准岗位目录以 `core.roles` 为唯一事实源，别名存储于 `core.role_aliases`，具体 JD 归属存储于 `core.jd_role_assignments`。动态演化仅使用 `primary + approved` 的归属记录，前端不得在查询阶段临时合并岗位名称。

`POST /evolution/reports`：

```json
{
  "job_id": "role_001",
  "previous_period": "2026-06",
  "current_period": "2026-07",
  "industry": "智能制造",
  "region": "上海",
  "focus_skill_id": "skill_ros2"
}
```

响应中的报告正文必须是章节化结构，不应只返回一句概要：

```json
{
  "id": "evo_report_001",
  "title": "具身智能数据工程师动态演化报告",
  "status": "ready",
  "generated_at": "2026-07-15 10:20",
  "summary": "兼容旧列表的短说明；前端正式展示以 sections 为准。",
  "highlights": ["ROS2 已升为必备", "VLA 数据闭环稳定为核心"],
  "sections": [
    {
      "id": "capability-change",
      "title": "二、岗位能力结构变化",
      "content": "展开说明岗位能力组合如何变化、变化边界是什么、哪些结论仍需复核。",
      "bullets": ["ROS2 权重从 0.52 提升到 0.91。"]
    }
  ],
  "key_findings": ["岗位核心从数据整理转向机器人数据闭环"],
  "evidence_notes": ["支持证据、冲突证据和系统推断需要分开展示。"],
  "action_items": ["提交专家审核", "触发新旧版本匹配分数重算"],
  "evidence_count": 68,
  "export_status": "ready"
}
```

`POST /evolution/ai-analysis`：

用途：由后端代理星火大模型 API，根据岗位版本差异、变化事件和证据返回 AI 辅助分析。前端不得直连星火，不得暴露任何星火认证信息。

星火大模型 MaaS 后端接入：

- Base URL：`https://maas-api.cn-huabei-1.xf-yun.com/v2`
- Chat Completions：`POST /chat/completions`
- HTTP 鉴权：`Authorization: Bearer ${SPARK_API_PASSWORD}`，其中 APIPassword 格式为 `APIKey:APISecret`
- WebSocket 鉴权：`SPARK_APP_ID + SPARK_API_KEY + SPARK_API_SECRET`
- 推荐模型：`xsparkx2`
- 后端必须要求模型输出结构化 JSON，使用 Chat Completions 的 `response_format: { "type": "json_object" }`，并在服务端校验字段后再返回给前端。

请求：

```json
{
  "job_id": "role_001",
  "previous_period": "2026-06",
  "current_period": "2026-07",
  "industry": "智能制造",
  "region": "上海",
  "focus_skill_id": "skill_ros2",
  "diff_ids": ["diff_001", "diff_002"],
  "event_ids": ["event_001", "event_002"],
  "evidence_ids": ["ev_001", "ev_002", "ev_003"],
  "user_question": "请根据行业与岗位能力变化，重点分析应聘者为了适应变化需要满足的新要求，以及企业管理者在招聘、人才盘点和培养上的眼光变化。"
}
```

响应：

```json
{
  "id": "evo_ai_001",
  "provider": "spark",
  "model": "xsparkx2",
  "status": "ready",
  "generated_at": "2026-07-30 10:12",
  "scope_summary": "v2026.06 到 v2026.07，智能制造 / 上海，重点观察 ROS2 通信机制。",
  "confidence": 0.88,
  "evidence_count": 68,
  "executive_opinion": "AI 综合判断本轮演化不是单纯岗位名称变化，而是行业正在把通用数据处理能力升级为机器人数据闭环能力；应聘者需要用项目证据证明闭环能力，企业管理者需要从关键词筛选转向任务链路、证据强度和迁移潜力判断。",
  "insights": [
    {
      "id": "ai_insight_001",
      "title": "应聘者的核心门槛正在前移",
      "content": "ROS2 从加分项升级为必备项，说明候选人不能只写熟悉工具，而要证明自己理解机器人中间件、采集链路、数据质量和评测反馈。",
      "severity": "critical",
      "evidence_ids": ["ev_001"]
    }
  ],
  "risks": ["应聘者如果只补技能词、不补项目证据，短期可能通过简历筛选但难以通过技术面试。"],
  "recommendations": [
    {
      "id": "ai_rec_001",
      "title": "应聘者补齐项目证据",
      "owner": "candidate",
      "priority": "P0",
      "action": "围绕 ROS2 数据采集、仿真数据清洗和 VLA 评测集构建准备可复现项目。"
    }
  ],
  "review_required": true,
  "disclaimer": "由星火大模型生成的 AI 辅助意见；岗位版本发布仍以证据审计和专家审核为准。"
}
```

后端约束：

- Prompt 必须包含岗位版本差异、事件、证据摘要、“仅作辅助意见”的限制，并明确要求模型输出“应聘者适应要求”和“企业管理者眼光变化”两类内容。
- 不允许把模型输出直接作为发布结论；`review_required=true` 时必须进入人工审核。
- 错误时返回统一错误结构，不向前端泄漏星火 Key、Secret、原始堆栈或供应商详细报错。

`POST /matching/version-comparison`：

```json
{
  "role_id": "role_001",
  "previous_version_id": "role_001_v202606",
  "current_version_id": "role_001_v202607",
  "industry": "智能制造",
  "region": "上海"
}
```

> 说明：`job_id` 与 `role_id` 在动态演化模块中可以视作同一业务对象的不同命名，前端当前以 `/api/v1/evolution/*` 为主，后端也可按岗位维度内部实现并保持返回结构一致。

---

## 8. 图谱

```http
GET /api/v1/graph/knowledge-graphs
GET /api/v1/graph/knowledge-graphs/{graphId}
GET /api/v1/graph/knowledge-graphs/{graphId}/versions
PATCH /api/v1/graph/knowledge-graphs/{graphId}/nodes/{nodeId}
DELETE /api/v1/graph/knowledge-graphs/{graphId}/nodes/{nodeId}
POST /api/v1/graph/knowledge-graphs/{graphId}/rollback
POST /api/v1/graph/knowledge-graphs/sync-tasks
GET /api/v1/graph/knowledge-graphs/sync-tasks/{taskId}
GET /api/v1/graph/panorama?scope={featured|all}
GET /api/v1/graph/search?q={query}&node_id={nodeId}&depth=2
GET /api/v1/graph/subgraph
GET /api/v1/graph/neighbors/{nodeId}
GET /api/v1/graph/path
GET /api/v1/graph/nodes/{nodeId}
GET /api/v1/graph/relations/{relationId}/evidences
```

`POST /api/v1/graph/knowledge-graphs/{graphId}/publish` 仅允许专家管理员调用。
它返回已发布的图谱及岗位库同步结果，供岗位查询、人岗匹配和成长路径直接使用：

```json
{
  "graph": {"graph_id": "role_example_v1"},
  "catalog": {
    "job_id": "role_example",
    "job_version_id": "role_example_v1",
    "capability_model_id": "capability_role_example",
    "skill_count": 4,
    "required_skill_count": 3,
    "optional_skill_count": 1
  }
}
```

### 8.1 权威数据与本地索引

- 图谱生成使用已有星火客户端；已保存图谱的读取、索引重建和页面展示不调用模型。
  `KNOWLEDGE_GRAPH_SYNC_CONCURRENCY` 控制岗位并发（1–5，默认 1）。
  生成和专业技能复核仍为两个独立模型阶段。
- 任务状态逐次写入图谱目录 `.sync/tasks/{taskId}.json`，完成结果可在重启后查询；
  进程重启中断的运行任务标为失败，已保存的图谱不删除。API Key 不写入任务记录。

- 专家端默认增量检查。首次处理无基线的旧岗位需要调用模型；后续按岗位核对招聘证据、输入字段和生成配置，输入相同则复用现有图谱。显式传入 `?force_rebuild=true` 会对全部合格岗位重新调用模型。相同输出复用已有版本，有变化才保存新草稿。
- 新任务的 `skipped_count` 记录输入相同而跳过的岗位数，`compared_unchanged_count` 记录重新生成后与上版相同的岗位数。两者之和为 `unchanged_count`。旧任务只保留原有合计。
- 图谱手动同步任务使用 `KNOWLEDGE_GRAPH_SYNC_SOURCE=auto|postgresql|file` 选择输入。
  `auto` 在主业务库为 PostgreSQL 或已启用治理存储时读取 PG，否则读取
  `GOVERNED_JDS_PATH`；默认 Docker Compose 显式使用 `postgresql`。
- PG 输入读取 `core.normalized_jds`，按当前 taxonomy 下 `primary + approved`
  的 `core.jd_role_assignments` 关联 `core.roles`，以标准岗位 ID 分组。
  仅来源为 `public_page_collected`、`valid`、最新版且未被丢弃的 JD 进入生成；
  无已审核主归属的 JD 也排除，不能按招聘标题自行创建标准岗位。
- 任务响应新增 `source: postgresql|file`；`input_record_count` 包含读取的全部 JD，
  `excluded_record_count` 包含未通过上述门禁的记录。PG 读取失败或无合格数据时
  任务失败，不静默降级到旧文件。文件模式保留既有文件候选选择规则。
- 两种输入复用选定模型的两阶段专业技能复核、v2.0 格式与语义校验和不可变草稿保存。
  新标准岗位使用 PG 岗位 ID；首次兼容已有同名图谱时保留旧图谱 ID，并在图谱目录
  的 `.sync/source-role-bindings.json` 保存 ID 绑定，之后改名仍按 ID 查找历史。
  绑定文件需与图谱 JSON 一同备份，不向规范内添加任何字段。
- 任务结束前刷新 SQLite 图谱索引。Neo4j 镜像失败记录为岗位错误；重试未变化
  图谱也会重试镜像，不重复新增版本。生成不自动发布正式岗位版本，仍需人工审核。

- 每个岗位的权威数据仍是严格遵循 `docs/KNOWLEDGE_GRAPH_SCHEMA.md` 的 v2.0 JSON 文档；查询投影、索引和前端不得绕过版本化接口直接修改或补造其中的实体、证据或关系。
- 后端把通过 v2.0 校验的完整文档原样写入本地 SQLite 的 `graph_documents`，同时建立节点、来源和边索引。默认文件为 `backend/data/knowledge-graph-index.db`，可通过 `KNOWLEDGE_GRAPH_INDEX_PATH` 修改。
- 当不可变图谱版本集合没有变化时，索引不会重建；产生新版本后会在下一次目录、全景或搜索请求时原子刷新。SQLite 只承担本地持久化、查询和展示投影，不能替代权威 v2.0 文档。

### 8.2 节点编辑、删除与版本回退

仅专家管理员可对岗位、职责、技能节点进行人工维护并查看包含草稿的完整版本历史。企业 HR 可以查看当前可视图谱，但不能查看草稿历史、编辑、删除或回退。所有写操作均采用追加版本，禁止覆盖已有 JSON：

- `PATCH .../nodes/{nodeId}` 只接受该节点类型允许的字段，并保留稳定节点 ID；修改名称也不会新造节点 ID；
- `DELETE .../nodes/{nodeId}` 在新草稿中删除职责或技能节点并清理其真实关联。删除技能会同步清理 `requirements`、`prerequisites` 和 `responsibility_skills`，删除职责会清理 `responsibility_skills`；
- v2.0 要求每份文档必须保留 `role`，且正式岗位库还需要同步退役状态。因此岗位节点在退役发布流程接通前不可直接删除，接口返回 `409`；管理员仍可编辑岗位信息，旧版本始终完整保留；
- `GET .../{graphId}/versions` 仅限专家管理员，按版本倒序返回同一岗位包含草稿在内的不可变历史；
- `POST .../{graphId}/rollback` 使用 `{ "target_graph_id": "..." }` 指定历史版本，并基于其内容创建下一个草稿版本；它不会删除当前版本，也不会覆盖目标版本；
- 只能修改岗位的最新版本。每次编辑、删除和回退都必须重新通过 v2.0 结构及语义校验，成功后刷新本地 SQLite 读索引。

节点修改请求按类型支持以下字段：岗位支持 `name`、`definition`、经验、学历和行业；职责支持 `name`、`description`；技能支持 `name`、`aliases`、`category`。提交其他字段返回 `422`。

### 8.3 精选与全量可视投影

`GET /api/v1/graph/panorama` 的 `scope` 默认是 `featured`，返回真实数据中的高关联岗位与专业技能精选子图，供经典模式快速展示。

`scope=all` 返回本地索引中的全部可视岗位与专业技能，供 WebGL 三维星云一次装载。可视岗位必须至少存在一条带直接证据的专业技能 `requirement`；无技能岗位仍保留在权威 v2.0 文档中用于审计，但不会进入该投影。全量投影只返回真实存在的 `requirement`、`prerequisite`、`related_role` 边，不推断或补造任何关系。

两种投影均不包含职责节点。职责仍可通过搜索接口查询，正文在右侧详情中展示；权威数据仍是 v2.0 文档。

### 8.4 岗位、职责、技能搜索与两级子图

`GET /api/v1/graph/search` 支持岗位、职责和专业技能三类实体：

- 只传 `q`：返回匹配候选，不加载子图；
- 传 `node_id`：返回以该实体为中心的关系子图；
- `depth` 仅允许 0、1、2，默认 2；
- 两级子图包含目标节点、第一层邻居、第二层邻居，并保留这些已发现节点之间的全部真实连线，不退化成单层星状图。
- 搜索接口仍返回完整两级只读投影；前端 G6 画布统一隐藏职责节点及以职责为端点的边，只展示岗位、专业技能及二者之间真实存在的关系。职责仍可作为搜索入口，正文在右侧岗位详情中展示；前端不得为了连接剩余节点而补造关系。

搜索响应示例：

```json
{
  "query": "Python",
  "depth": 2,
  "matches": [
    {
      "node_id": "skill:python",
      "label": "Python",
      "kind": "skill",
      "graph_ids": ["backend_engineer_v1"],
      "source_ids": ["skill_python"],
      "meta": "1 个岗位"
    }
  ],
  "graph": {
    "nodes": [],
    "edges": [],
    "focus_node_id": "skill:python",
    "depth": 2,
    "source_graph_count": 1,
    "generated_from": "local_sqlite_v2_index"
  }
}
```

投影节点 `kind` 为 `role | responsibility | skill`；关系 `kind` 为 `role_responsibility | requirement | prerequisite | responsibility_skill | related_role`。所有投影边都必须能追溯到 v2.0 文档中的真实关系。

### 8.5 展示与同步约束

- 需要生成或主动全量重算时，选定模型执行专业技能复核，并输出内部草稿字段 `graph_eligible`；清洗后没有任何“带直接证据的专业技能岗位要求”时，该岗位的最新 v2.0 版本保留用于审计，但不进入可视图谱目录。
- 后端会再次确定性校验 `skills` 和 `requirements`，不能仅依赖模型自报结果。
- 专家管理员可发起增量更新、全量重算及查看构建任务。HR 和个人账号访问构建任务的创建、列表和详情接口均返回 `403`。HR 可继续使用原有图谱查询。

---

## 9. 证据

```http
GET  /api/v1/evidences/{id}
GET  /api/v1/relations/{relationId}/evidences
POST /api/v1/relations/{relationId}/approve
POST /api/v1/relations/{relationId}/reject
POST /api/v1/relations/{relationId}/request-evidence
```

---

## 10. 简历

```http
GET  /api/v1/resumes
POST /api/v1/resumes
POST /api/v1/resumes/{resumeId}/parse
GET  /api/v1/resumes/{resumeId}
GET  /api/v1/resumes/{resumeId}/parse-status
GET  /api/v1/resumes/{resumeId}/profile
PUT  /api/v1/resumes/{resumeId}/profile
POST /api/v1/resumes/{resumeId}/confirm
DELETE /api/v1/resumes/{resumeId}
```

个人简历接口仅向已登录的求职者（ROLE_USER）开放。HR 和专家访问个人档案、画像及个人匹配或成长记录返回 403，包括历史上归属该机构账号的记录。机构账号通过企业人才库接口查看已授权简历。上传时后端将简历绑定到当前
`auth_user.id`；列表只返回当前用户上传的简历。读取、解析、修改、确认和删除
均按 `resumeId + currentUserId` 联合校验，访问其他用户的简历统一返回 404。

简历画像中的 `education` 是教育经历数组。每条记录至少在有证据时返回
`school`、`degree_level`、`degree_label`、`start_date`、`end_date`、`major`、
`school_tags`、`confidence`、`evidence` 和 `source_location`；学校与学历/学位
必须来自同一原文记录。`basic_info.education_level` 仅表示由这些记录计算出的
最高学历，不再承载毕业院校信息。

简历画像中的 `projects` 是按原文顺序返回的项目经历数组。规则解析只在明确的
“项目经历/项目经验/项目实践”章节中识别带日期范围的项目，避免将技能或工作描述
误当作项目。每条项目至少包含 `id`、`name`、`role`、`start_date`、`end_date`、
`technologies`、`description`、`responsibilities`、`confidence`、`evidence` 和
`source_location`；`source_location.line` 与可选的 `end_line` 用于前端原文定位。
未能从原文明确识别的字段返回 `null` 或空数组，规则不得编造项目经历。

上传：

```text
Content-Type: multipart/form-data
field: file
field: storage_policy = private | talent_pool
```

`storage_policy` 规则：

- `private`：默认值。原文件与解析画像归档保存，仅本人可见；HR、专家、其他个人用户均不能通过文件或画像接口读取。历史已删除的原文件不会自动恢复。
- `talent_pool`：本人明确授权后，HR 和专家可查看该份简历的原文件、联系方式和解析画像；确认后的画像可进入候选榜。本人可撤回授权或删除，后续所有人才库读取重新检查可见性；已存人才报告同步移除对应候选条目。删除会清除在线原文件、画像、匹配结果和成长路径。

技能：

```json
{
  "skill_id": "skill_python",
  "name": "Python",
  "directory_category": "编程语言",
  "proficiency": "familiar",
  "years": 3,
  "last_used": "2026-06",
  "evidence_strength": 0.86,
  "confidence": 0.94,
  "alignment_status": "matched",
  "evidence": [
    {
      "project": "智能问答系统",
      "description": "使用 Python 和 PyTorch 完成模型训练",
      "source_section": "项目经历"
    }
  ]
}
```

简历技能以两层目录展示：`directory_category` 是一级目录，技能名称是二级条目。
该字段只能表示通用计算机技能分类；团队协作、项目管理等通用素质不得写入简历技能
目录。每个技能可选返回 `evidence_groups`，其中 `resume_evidence` 为简历原文提及，
`project_evidence` 为关联到已提取项目经历的佐证。前端仅在用户点击“查看证据”后，
在弹窗中分别展示这两组证据。

`description` 始终是原文摘录，也是规则证据分析和前端展示的唯一文本来源。

项目规则接受编号名称与后续角色/日期分行；无日期项目的时间为空，不猜测补全。
技能目录之外的明确技术自述返回 `skill_id=null`、`alignment_status=candidate`，
并保留 `original_mentions`、证据及待审核状态。该候选不能直接视为正式技能目录记录。

简历解析默认不调用 LLM。可选开启 `BACKEND_RESUME_LAYOUT_NORMALIZE` 时，模型
只允许把已有原文行重新分组到受控章节并调整顺序，禁止改写、增删任何一行文字；
响应必须通过“行号全排列 + 章节白名单”守卫，否则整份回退到原始顺序。模型输出
不参与任何字段抽取。

开启 `BACKEND_RESUME_SEMANTIC_ENRICHMENT=true` 后，默认使用
`BACKEND_RESUME_FULL_CONTEXT_EXTRACTION=true` 的全文抽取链路：规则提供初步候选，
大模型读取全部原文并重新组织完整画像，再逐字段验证原文支持与来源 ID。
该模式跳过版式重排，不再只处理未分类块；无日期项目与同名项目缺失字段也可提取。
字段证据保存在 `full_context_extraction` 诊断项的 `field_evidence` 中。
未知来源 ID、无原文支持字段会被拒绝；模型失败、结构无效或超长文档回退到规则结果，
诊断中公开回退原因。超时默认 120 秒。关闭全文开关可恢复旧的局部补全模式。
`source_validation=text_supported` 只表示原文支持，不表示个人能力或履历经人工验证。
技能保持 `self_reported/needs_evidence`；只有模型给出本人使用关系、且证据位于对应项目时
才建立项目关联，熟练度仍由既有证据分析流程推断。新增模型调用后再次检查取消状态。

简历版式模型可独立配置 `BACKEND_RESUME_LLM_BASE_URL`、
`BACKEND_RESUME_LLM_API_KEY` 和 `BACKEND_RESUME_LLM_MODEL`。DeepSeek 使用
`https://api.deepseek.com/v1` 与 `deepseek-chat`；密钥仅保存在后端本地环境配置。
未配置独立 URL 时沿用星火配置。修改后需重启后端；超时由
`BACKEND_RESUME_LAYOUT_NORMALIZE_TIMEOUT_SECONDS` 控制，失败仍回退原文。

`proficiency` 是简历画像专用的三级枚举：`aware`（了解）、
`familiar`（熟悉）、`expert`（精通）。识别到的技能最低为了解；存在明确项目
使用证据时为熟悉；项目证据包含主导、架构、优化、技术选型、复杂问题解决或
指导他人时为精通。已解析技能的掌握程度为只读；用户仅在新增技能时填写该字段。

### 10.1 证据锚点与审核状态

`GET /resumes/{resumeId}/profile` 额外返回三组证据结构：

```json
{
  "blocks": [
    {
      "block_id": "b0007",
      "line": 7,
      "text": "编程语言：Python、C++、Java",
      "page_index": 0,
      "bbox": null,
      "confidence": null,
      "kind": "text"
    }
  ],
  "diagnostics": [
    {
      "code": "unclassified_blocks",
      "severity": "info",
      "message": "6 段原文未能归入任何章节，可在页面中手动归入",
      "block_ids": ["b0006"]
    }
  ],
  "unclassified": ["b0006"],
  "review_summary": {
    "blocks": 33,
    "items": 14,
    "anchored": 14,
    "unclassified": 6,
    "skills": { "total": 11, "confirmed": 0, "needs_evidence": 11, "pending": 0, "rejected": 0 },
    "projects": { "total": 2, "confirmed": 0 },
    "education": { "total": 1, "confirmed": 0 }
  }
}
```

- `blocks` 是原文的非空行序列，`block_id` 在单次解析内稳定；PDF 原生文本带 `page_index`，OCR 行还带 `bbox` 与 `confidence`。
- 每个 `skills`、`projects`、`education` 条目新增 `evidence_refs`（引用的 block id）与 `evidence_quote`（命中原文），基本信息新增 `basic_info._anchors`。
- `unclassified` 是没有被任何条目消费、且不是章节标题的 block id；前端可让用户手动归入或忽略，忽略结果随 `PUT /profile` 写入 `basic_info._manual_entries` 与 `_dismissed_unclassified`。
- `diagnostics` 的 code 至少包含：`empty_text`、`ocr_low_confidence`、`missing_section`、`date_unparsed`、`skill_without_project_evidence`、`low_confidence_field`、`unclassified_blocks`、`layout_normalized`。

条目级审核状态统一为 `extracted | confirmed | needs_evidence | rejected`；
`rejected` 技能不参与匹配与成长路径，`needs_evidence` 技能按证据强度降权。

---

## 11. 人岗匹配

```http
  POST /api/v1/matches
  GET  /api/v1/matches/jobs
  GET  /api/v1/matches/{matchId}
GET  /api/v1/matches/{matchId}/explanation
GET  /api/v1/matches/{matchId}/graph-overlay
POST /api/v1/matching/version-comparison
  ```

  `GET /api/v1/matches/jobs` 返回人岗匹配引擎实际读取的活跃
  `talent_jobs` 目录。匹配页面必须使用该接口加载可选目标岗位；不得复用
  `/jobs`，后者属于岗位演化治理视图并读取 `core` schema。

创建匹配时，`resume_id` 必须属于当前用户。匹配结果同样绑定当前用户，其他
账号无法通过 `matchId` 读取结果、解释或图谱叠加数据。

请求：

```json
{
  "resume_id": "resume_001",
  "job_id": "job_001",
  "job_version_id": "job_version_001",
  "target_level": "mid",
  "industry": "智能制造",
  "region": "上海",
  "dataset_scope": {
    "industries": ["智能制造", "人工智能"],
    "regions": ["上海", "深圳"],
    "include_emerging_roles": true,
    "include_knowledge_graph": true,
    "include_historical_benchmarks": true
  }
}
```

响应：

```json
{
  "match_id": "match_001",
  "score": 68.4,
  "dimensions": {
    "required_skill_coverage": 75,
    "optional_skill_coverage": 62,
    "proficiency": 63,
    "project_evidence": 82,
    "freshness": 76,
    "industry_experience": 40,
    "development_potential": 84
  },
  "matched_skills": [],
  "partial_skills": [],
  "missing_skills": [],
  "insufficient_evidence_skills": [],
  "critical_gaps": [],
  "transferable_skills": [],
  "risks": [],
  "recommendations": [],
  "dataset_context": {
    "scope": {},
    "source_summary": [
      {"dataset": "job_versions", "label": "岗位版本库", "count": 24},
      {"dataset": "skill_catalog", "label": "技能词典", "count": 180},
      {"dataset": "knowledge_graphs", "label": "岗位知识图谱", "count": 3}
    ],
    "selected_knowledge_graphs": []
  },
  "benchmark_summary": {
    "same_job_match_count": 4,
    "all_match_count": 9,
    "same_job_average_score": 68.2,
    "score_percentile_in_same_job": 75.0
  }
}
```

`dataset_scope` 用于选择匹配诊断需要参考的数据范围。它扩展解释、图谱叠加和
历史基准，不改变岗位当前版本定义的七维基础评分权重。

---

## 12. 学习路径

```http
POST /api/v1/path-plans
GET  /api/v1/path-plans/{planId}
POST /api/v1/path-plans/{planId}/simulate
POST /api/v1/path-plans/{planId}/recalculate
GET  /api/v1/path-plans/{planId}/adjacent-jobs
```

请求：

```json
{
  "resume_id": "resume_001",
  "job_id": "job_001",
  "plan_weeks": 8,
  "hours_per_week": 12,
  "difficulty_preference": "balanced",
  "cost_preference": "low",
  "industry": "ai",
  "course_type_preference": "mixed",
  "accept_projects": true,
  "plan_goal": "close_gap",
  "start_date": "2026-08-24"
}
```

`plan_goal` 可取 `close_gap`（补齐岗位门槛）、`interview`（准备求职面试）或
`career_transition`（转向相邻岗位）。`start_date` 未传时由服务端以创建当天作为
计划起点；返回的每个学习步骤会附带对应的周次和日期范围。单技能学习过程返回
`generation_duration_ms`，用于展示 AI 计划的真实生成耗时。

单技能学习蓝图由岗位缺口、技能前置关系和已验证学习资源即时生成：

```http
POST /api/v1/path-plans/{planId}/learning-guides
```

接口调用星火生成三阶段学习建议，服务端校验结构和总时长，并从平台资源目录补充资料；
不接受模型编造课程或链接。同一计划与技能的成功结果缓存于计划中。请求体传
`skill_id` 和 `skill`，返回 `generation_duration_ms`。未配置模型时返回 503，
模型调用或内容校验失败返回 502，超时返回 504。前端应展示错误并允许重试。

此接口替换旧的 `/learning-blueprints`；部署本次版本时需同时更新前后端。

---

## 13. 审核

```http
GET   /api/v1/reviews
GET   /api/v1/reviews/{reviewId}
PATCH /api/v1/reviews/{reviewId}
POST  /api/v1/reviews/{reviewId}/approve
POST  /api/v1/reviews/{reviewId}/reject
POST  /api/v1/reviews/{reviewId}/request-evidence
POST  /api/v1/reviews/{reviewId}/defer
```

---

## 14. 评测

```http
POST /api/v1/evaluations
GET  /api/v1/evaluations
GET  /api/v1/evaluations/{evaluationId}
GET  /api/v1/evaluations/{evaluationId}/metrics
GET  /api/v1/evaluations/{evaluationId}/errors
POST /api/v1/evaluations/{evaluationId}/export
```

---

## 15. 系统状态

```http
GET /api/v1/health
GET /api/v1/system/agents
GET /api/v1/system/services
GET /api/v1/system/metrics
GET /api/v1/system/logs
```

公共健康接口在 `data` 中返回 `active_model_provider`（通用生成）和 `resume_model_provider`（简历解析可能使用的服务）。值为 `deepseek`、`spark`、`custom`（自定义服务）或 `unknown`（无法识别）。简历链路仅启用本地处理时返回 `rules`。这两个字段用于提交前展示服务接收方。单次任务的实际结果可能回退为规则解析，历史来源以当次任务记录为准。

---

## 16. LLM Data Update

```http
POST /api/v1/llm-updates/tasks
GET  /api/v1/llm-updates/tasks/{taskId}
```

JD multi-source batch request:

```json
{
  "sources": ["ncss", "bytedance", "dji", "oppo", "bilibili", "vivo", "didi", "ctrip", "tencent", "jingdong", "baidu", "meituan", "xiaomi", "alibaba", "netease", "kuaishou", "huawei"],
  "keywords": ["AI", "人工智能", "大数据"],
  "pages": 2,
  "page_size": 10,
  "per_source_limit": 10,
  "crawl_limit": 100,
  "crawl_delay": 3,
  "normalize_limit": 100,
  "llm_concurrency": 5,
  "persist_to_db": true,
  "enable_ocr": true,
  "ocr_images": ["D:/jobgraph-kg/Data/screenshots/huawei_jobs.png"],
  "ocr_screenshot_url": "https://career.huawei.com/cn/social-recruitment-job-list?keyWord="
}
```

数据更新页面只提供一个统一的 `persist_to_db` 开关，并将相同值同时传给 JD 与
External Evidence 任务。`true` 表示治理后写入 PostgreSQL，同时保留 `Data` 副本；
`false` 表示完整执行采集、标准化和治理，但只保留任务目录文件，跳过数据库写入。
两个接口未传该字段时均默认 `true`，保持已有调用兼容。

JD 与 Evidence 采用相同的两阶段性能策略：不同数据源并行抓取，单个数据源内部仍
保持串行并遵守抓取间隔；采集记录按来源增量写入独立文件。全部数据源到达采集屏障后，
JD 才统一进入全局 LLM 队列。`llm_concurrency` 允许 `1-5`，前端固定发送 `5`；这是整批
JD 的总并发，而不是每个来源各启动 5 个请求。标准化期间还会按来源生成
`.partial.jsonl` 增量检查点，任务结束后再形成来源 JSON 和统一合并文件。

The task keeps per-source raw / normalized paths and writes one teammate-facing governed JD record file:

```json
{
  "task_dir": "Data/llm_update_xxx",
  "raw_output_paths": ["Data/llm_update_xxx/raw/ncss_raw_jobs.txt"],
  "normalized_output_path": "Data/llm_update_xxx/normalized/normalized_jds.json",
  "normalized_output_paths": ["Data/llm_update_xxx/normalized/ncss_normalized_jds.json"],
  "normalization_failed_paths": ["Data/llm_update_xxx/failed/ncss_normalization_failed_jds.jsonl"],
  "retry_normalized_output_paths": ["Data/llm_update_xxx/retry/ncss_retry_normalized_jds.json"],
  "retry_failed_paths": ["Data/llm_update_xxx/failed/ncss_retry_failed_jds.jsonl"],
  "governed_records_output_path": "Data/llm_update_xxx/governed/governed_jd_records.json",
  "target_table": "core.normalized_jds",
  "source_counts": {"ncss": 10},
  "normalization_failed_count": 3,
  "retry_record_count": 2,
  "retry_failed_count": 1,
  "target_record_count": 100
}
```

`governed_jd_records.json.records[]` uses the same column names as `core.normalized_jds`. Empty database scalar values are written as `null`; JSONB array/object columns are written as arrays/objects.

`normalization_failed_paths` stores raw JD items that Spark X2 could not normalize after the first attempt batch. The service automatically retries those JSONL queues with a longer timeout and more retries, merges successful retry records into `normalized_output_path`, and leaves still-failed items in `retry_failed_paths` for later manual or batch repair.

## 客户端任务跟踪约定（2026-11-12）

现有任务创建与状态接口保持兼容。客户端仅在用户主动操作时 POST 创建；导航、刷新和网络重试只 GET 状态。
手动治理使用 `/tasks/{id}`，自动采集使用 `/llm-updates/tasks/{id}`，外部证据使用 `/external-evidence/tasks/{id}`，
岗位发现使用 `/role-prototypes/discovery-tasks/{id}`，图谱使用 `/graph/knowledge-graphs/sync-tasks/{id}`，
简历使用 `/resumes/{resumeId}/parse-status`。`pending/queued/running` 持续同步，`success/partial/failed/cancelled` 停止轮询。
账号切换使旧轮询响应失效；仅保存该账号任务编号，不持久化响应正文。服务端任务不存在或权限失效时显式显示同步暂停。


### 演化候选的置信度分流

管理员执行 POST /api/v1/evolution/recompute 时，对每个变化单独执行门槛判断。
默认要求置信度至少 0.90、变化项有不少于 5 条不同且可追溯的招聘记录、3 家企业和 2 个来源，并满足两期窗口样本要求。自动写入还要求这些招聘原文包含该技能、日期属于当前窗口，且正式图谱和技能均可唯一匹配。技能未检出、图谱草稿冲突、证据不足等进入人工处理。

自动执行为岗位创建一个新的已发布图谱版本，在 market_observations 中保存市场指标、时间窗、算法、候选 ID 和证据 ID；不改写岗位要求权重。正式岗位库版本与本地图谱同步，图谱索引和可选 Neo4j 镜像尽力刷新。GET /api/v1/evolution/review-candidates 返回候选及操作状态。自动发布中断的候选保留目标草稿和恢复数据，管理员可使用 POST /api/v1/evolution/review-candidates/{id}/retry 重试。跨数据库和文件的更新不是单一事务；中断后可能短暂不一致，需重试或检查失败详情。


### 岗位雏形定义

岗位雏形列表在每个候选中返回结构化 definition、definition_meta 和 unclassified_skills。原文提取出的能力若没有可靠的必备或加分分类，保留为待分类；人工定义和来源证据分别呈现。

管理员可通过 PUT /api/v1/role-prototypes/{id}/definition 提交定义及 expected_version，版本冲突返回 409。reset_fields 可让指定字段恢复跟随来源。组织用户可通过 GET /api/v1/role-prototypes/{id}/definition-history 查看已保存的定义和来源更新历史。

发现任务完成后，系统只在来源名称一致、证据重合且匹配唯一时将新来源与已有人工定义关联；未被人工覆盖的字段跟随新来源，人工字段保留。证据不足或存在歧义时不自动合并。历史记录从首次人工保存开始；未匹配当前来源的已保存定义可通过 GET /api/v1/role-prototypes/definitions/archive 查看。发现任务需要手动触发，系统不会在后台定时抓取。


岗位雏形扫描支持管理员调用 `POST /role-prototypes/discovery-tasks/{task_id}/cancel`，返回取消后的任务快照。已结束任务保持原状态，未知任务返回 404。取消运行中的异步扫描会阻止后续结果写入；已发送到模型服务的请求无法保证撤销计费。

### 匹配证据复核实验入口（2026-11-13）

MatchEngine.evaluate_with_ai 提供显式模型回调入口，普通 create/rank HTTP 路由尚不启用。
调用方必须提供授权的 complete(prompt) 和原文 source_blocks（block_id/text）。
流程为原算法基线 → AI按岗位复核已有技能熟练度 → 原文引用/结构/身份校验 → 原算法重新计算。
输出附加 ai_review 与 algorithm_baseline；不改变原画像、不绕过硬门槛、不调整权重。
无原文、模型失败或无有效修正时保留原算法结果；引用存在只证明文本来源，不证明AI语义判断正确。
当前版本仅支持已有技能熟练度复核，尚不覆盖遗漏技能补全、经验年限与完整岗位资格推理。
该入口尚未经过真实模型效果验证，不能作为已上线双重保障或新的准确率声明。

### 批量匹配证据复核实验 v2（2026-11-13）

batch_semantic_review 提供纯本地 build_prompt / apply_review / score_reviewed，外部调用由取得明确授权的实验运行器管理。
一份简历可合并5个岗位：模型分析技能补全、个人项目贡献、熟练度、明确使用区间及岗位适配。
程序检查目录身份、逐字原文、项目块关联、日期与人工保护状态，再以原权重和55/75阈值评分。
经验缺口大于2年封顶54，不超过2年封顶74，必备经验未知封顶74；模型独立标签作为诊断字段，不覆盖最终分数。
自动关联不是人工验证；模型的引用通过校验也不保证语义结论正确。模型失败保留原算法输出。
线上 create/rank 仍未自动启用该付费实验入口。

40份合成开发简历、200对固定均衡组合实测：最终一致率75.5%（151/200），宏F1 75.27%；
AI诊断标签一致率83.5%（167/200，含2对不可用），属于相同输入下的诊断结果，并非独立盲测。
实验同时新增AI复核和经验约束，不能把改善全部归因于单一模块。不得宣称达到90%或真实招聘泛化。

### AI主导匹配实验 v3.1（2026-11-13）

ai_primary_match 提供 build_prompt 与 evaluate_response；纯本地模块不主动调用外部服务。
AI直接输出综合score/label及逐项requirements判断，算法基线保留在algorithm_baseline，
旧维度仅以algorithm_dimensions保留，不能继续用旧权重公式解释AI总分。
程序验证原文块身份、要求完整覆盖、分数范围与标签一致性，引用由原文自动回填。
unknown不自动等于能力不足；仅在high与明确必备/资格冲突并存时降为medium。
medium/low由AI综合判断，不因单项缺口直接强制low；人工验证状态不改变。
AI主输出不沿用旧hard_gate_passed字段，使用explicit_conflict_present与eligibility_status，
避免客户端依据旧门槛把medium再次转low。旧算法回退保留旧字段与低匹配规则。

同一100对已用于开发的合成样本，v3.0新调用100次：AI原始判断88%，原约束后74%。
观察约束误伤后修正为v3.1，用相同100条响应离线回放88%，宏F1 87.88%，没有新增调用。
这是事后开发集回放，不是新的盲测；严格超过90%的目标未达到，不能替代独立评估。
线上create/rank与页面尚未启用本实验输出契约，不会自动产生新付费调用。

### AI主导匹配 v4 任务口径校准（2026-11-13）

v4保留v3.1的AI主决策及high冲突检查，删除模型输入中的旧算法总分提示，仍提供技能候选。
公开的当前岗位适配口径明确high/medium/low的等级、必备缺口与专项经验边界；不把培养潜力等同当前适配。
explicit_interval_hints仅从原文明示日期区间计算包含首尾月的长度，不自动赋予技能、不累加并行项目。

固定50对旧开发组合+50对此前未调用的新组合、100次新模型请求：整体90/100（90%），
旧组合47/50（94%），新组合43/50（86%），宏F1 89.80%。代码/样本在调用前冻结，无重试或事后调整。
新组合仍复用合成简历、岗位和公开参考规则，不能声称独立真实数据准确率达到90%，也未严格超过90%。
参考标签为合成设计规则而非人工专家Gold；部分Linux Shell→Linux迁移案例存在参考口径争议，保持原标签并待复核。
现有HTTP create/rank及页面不自动启用付费实验路线。

### 生产部署：演化读取不再隐式写入（2026-11-13）

岗位目录及详情、演化查询只读取已有归属，不在 GET 中重新分类全库未归属 JD。
新 JD 的归属仍由数据接入链路和管理员显式治理操作建立；未审核或未归属记录不进入演化。
同步数据库和演化计算接口使用 FastAPI 工作线程，避免占用异步事件循环。


### 2026-11-14：档案授权、全局任务与模型提供方

- `GET /resumes`：本人全部简历档案；`GET /resumes/{id}/file`：本人下载原文件。
- `PUT /resumes/{id}/visibility`：本人提交 `{ "talent_pool_visible": true|false }`；严格布尔，不接受字符串。不存在或他人简历返回 404。
- `GET /enterprise/talent-pool`、`GET /enterprise/talent-pool/{id}`、`GET /enterprise/talent-pool/{id}/file`：仅 HR、专家、管理员；仅授权简历。详情返回 `{resume, profile}`，未解析时 profile 为 null。撤回后详情和下载返回 404。
- Enterprise 全部接口要求组织角色；历史报告仅创建者读取，且读取时按当前授权再次过滤，避免旧报告绕过撤回。
- 文件下载使用附件响应、`Cache-Control: private, no-store` 和 `nosniff`；原文件未留存返回 404104。
- `GET /graph/knowledge-graphs/sync-tasks`：专家管理员读取最近 20 项服务器图谱任务；重启中断的任务显示失败，不自动再次调用模型。
- 图谱 Agent 创建任务后立即进入全局后台任务 Store；切换页面继续轮询，刷新恢复任务 ID。`succeeded` 显示“已完成”。
- `BACKEND_LLM_PROVIDER=spark|deepseek` 指定默认模型，默认 spark 保持兼容。deepseek 复用现有 `BACKEND_RESUME_LLM_BASE_URL/API_KEY/MODEL`；配置只在服务端保存。图谱同步、学习指南、证据辅助、岗位雏形、演化分析、治理报告与 JD 标准化使用所选提供方；简历专用模型仍由其独立配置控制。
- DeepSeek 采用 JSON Object 或强制函数工具调用，去除星火专有参数。模型来源元数据记录实际模型名；提供方变更不自动发起任务或重跑全库。

### 岗位历史季度比较

- `GET /api/v1/evolution/quarter-workspace` 接受 `job_id`、可选的 `previous_period`、`current_period`（如 `2026-Q2`）和 `skill_id`。省略季度时按该岗位的历史观测确定，返回实际季度、季度目录、样本评估、各技能两期的提及数和加权提及率、变化事件、趋势及行业统计。两期不得相同或逆序。
- `GET /api/v1/evolution/quarter-evidences` 接受同一岗位、季度组合及指定的 `skill_id`。两期各自的证据来自该岗位该期的有效 JD。
- 报告及 AI 分析请求支持 `scope_mode: "quarter"` 与相同的季度参数。季度查询及报告均不创建图谱变化或审核候选。

### 人才库工作台

HR 和专家通过 `GET /enterprise/talent-pool` 选择已授权简历，通过 `GET /enterprise/intake` 查看本账号上传的工作简历。两个列表返回最多五个从解析画像提取的技能标签，优先展示已确认、有证据的技能。个人档案可预览同一组标签。

`POST /enterprise/intake` 接收文件和持有人授权声明（`authorized=true`），返回简历 ID 和解析任务 ID。通过 `GET /enterprise/workspace/{resume_id}` 查看状态及画像，通过 `DELETE /enterprise/intake/{resume_id}` 删除本人上传的工作简历。

`GET /enterprise/workspace/{resume_id}/gap-analysis` 接收目标岗位 `job_id`、周期 `weeks`、每周投入 `hours`，返回匹配度、分项能力评估和分周建议。每次读取详情或计算差距时检查当前授权。分析复用个人端匹配与规划算法，独立计算，不写入求职者的成长记录。

人才库和机构工作简历列表，以及详情中的 `resume`，提供 `candidate_name`、`candidate_title` 和 `is_demo` 用于展示。姓名缺失时显示「姓名待补充」。候选人详情路由为 `/talent-pool/:resumeId`，直接访问、刷新与后台授权复查均使用当前账号的权限。

图谱 Agent：`POST /graph/agent/plan` 支持按技能名或别名反查岗位（如“c++和什么岗位有关系”），逐条返回含 graph_id、node_id 的实际岗位技能要求，包含版本状态、权重及证据数。无关联返回空结果，查询不签发执行令牌。企业 HR 可查询当前图谱；完整草稿历史、启动构建与修改仅限专家管理员。搜索结果的 source_ids_by_graph 标记每个版本内对应的节点。

专家可用 `POST /graph/agent/selected-plan` 指定 graph_id，按 node_id 调整技能权重，或指定技能名和类别新增岗位技能关系。预览后经 `POST /graph/agent/execute` 确认，执行时检查用户、版本、内容签名及权限，另存为新草稿，不覆盖原图。

图谱 Agent 的已发布权重快查沿用 `POST /graph/agent/plan`。HR 或专家可用完整岗位名查询“后端工程师的技能权重占比”，也可询问其中一项技能或别名。已选择岗位时传入 `weight_role_id` 和文本“查看当前岗位的技能权重占比”可消除同名歧义。响应中的 `weight_breakdown` 包含发布版本、全岗位要求数、总权重和技能明细。`weight` 是原始权重；`share` 是该权重除以该岗位全部已发布要求的权重之和，即使筛选单项技能也使用相同分母。总权重为零时占比为空。该查询返回 `kind=query` 与 `token=null`。

### 岗位技能权重与需求趋势

登录账号可读取 `GET /graph/weights/roles`、`GET /graph/weights/roles/{role_id}` 和对应的 `/skills/{skill_id}/history`、`/skills/{skill_id}/market`。原始权重取自岗位已发布的技能要求，占比分母为该版全部要求的权重之和，分母为零时占比为空。历史按已发布版本排序，旧记录缺少的发布时间保留为空。岗位或技能缺少唯一市场映射时，市场接口返回状态和空序列。可计算季度中的零提及和无法计算季度的空值分别保留。

专家在 `/skill-weights` 核对证据，通过 `POST /graph/weights/roles/{role_id}/publish` 提交基准图谱 ID、发布理由和各技能的新权重及关联证据 ID。相同请求可安全重试。待处理的新草稿或基准版本过期返回冲突。发布时间和发布人保存在图谱存储的版本审计记录中。发布后图谱与匹配目录使用同一版要求。需要修正权重时可基于现行版本恢复原值并说明原因，以保留版本历史。
