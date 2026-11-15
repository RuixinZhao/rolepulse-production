# jobgraph-kg 后端接口与任务实施清单

> 面向后端开发、算法工程、数据工程与测试同学。  
> 本文档基于当前前端项目结构、`docs/API_CONTRACT.md` 和产品一级功能中心拆解。  
> 所有接口必须以 `/api/v1` 为统一前缀，并保持与 `docs/API_CONTRACT.md` 一致。

## 0. 总体目标

后端需要支撑前端完整闭环：

```text
数据接入
→ 清洗去重
→ 新岗位发现
→ 岗位能力演化
→ 全景图谱
→ 证据审计
→ 简历解析
→ 人岗匹配
→ 学习路径
→ 人工审核与系统评测
```

当前前端已经支持 `VITE_USE_MOCK=true/false` 切换。后端完成后，前端应只需要设置：

```dotenv
VITE_USE_MOCK=false
VITE_API_BASE_URL=/api/v1
```

不应要求页面组件改写业务逻辑。

---

## 1. 接口通用规范，P0

### 1.1 统一响应体

所有成功响应必须使用：

```ts
interface ApiResponse<T> {
  code: number
  message: string
  data: T
  request_id: string
  timestamp: string
}
```

示例：

```json
{
  "code": 0,
  "message": "ok",
  "data": {},
  "request_id": "req_001",
  "timestamp": "2026-07-16T01:50:00+08:00"
}
```

### 1.2 分页响应

列表接口统一返回：

```ts
interface PageResult<T> {
  items: T[]
  page: number
  page_size: number
  total: number
  total_pages: number
}
```

### 1.3 错误响应

错误必须包含可读 message、request_id 和可选 details：

```json
{
  "code": 400102,
  "message": "简历文件格式不受支持",
  "details": {
    "supported_types": ["pdf", "doc", "docx"]
  },
  "request_id": "req_002"
}
```

### 1.4 后端公共任务

| 优先级 | 任务 | 验收标准 |
|---|---|---|
| P0 | `/api/v1` 路由前缀 | 所有前端 API 请求无需改路径即可访问 |
| P0 | 统一 `ApiResponse<T>` | 前端 Axios 封装可自动解包 `data` |
| P0 | 统一错误码 | 400/401/403/404/409/422/500 均有明确错误体 |
| P0 | request_id | 每次请求可追踪，日志中可检索 |
| P0 | CORS | 本地 Vite dev server 可访问接口 |
| P0 | OpenAPI | 后端自动生成并维护接口文档 |
| P0 | 示例数据 | 本地开发可启动并返回稳定 demo 数据 |

---

## 2. P0 任务：前端联调最小闭环

P0 的目标是让前端关闭 Mock 后，核心页面不崩、关键流程可走通。

### 2.1 Dashboard 总览接口，P0

#### 接口

```http
GET /api/v1/dashboard/summary
GET /api/v1/dashboard/trends
GET /api/v1/dashboard/recent-events
GET /api/v1/tasks
GET /api/v1/emerging-roles
```

#### 必须返回

总览数据由 `GET /dashboard/summary` 返回。统计口径如下。

- JD 总数、有效数、重复数、企业数、来源数来自治理库。岗位数统计启用岗位，技能数统计技能目录条目。
- `radar` 包含治理 JD 快照的记录数、截止日、候选列表与月度序列。首次观察取同名岗位全部历史中的最早非未来发布日期。仅收录截止日后首次观察、仍有有效最新版招聘且有企业名的岗位。每个候选仅计入一个月份。快照不可读时返回 null，已读取的空快照返回空列表。
- `pending_review_count` 统计处于 submitted 状态的岗位申请。
- `evidence_average` 为在用证据的入库置信分均值，分母为 `evidence_scored`。没有分值时返回 null。
- 暂未关联可复核评测报告的准确率与覆盖率字段返回 null。`last_updated_at` 是最近的岗位版本发布日期。
- `GET /dashboard/trends` 返回相同的月份与计数。快照不可用时返回 503。

#### 验收标准

- Dashboard 能显示指标卡片、趋势、最近新岗位、任务状态。
- 任一子接口失败时，其余接口仍可展示。
- 返回字段名必须与 `API_CONTRACT.md` 一致。

---

### 2.2 数据接入与治理中心，P0

#### 接口

```http
POST /api/v1/datasets/upload
POST /api/v1/ingestion/tasks
GET  /api/v1/tasks
GET  /api/v1/tasks/{taskId}
GET  /api/v1/tasks/{taskId}/events
GET  /api/v1/tasks/{taskId}/logs
POST /api/v1/tasks/{taskId}/cancel
POST /api/v1/tasks/{taskId}/retry
GET  /api/v1/cleaning/reports/{reportId}
```

#### 后端要做

- 文件上传：支持 JSON、CSV、Excel、PDF、Word、TXT。
- 上传校验：文件类型、文件大小、空文件、恶意扩展名。
- 创建任务：返回 `task_id`、`status`、`total_records`、`created_at`。
- 任务进度：支持轮询，后续可升级 SSE。
- 任务操作：取消、重试必须改变状态。
- 清洗报告：返回清洗漏斗统计。

#### 任务状态建议

```text
pending
running
success
failed
cancelled
```

#### 清洗报告字段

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

#### 验收标准

- 前端 `/data/ingestion` 可完成上传、创建任务、查看进度、取消、重试、查看报告。
- 任务 ID 在刷新后仍可查询。
- 后端日志可通过 `request_id` 和 `task_id` 定位。

---

### 2.3 简历解析与人才画像中心，P0

#### 接口

```http
POST   /api/v1/resumes
POST   /api/v1/resumes/{resumeId}/parse
GET    /api/v1/resumes/{resumeId}
GET    /api/v1/resumes/{resumeId}/parse-status
GET    /api/v1/resumes/{resumeId}/profile
PUT    /api/v1/resumes/{resumeId}/profile
POST   /api/v1/resumes/{resumeId}/confirm
DELETE /api/v1/resumes/{resumeId}
```

#### 后端要做

- 支持 PDF / DOC / DOCX 上传。
- 返回 `resume_id`、文件名、创建时间。
- 解析任务异步执行，不阻塞上传接口。
- 输出结构化画像：基本信息、技能、项目、证据、置信度。
- 支持用户确认画像。
- 支持删除简历及其派生结构化数据。

#### 技能结构

```json
{
  "skill_id": "skill_python",
  "name": "Python",
  "proficiency": "advanced",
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

#### 安全要求

- 简历原文不得返回给前端做长期保存。
- 敏感字段要支持脱敏。
- 文件删除后，派生数据也应按策略清理。

#### 验收标准

- 前端 `/resumes` 可上传、解析、展示画像、确认画像。
- 低置信度技能可被前端识别。
- 不需要前端保存简历原文。

---

### 2.4 人岗匹配与差距诊断中心，P0

#### 接口

```http
POST /api/v1/matches
GET  /api/v1/matches/{matchId}
GET  /api/v1/matches/{matchId}/explanation
GET  /api/v1/matches/{matchId}/graph-overlay
```

#### 请求

```json
{
  "resume_id": "resume_001",
  "job_id": "job_001",
  "job_version_id": "job_version_001",
  "target_level": "mid",
  "industry": "intelligent_manufacturing"
}
```

#### 返回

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
  "recommendations": []
}
```

#### 后端要做

- 匹配算法要能读取简历画像、岗位版本和岗位技能权重。
- 每个技能项必须带 `graph_node_id`，用于图谱定位。
- 必备缺口、证据不足、高风险项要明确分组。
- 结果要可解释，不只返回总分。

#### 验收标准

- 前端 `/matching` 可发起匹配并展示分数、维度、技能差距、风险、建议。
- 匹配结果与证据状态一致。
- 缺失技能能关联图谱节点。

---

## 3. P1 任务：岗位发现、演化、图谱、证据闭环

### 3.1 新岗位发现雷达，P1

#### 接口

```http
GET  /api/v1/emerging-roles
GET  /api/v1/emerging-roles/{id}
GET  /api/v1/emerging-roles/{id}/trend
GET  /api/v1/emerging-roles/{id}/similar-jobs
GET  /api/v1/emerging-roles/{id}/evidences
POST /api/v1/emerging-roles/{id}/review
POST /api/v1/emerging-roles/{id}/publish
```

企业新增岗位申请：

```http
GET  /api/v1/role-applications
POST /api/v1/role-applications
GET  /api/v1/role-applications/{id}
POST /api/v1/role-applications/{id}/submit
POST /api/v1/role-applications/{id}/request-evidence
POST /api/v1/role-applications/{id}/approve
POST /api/v1/role-applications/{id}/reject
```

#### 筛选参数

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

#### 后端要做

- 新岗位候选生成。
- 涌现指数计算。
- 相似岗位识别。
- 独立企业数、来源数、有效 JD 数统计。
- 支持证据查看和审核状态流转。

#### 验收标准

- 前端 `/emerging-roles` 可筛选、分页、查看证据、发起审核。
- 每个新岗位都有 evidence 入口。
- 低置信度候选可被前端明显标记。

---

### 3.2 岗位详情与能力演化中心，P1

#### 接口

```http
GET   /api/v1/jobs
GET   /api/v1/jobs/{jobId}
PATCH /api/v1/jobs/{jobId}
GET   /api/v1/jobs/{jobId}/skills
GET   /api/v1/jobs/{jobId}/evidences
GET   /api/v1/jobs/{jobId}/versions
GET   /api/v1/jobs/{jobId}/versions/{versionId}
POST  /api/v1/jobs/{jobId}/publish
GET   /api/v1/evolution/diff
GET   /api/v1/evolution/timeline
GET   /api/v1/evolution/events
GET   /api/v1/evolution/skills/{skillId}/trend
GET   /api/v1/evolution/events/{eventId}/evidences
POST  /api/v1/evolution/reports
```

#### 后端要做

- 岗位版本管理。
- 技能结构、权重、频率、增长率、证据数量。
- 版本差异：新增、增强、弱化、删除、重命名。
- 演化时间线与变化原因。
- 演化报告生成任务。

#### 验收标准

- 前端能完成岗位详情查看。
- 能完成两个版本对比。
- 每个变化可查看证据。

---

### 3.3 岗位能力全景图谱中心，P1

#### 接口

```http
GET /api/v1/graph/panorama
GET /api/v1/graph/subgraph
GET /api/v1/graph/neighbors/{nodeId}
GET /api/v1/graph/search
GET /api/v1/graph/path
GET /api/v1/graph/nodes/{nodeId}
GET /api/v1/graph/relations/{relationId}/evidences
```

#### 图谱返回

```json
{
  "nodes": [
    {
      "id": "job_001",
      "type": "job",
      "name": "算法工程师",
      "status": "active",
      "confidence": 0.96,
      "importance": 0.88,
      "properties": {}
    }
  ],
  "edges": [
    {
      "id": "edge_001",
      "source": "job_001",
      "target": "skill_001",
      "type": "REQUIRES",
      "confidence": 0.94,
      "importance": 0.91,
      "properties": {
        "is_must": true
      }
    }
  ]
}
```

#### 后端要做

- 支持按节点、深度、类型、时间片加载子图。
- 支持搜索定位。
- 支持最短路径或学习路径查询。
- 支持关系证据查询。
- 禁止默认返回全库图谱。

#### 验收标准

- 前端 `/graph` 可加载可视化数据。
- 300 节点内接口响应可接受。
- 连续筛选时不会返回混乱或过期数据。

---

### 3.4 证据审计与人工审核中心，P1

#### 接口

```http
GET  /api/v1/evidences/{id}
GET  /api/v1/relations/{relationId}/evidences
POST /api/v1/relations/{relationId}/approve
POST /api/v1/relations/{relationId}/reject
POST /api/v1/relations/{relationId}/request-evidence
GET   /api/v1/reviews
GET   /api/v1/reviews/{reviewId}
PATCH /api/v1/reviews/{reviewId}
POST  /api/v1/reviews/{reviewId}/approve
POST  /api/v1/reviews/{reviewId}/reject
POST  /api/v1/reviews/{reviewId}/request-evidence
POST  /api/v1/reviews/{reviewId}/defer
```

#### 后端要做

- 证据对象：来源、公司、日期、原文片段、立场、置信度。
- 立场类型：`support`、`against`、`conflict`。
- 审核状态：`pending`、`deferred`、`approved`、`rejected`。
- 审核操作必须写入审计日志。

#### 验收标准

- 前端 `/reviews` 可展示审核列表。
- 通过、驳回、补证、暂缓均能改变后端状态。
- 审核详情能展示支持、冲突、低置信度证据。

---

## 4. P2 任务：企业工作台、成长路径、评测运维

### 4.1 企业 HR / 人才管理工作台，P2

#### 接口

```http
POST /api/v1/enterprise/jd/analyze
GET  /api/v1/enterprise/candidates/ranking
GET  /api/v1/enterprise/capability-models/{roleId}
PUT  /api/v1/enterprise/capability-models/{modelId}
POST /api/v1/enterprise/capability-models/{modelId}/submit-review
POST /api/v1/enterprise/reports/talent-analysis
GET  /api/v1/enterprise/reports/{reportId}
```

#### 后端要做

- 企业 JD 标准化分析。
- 候选人排序。
- 企业岗位能力模型维护。
- 提交专家审核。
- 人才分析报告生成。

#### 验收标准

- 前端 `/enterprise` 可分析 JD、展示候选人排序、维护能力模型、生成报告。

---

### 4.2 职业成长与学习路径中心，P2

#### 接口

```http
POST /api/v1/path-plans
GET  /api/v1/path-plans/{planId}
POST /api/v1/path-plans/{planId}/simulate
POST /api/v1/path-plans/{planId}/recalculate
GET  /api/v1/path-plans/{planId}/adjacent-jobs
```

#### 后端要做

- 根据简历、岗位、周期、每周投入生成学习路径。
- 输出阶段、技能、项目、依赖、预计分数提升。
- 支持技能 ROI 模拟。
- 支持相邻岗位推荐。

#### 验收标准

- 前端 `/career-path` 可展示学习路径和技能收益模拟。
- 支持 4/8/12 周预测。
- 每个推荐路径有依赖关系。

---

### 4.3 系统评测与运维管理中心，P2

#### 接口

```http
POST /api/v1/evaluations
GET  /api/v1/evaluations
GET  /api/v1/evaluations/{evaluationId}
GET  /api/v1/evaluations/{evaluationId}/metrics
GET  /api/v1/evaluations/{evaluationId}/errors
POST /api/v1/evaluations/{evaluationId}/export
GET  /api/v1/health
GET  /api/v1/system/agents
GET  /api/v1/system/services
GET  /api/v1/system/metrics
GET  /api/v1/system/logs
```

#### 后端要做

- 评测任务创建、查询、指标、错误案例、报告导出。
- 系统服务状态、Agent 状态、日志、指标。
- 数据源、模型版本、提示词版本、权限用户、审计日志。

#### 验收标准

- 前端 `/evaluation` 和 `/system` 可显示真实运维数据。
- 服务异常时 Dashboard 能感知。
- 日志可按 request_id / task_id 查询。

---

## 5. 建议里程碑

### 里程碑 1：可联调底座，P0

目标：前端 `VITE_USE_MOCK=false` 后，核心页面能访问真实接口。

范围：

- 通用响应体、错误体、分页。
- Dashboard。
- 数据上传与任务。
- 简历上传与解析。
- 人岗匹配。

验收命令：

```bash
cd frontend
VITE_USE_MOCK=false pnpm dev
```

人工验收：

- `/login`
- `/dashboard`
- `/data/ingestion`
- `/resumes`
- `/matching`

---

### 里程碑 2：岗位知识闭环，P1

目标：新岗位、岗位演化、图谱、证据审计能串起来。

范围：

- 新岗位发现。
- 岗位详情与版本。
- 图谱子图与关系证据。
- 审核中心。

人工验收：

- `/emerging-roles`
- `/jobs/:jobId`
- `/evolution`
- `/graph`
- `/reviews`

---

### 里程碑 3：管理与增长闭环，P2

目标：企业、学习路径、评测运维补齐。

范围：

- 企业人才工作台。
- 学习路径。
- 评测中心。
- 系统运维。

人工验收：

- `/enterprise`
- `/career-path`
- `/evaluation`
- `/system`

---

## 6. 数据库与模型建议

后端至少需要以下核心实体：

```text
Dataset
IngestionTask
CleaningReport
DuplicateGroup
Evidence
EmergingRole
RoleApplication
Job
JobVersion
Skill
GraphNode
GraphEdge
Resume
ResumeProfile
MatchResult
PathPlan
Review
Evaluation
AuditLog
SystemMetric
```

推荐存储拆分：

- 结构化业务数据：PostgreSQL / MySQL。
- 图谱数据：Neo4j / NebulaGraph / AGE，或先用关系表模拟。
- 文件对象：本地对象存储 / S3 / MinIO。
- 任务队列：Celery / RQ / BullMQ / Dramatiq。
- 缓存与进度：Redis。

---

## 7. 后端 Definition of Done

一个后端接口或模块完成，必须满足：

- 与 `docs/API_CONTRACT.md` 字段一致。
- 返回统一 `ApiResponse<T>`。
- 有 OpenAPI 文档。
- 有单元测试或接口测试。
- 有错误响应测试。
- 有 request_id 日志。
- 不返回真实敏感数据。
- 文件上传有大小和类型限制。
- 长任务支持查询状态。
- 前端关闭 Mock 后可联调通过。
