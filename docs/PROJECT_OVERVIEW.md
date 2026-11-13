# RolePulse 项目说明

> 仓库名：`jobgraph-kg`
> 产品名：RolePulse
> 当前定位：可本地运行的岗位能力知识图谱与人才决策原型系统
> 本文基于当前代码、数据库迁移和 Docker 运行状态整理。

## 1. 项目解决什么问题

RolePulse 面向普通求职者、企业 HR 和专家管理员，把岗位、职责、技能、证据、简历和学习资源连接起来，形成“岗位变化发现—证据验证—人岗诊断—职业成长—人工审核”的业务闭环。

它不只是展示一张知识图谱，而是尝试回答：

- 市场上正在出现哪些新岗位；
- 岗位职责和技能要求如何随版本、时间和行业变化；
- 某个岗位结论由哪些 JD、企业和原文摘录支持；
- 候选人的简历与目标岗位匹配程度如何；
- 当前缺少哪些必备技能，哪些技能只是证据不足；
- 应该按什么顺序补齐能力，预计能提升多少匹配度；
- 企业如何提交新岗位，专家如何审核并发布可信图谱版本。

当前版本适合：

- 本机 Docker 部署；
- 产品演示和竞赛展示；
- 前后端联调；
- 知识图谱 Schema 验证；
- 数据治理、简历解析和匹配流程继续开发。

它尚不能直接等同于生产级招聘 SaaS。部分模块仍使用种子数据、进程内存状态、规则回退或占位接口。

## 2. 核心业务闭环

```mermaid
flowchart LR
    A["JD、企业招聘页和人工上传数据"] --> B["解析、标准化、清洗和去重"]
    B --> C["时效性和证据治理"]
    C --> D["新岗位发现和岗位版本分析"]
    D --> E["岗位能力知识图谱"]
    E --> F["简历解析和人才画像"]
    F --> G["人岗匹配与差距诊断"]
    G --> H["学习路径和职业迁移模拟"]
    H --> I["企业申请与专家审核"]
    I --> D
```

### 2.1 岗位数据治理链

```text
上传或采集数据
→ 原始 JD 解析
→ 规则或星火标准化
→ 字段清洗
→ 批次内去重
→ LLM 路径可选 PostgreSQL 历史候选增量去重，未启用或读取失败时退回内存候选
→ 时效性和质量评分
→ 规则路径生成内存记录和报告；LLM 路径还会生成阶段文件与候选图谱
```

规则治理路径主要在进程内存中生成记录和报告；LLM 治理路径会在 `Data/<task_id>/` 下写入 `raw`、`normalized`、`cleaned`、`governed`、`graph` 和 `reports` 等完整阶段产物。

当前普通数据接入服务的任务列表、进度和日志仍主要保存在 Python 进程内存中。后端重启后，LLM 路径已经写入 `Data/` 的文件仍在，但内存任务状态不会自动恢复；纯规则路径的记录和报告也不会恢复。

### 2.2 新岗位与图谱治理链

```text
企业新增岗位申请或治理候选
→ 提交岗位定义、证据说明和自报数量
→ 专家管理员要求企业补证、驳回或通过
→ 创建图谱草稿
→ 编辑岗位、职责、技能、证据和关系
→ 结构与语义校验
→ 显式发布版本
```

“申请通过”和“图谱发布”是两个不同步骤。申请通过只创建草稿，草稿必须在图谱治理页面校验并发布后，才成为正式版本。

### 2.3 求职者链

```text
注册或登录
→ 上传 PDF、DOC 或 DOCX 简历
→ 文本提取和可选 OCR
→ 生成结构化人才画像
→ 用户逐项检查并确认
→ 选择目标岗位
→ 生成匹配结果
→ 查看能力缺口、证据和风险
→ 生成成长路径并模拟提升
```

匹配结果区分：

- 已满足技能；
- 部分满足技能；
- 缺失技能；
- 证据不足技能；
- 高风险必备项；
- 可迁移技能；
- 风险与改进建议。

### 2.4 企业人才决策链

项目设计的企业闭环为：

```text
企业 JD
→ 标准化分析
→ 岗位能力模型
→ 候选人匹配与排序
→ 人才报告
→ 能力模型送审或新岗位申请
```

当前这条链只有部分功能已经真实打通。新增岗位申请与管理员审核可用；企业 JD 分析、能力模型编辑送审、报告文件导出和租户隔离仍存在实现缺口，详见“当前实现边界”。

## 3. 用户角色与实际页面权限

系统当前启用三种角色：

| 后端角色 | 前端角色 | 登录后首页 | 主要能力 |
|---|---|---|---|
| `ROLE_USER` | `candidate` | `/resumes` | 简历解析、画像确认、匹配、成长路径、图谱浏览 |
| `ROLE_HR` | `enterprise_admin` | `/enterprise` | 企业工作台、岗位申请、数据治理、岗位洞察、简历与匹配 |
| `ROLE_ADMIN` | `admin` | `/admin` | 申请审核、图谱治理、版本发布、岗位洞察 |

普通用户可以自行注册。注册请求不接受角色字段，后端固定创建 `ROLE_USER`。

HR 和管理员由后端环境变量初始化。登录页只区分个人账号和机构账号，机构账号的实际角色由数据库决定，前端不能自行提升权限。

实际页面权限：

| 页面 | 求职者 | 企业 HR | 管理员 |
|---|:---:|:---:|:---:|
| 简历解析 `/resumes` | ✓ | ✓ | — |
| 人岗匹配 `/matching` | ✓ | ✓ | — |
| 成长路径 `/career-path` | ✓ | — | — |
| 图谱 `/graph`、岗位详情 | ✓ | ✓ | ✓ |
| 企业工作台、岗位申请 | — | ✓ | — |
| Dashboard、数据接入、岗位雷达、演化 | — | ✓ | ✓ |
| 专家治理台、审核、图谱治理 | — | — | ✓ |
| 评测中心、系统状态 | — | — | ✓，但真实后端仍为占位 |

前端路由守卫负责页面跳转和隐藏，但前端守卫不是安全边界。当前只有部分关键后端接口完成了角色验证，生产前仍需进行完整的 API RBAC 审计。

## 4. 技术架构

```mermaid
flowchart TB
    Browser["浏览器"]

    subgraph Compose["Docker Compose"]
        Frontend["Nginx + Vue 3"]
        Backend["FastAPI 单 Worker"]
        Postgres["PostgreSQL 16"]
        Neo4j["Neo4j 5 图数据库"]
    end

    GraphIndex["SQLite 图谱本地索引（非业务库）"]
    GraphFiles["知识图谱 JSON"]
    TaskFiles["Data/ 治理产物"]
    ResumeFiles["简历文件目录"]
    Spark["星火大模型，可选外部服务"]

    Browser -->|HTTP| Frontend
    Frontend -->|同源代理 /api| Backend
    Backend --> Postgres
    Backend --> GraphIndex
    Backend --> GraphFiles
    Backend --> TaskFiles
    Backend --> ResumeFiles
    Backend --> Neo4j
    Backend -.配置凭证.-> Spark
```

### 4.1 前端

前端使用：

- Vue 3；
- TypeScript；
- Vite；
- Vue Router；
- Pinia；
- Element Plus；
- Axios；
- ECharts；
- Vitest 与 Playwright。

页面、API、Store、组件和类型采用分层组织。Docker 构建时设置：

```text
VITE_USE_MOCK=false
VITE_API_BASE_URL=/api/v1
```

因此 Docker 默认连接真实 FastAPI，而不是前端 Mock。源码开发时可以启用 Mock 做界面演示，但 Mock 中可展示不代表真实接口已经完成。

### 4.2 Nginx

Nginx 负责：

1. 提供 Vue 构建后的静态文件；
2. 为 Vue Router 提供 SPA 回退；
3. 将 `/api/`、`/docs` 和 `/redoc` 代理给 FastAPI；
4. 让浏览器通过同源请求携带 HttpOnly Cookie。

当前 Nginx 上传上限为 20 MiB，API 读写超时为 180 秒。前端数据接入页面允许 30 MB，但后端没有对应的显式 30 MB 限制；走推荐的 5173 入口时实际不能超过 Nginx 上限。

当前配置没有 HTTPS、证书管理、WAF、限流和生产安全响应头，只适合本机或受控网络。

### 4.3 FastAPI 后端

后端主要使用：

- FastAPI、Pydantic、SQLAlchemy；
- Argon2id 密码哈希；
- PostgreSQL、SQLite 图谱本地索引；
- PyMuPDF、pdfplumber、python-docx、LibreOffice；
- RapidOCR 与 ONNX Runtime；
- Playwright、Chromium 和 Node.js；
- Neo4j Python Driver；
- 星火大模型 HTTP 或 WebSocket 客户端。

后端职责包括认证、简历解析、人才画像、匹配、成长路径、岗位申请、审核、JD 治理、图谱版本治理以及大模型和 Neo4j 接入。

Compose 当前只启动一个 Uvicorn worker，因为部分后台任务和状态保存在进程内存。简单增加 worker 会导致不同进程之间看不到同一份任务状态。

### 4.4 Docker 的边界

Docker 负责运行环境、网络、健康检查、启动顺序和卷挂载。它不会自动完成：

- 旧 SQLite 历史数据迁移（已完成）；
- JSON 图谱到 Neo4j 的导入；
- PostgreSQL `core` 到 `rag` 的索引；
- 数据备份；
- 公网 HTTPS；
- 多租户权限隔离。

## 5. 数据库和文件存储分工

这是理解当前项目最重要的部分。RolePulse 的业务数据与治理数据统一进入 PostgreSQL；JSON、文件目录、Neo4j 和 SQLite 图谱索引各自承担非业务数据库用途。

| 存储 | 当前主要用途 | 默认使用 |
|---|---|:---:|
| PostgreSQL `public` | 认证、会话、简历元数据、画像、岗位、匹配、成长路径和岗位申请等主业务运行数据 | ✓ |
| PostgreSQL `core` | 数据源、治理后的 JD、清洗报告、重复簇、证据及图谱结构化表 | ✓ |
| PostgreSQL `ops` | 治理任务、事件、日志、产物、LLM 调用和审计结构 | ✓ |
| PostgreSQL `rag` | RAG 文档、分块、索引任务和查询审计结构 | ✓ |
| SQLite | 知识图谱 v2.0 文档的本地索引与历史 SQLite 备份；不参与业务运行 | 否 |
| JSON 图谱 | 当前图谱 API 的默认读取、草稿编辑和版本发布 | ✓ |
| `Data/` | LLM 治理流水线各阶段文件和报告；规则路径只创建任务目录 | 部分流程 |
| 简历目录 | 用户上传的原文件 | ✓ |
| Neo4j | 图谱镜像、导入目标和补充查询存储 | ✓ |

### 5.1 PostgreSQL：统一主业务运行库

Docker 中的业务数据库地址由 Compose 按 `POSTGRES_*` 自动生成：

```text
postgresql+psycopg2://jobgraph:***@postgres:5432/jobgraph_kg
```

当前 SQLAlchemy 模型包括：

- 用户、会话和登录审计；
- 企业新增岗位申请；
- 简历和简历解析任务；
- 人才画像、技能目录和画像修订；
- 岗位和岗位版本；
- 匹配结果；
- 企业 JD 分析、能力模型和人才报告；
- 技能关系、学习资源、成长路径和模拟结果。

所以登录账号、简历元数据、画像、匹配和成长路径都在 PostgreSQL；仅简历原文件仍在
受控文件目录中，避免将个人文件字节存入关系数据库。旧 SQLite 文件保留为历史备份，
不得再启动为业务主库。

### 5.2 PostgreSQL `core`：治理核心数据

`core` schema 主要设计和保存：

- 数据源和来源分类树；
- 数据集与原始来源文档；
- 标准化 JD；
- 清洗报告；
- 重复簇及成员；
- 独立证据簇和证据条目；
- 知识图谱快照；
- 岗位、版本、技能、职责和关系；
- 通用图节点与图边。

当前代码已经支持：

- 在开启治理存储后，将部分 LLM 数据更新任务快照写入 `core` 和 `ops`；
- 从 `core.normalized_jds` 读取候选，辅助跨批次增量去重。

它并不是所有前端业务的统一主库，默认图谱 API 也不从这些结构化图谱表读取。

### 5.3 PostgreSQL `ops`：运行和审计结构

`ops` schema 包含：

- 接入任务；
- 任务事件；
- 任务日志；
- 阶段产物索引；
- 大模型运行记录；
- 审计日志。

当前只有部分 LLM 更新流程会写入任务快照。普通数据治理服务仍有大量状态保存在内存中，因此“数据库中建了任务表”不等于所有任务已经可恢复。

### 5.4 PostgreSQL `rag`：尚未形成完整服务的派生层

迁移 `005_init_rag_schema.sql` 已定义：

- `rag.settings`；
- `rag.documents`；
- `rag.chunks`；
- `rag.source_state`；
- `rag.index_jobs`；
- `rag.query_audit`；
- 相关目录和健康视图。

当前没有完整 RAG 索引器和统一检索 API，也不会自动把 `core`、JSON 图谱或项目文档写入 `rag`。

当前 PostgreSQL 未使用 `pgvector`，迁移中的 embedding 字段是 `DOUBLE PRECISION[]`。建表成功不能理解为 RAG 已经上线。

### 5.5 JSON：当前运行时的默认知识图谱版本存储

当前图谱版本接口默认读写：

```text
backend/data/knowledge-graphs/*.json
```

一份图谱文档通常包含：

- `schema_version`；
- `graph_id`；
- `version_meta`；
- `role`；
- `responsibilities`；
- `skills`；
- `requirements`；
- `prerequisites`；
- `responsibility_skills`；
- `related_roles`；
- `evidences`；
- `emerging_metrics`。

管理员可以编辑草稿；已发布版本不可原地修改，应从发布版创建下一版本草稿。Docker 通过宿主机绑定挂载保存这些 JSON，因此重建镜像不会删除它们。

### 5.6 `Data/`：阶段产物而不是任务数据库

LLM 治理路径使用 `Data/<task_id>/` 保存：

- 原始采集或上传内容；
- 标准化结果；
- 清洗结果；
- 批内和增量去重结果；
- 数据库字段对齐记录；
- 图谱候选；
- 治理报告。

纯规则路径当前只创建任务目录，治理记录与报告仍留在内存，不会写出上述完整文件。已有文件适合审计、复查和重新入库，但不会自动恢复内存任务进度。

### 5.7 Neo4j：默认启动的图数据库

Neo4j 默认随根目录 Docker Compose 启动，可用于：

- 导入通过校验的 JSON 图谱；
- 在星火同步后镜像新图谱；
- 在明确开启同步时作为图查询的补充来源。

以下行为不会自动发生：

- 启动 Neo4j 不会导入现有 JSON；
- Neo4j 不会自动读取 PostgreSQL 图谱表；
- 当前默认图谱 API 仍优先读取本地 JSON；
- 对 `GET /graph/knowledge-graphs/{graph_id}` 而言，若本地 JSON 图谱缺失，后端会尝试从 Neo4j 的 `payload_json` 兜底读取。

## 6. 四类数据流

### 6.1 注册和登录

```text
账号、密码和登录类型
→ 后端标准化账号
→ Argon2id 验证密码
→ 创建随机会话 Token
→ PostgreSQL 保存会话 Token 哈希
→ 浏览器保存 HttpOnly Cookie
→ 后续同源 API 自动携带 Cookie
```

### 6.2 简历到成长路径

```text
简历原文件
→ 简历命名卷
→ 文本提取 / LibreOffice / OCR
→ PostgreSQL 人才画像
→ 用户确认
→ PostgreSQL 匹配结果
→ PostgreSQL 成长路径和模拟
```

简历、画像、匹配和成长路径绑定当前用户 ID。跨账号资源访问会按不存在处理。

### 6.3 JD 数据治理

```text
上传文件或网站采集
→ 内存任务状态
→ 清洗、去重和时效性
→ 规则路径生成内存记录和报告，LLM 路径写入完整 Data/ 阶段文件
→ 可选 PostgreSQL core/ops 快照
→ 在 Data/ 中生成图谱候选，不会自动发布到默认图谱库
```

治理数据入 PG 后，可在全景图谱页使用“机构图谱同步”接入默认图谱库：

```text
PostgreSQL core.normalized_jds
→ 当前 taxonomy 下已审核的主岗位归属 + core.roles
→ 来源合规、有效、最新版、未丢弃记录门禁
→ 选定模型总结与专业技能二次复核
→ 严格校验的不可变 v2.0 JSON 草稿
→ SQLite 展示索引 + Neo4j 镜像
→ 图谱页面（正式发布仍需人工审核）
```

`KNOWLEDGE_GRAPH_SYNC_SOURCE` 可设为 `auto / postgresql / file`，Docker 默认读 PG。
数据库读取失败不会使用旧 JSON 兜底。治理落库与图谱同步仍是两个独立任务，
新增 JD 不会自动触发付费模型调用。历史图谱与 PG 标准岗位的持久 ID 绑定保存在
图谱目录 `.sync/source-role-bindings.json`，备份时必须保留该子目录。

如果页面使用默认 LLM 标准化，必须配置星火；开发人员也可通过 API 关闭 LLM 标准化并走规则流程。

### 6.4 图谱版本

```text
岗位申请或治理结果
→ JSON 草稿
→ 管理员修改和校验
→ JSON 发布版本
→ 前端图谱投影
→ 同步 Neo4j
```

## 7. 认证与安全机制

当前已实现：

- Argon2id 密码哈希；
- 邮箱或手机号标准化；
- HMAC 账号查询哈希；
- HttpOnly、SameSite=Lax Cookie；
- 普通会话和“记住我”会话；
- 登录失败次数限制与临时锁定；
- 登录审计；
- 多会话查看和撤销；
- 普通注册固定为 `ROLE_USER`；
- 唯一启用管理员维护；
- 简历、匹配和成长路径的用户所有权校验；
- 新岗位审核和图谱写操作的管理员角色校验。

`AUTH_LOOKUP_SECRET` 必须使用足够长的随机值并长期保持稳定。直接更换会使已有账号无法按原查询哈希找到，生产轮换需要配套迁移。

当前安全边界仍不完整：

- 多个 Dashboard、数据治理、企业和图谱同步接口主要依赖前端隐藏，缺少统一后端 RBAC；
- 图谱列表和读取没有统一过滤已发布状态，非管理员可能读到草稿；
- 图谱同步任务没有管理员依赖；
- 企业候选排行未按 `enterprise_id` 完成严格租户隔离；
- 部分页面存在前端提示与实际后端动作不一致。

因此当前系统只应运行在本机或受控演示环境。

## 8. 知识图谱模型

当前图谱采用“一个标准岗位、多个内容版本”的模型：

```text
Role
├── Responsibility
├── Skill
├── Requirement
├── Prerequisite
├── Responsibility-Skill
├── Related Role
├── Evidence
└── Emerging Metrics
```

主要对象含义：

| 对象 | 含义 |
|---|---|
| `Role` | 标准岗位定义 |
| `Responsibility` | 岗位负责什么工作 |
| `Skill` | 完成工作需要的能力、工具或框架 |
| `Requirement` | 技能的等级、重要性、必需性和证据 |
| `Prerequisite` | 学习目标技能前需要掌握的能力 |
| `Responsibility-Skill` | 职责与技能的对应关系 |
| `Related Role` | 相似岗位、迁移方向或演化来源 |
| `Evidence` | 支撑职责、要求或变化的来源摘录 |
| `Emerging Metrics` | 新岗位增长、独立来源和置信度指标 |

JSON 图谱的创建、草稿保存和发布路径会执行 Pydantic 结构校验和语义校验，检查 ID、版本、引用关系、技能等级、证据引用以及前置关系等一致性。

证据应保存短摘录和来源定位，不应把完整 JD 或个人敏感信息复制进图谱。

## 9. 主要 API 与真实实现判断

统一前缀：

```text
/api/v1
```

主要接口组：

| 接口组 | 用途 | 当前状态概览 |
|---|---|---|
| `/auth` | 注册、登录、退出和会话 | 已实现 |
| `/dashboard` | 总览指标 | 已实现，含演示/派生数据 |
| `/datasets`、`/ingestion`、`/tasks`、`/cleaning` | 上传与治理 | 已实现，部分状态在内存 |
| `/llm-updates` | 多来源 LLM 更新 | JD 主链已实现并依赖星火和外部站点；Evidence 链尚未接通 |
| `/emerging-roles` | 新岗位雷达 | 已实现，主要基于种子/演示数据 |
| `/role-applications` | 企业岗位申请 | 已实现 |
| `/jobs`、`/evolution` | 岗位版本和演化 | 已实现，部分 AI 使用回退 |
| `/graph/knowledge-graphs` | JSON 图谱版本治理 | 读写和发布已实现 |
| `/resumes` | 简历和画像 | 已实现 |
| `/matches` | 匹配和解释 | 已实现 |
| `/path-plans` | 成长路径和模拟 | 已实现 |
| `/enterprise` | 企业工作台接口 | 部分实现，前端联调有缺口 |
| `/reviews` | 岗位申请审核 | 已实现 |
| `/evaluations`、`/system` | 评测和运维 | 后端仍为 501 占位 |

运行时文档：

- Swagger：`/docs`
- ReDoc：`/redoc`
- OpenAPI：`/api/v1/openapi.json`

`docs/API_CONTRACT.md` 同时包含已实现接口和规划合同。判断接口是否可用时，应以运行中的 Swagger、路由代码和实际请求结果为准。

## 10. 项目目录

```text
jobgraph-kg/
├── backend/
│   ├── app/
│   │   ├── api/                   # FastAPI 路由和权限依赖
│   │   ├── commands/              # 图谱存储等命令
│   │   ├── core/                  # 环境配置
│   │   ├── db/                    # PostgreSQL 会话与 Neo4j 连接
│   │   ├── domain/                # SQLAlchemy 领域模型
│   │   ├── integrations/          # 星火、存储和外部服务
│   │   ├── repositories/          # PostgreSQL、SQLite 图谱索引、JSON、Neo4j 访问
│   │   ├── schemas/               # Pydantic 模型
│   │   └── services/              # 业务服务
│   ├── data/
│   │   ├── seed/                  # 岗位、技能和学习资源种子
│   │   └── knowledge-graphs/      # 默认 JSON 图谱
│   ├── tests/
│   ├── Dockerfile
│   └── requirements.txt
├── frontend/
│   ├── public/
│   ├── src/
│   │   ├── api/                   # 前端 API 封装
│   │   ├── components/            # 公共组件
│   │   ├── layouts/               # 工作台布局
│   │   ├── mocks/                 # Mock 数据
│   │   ├── router/                # 路由与角色守卫
│   │   ├── stores/                # Pinia 状态
│   │   ├── types/                 # TypeScript 类型
│   │   └── views/                 # 页面
│   ├── tests/
│   ├── Dockerfile
│   └── nginx.conf
├── Storage/
│   ├── migrations/                # PostgreSQL core、ops、rag 迁移
│   ├── DATABASE_DESIGN.md         # core/ops 设计
│   └── RAG_DATABASE_DESIGN.md     # rag 设计
├── Data/                           # 治理任务阶段产物
├── docs/                           # 产品、API、图谱和使用文档
├── scripts/                        # Windows 本地启动脚本
├── docker-compose.yml
├── .env.example
└── README.md
```

## 11. Docker 持久化关系

| 数据 | 持久化位置 |
|---|---|
| PostgreSQL | 外部卷 `storage_jobgraph_postgres_data` |
| SQLite 图谱索引 | 宿主机 `backend/data/knowledge-graph-index.db` |
| 上传简历 | 宿主机 `backend/storage/resumes` |
| 图谱 JSON | 宿主机 `backend/data/knowledge-graphs` |
| 治理阶段产物 | 宿主机 `Data` |
| Neo4j 数据 | 命名卷 `jobgraph_neo4j_data` |
| Neo4j 日志 | 命名卷 `jobgraph_neo4j_logs` |

停止容器不会删除这些数据；删除卷或宿主机绑定目录会导致相应数据丢失。

PostgreSQL 的治理与业务表统一由 `backend-migrate` 执行 Alembic 版本链。已有卷新增迁移后，必须先备份，再运行 `docker compose --env-file .env run --rm backend-migrate`。

## 12. 当前实现状态

### 12.1 已真实打通的主要能力

- 个人注册、个人/机构登录和 Cookie 会话恢复；
- 会话查看、撤销、失败锁定和审计；
- 简历上传、文件签名检查、所有权隔离；
- PDF、DOC、DOCX 文本提取与扫描 PDF 可选 OCR；
- 人才画像生成和技能确认；
- 人岗匹配、差距解释和图谱覆盖数据；
- 成长路径和技能模拟；
- 企业新增岗位申请；
- 管理员要求企业补证、驳回和通过申请；
- JSON 图谱列表、读取、草稿增删改、校验和发布；
- JD 文件上传、规则或 LLM 治理和去重；规则路径生成内存记录与报告，LLM 路径写入完整阶段文件；
- 部分 PostgreSQL 治理快照与增量去重；
- 星火和 Neo4j 基础接入。

### 12.2 以演示或种子数据为主的能力

- Dashboard 的部分规模和趋势指标；
- 新岗位雷达；
- 岗位演化事件和趋势；
- 企业候选人排名；
- 部分人才分析报告；
- Mock 模式系统指标；真实后端接口为 501 占位。

这些页面可以展示业务流程，但不能直接作为真实市场统计或未经复核的招聘结论。

### 12.3 已知功能缺口

- 企业 JD 分析前端发送 `raw_jd`，后端当前要求 `text`，真实模式可能返回 422；
- 企业能力模型滑块编辑的是派生副本，未可靠回写模型；
- 页面“提交专家审核”实际调用保存接口，没有调用 `/submit-review`；
- 企业人才报告主要是 JSON 和页面预览，文件下载未打通；
- 企业候选排行未完成严格的企业租户隔离；
- 企业岗位申请补证后缺少完整的编辑与重新提交流程；
- 简历页面主要支持逐项确认，不是完整画像编辑器；
- LLM 更新的 Evidence 页面调用 `/external-evidence/tasks`，当前后端未注册该路由；
- 数据接入页面默认启用 LLM 标准化且没有关闭开关，未配置星火时任务会失败；
- 图谱同步按钮和同步接口没有完整管理员权限限制；
- 图谱读取接口没有统一过滤草稿版本；
- 评测中心和系统状态后端为 501；
- 系统状态页面中的管理动作只修改前端内存；
- 通用 `panorama`、`subgraph`、邻居、搜索、路径和节点详情图接口仍为 501；
- 通用证据详情和关系审核接口仍为 501；
- RAG 只有数据库结构，没有完整索引和检索服务。

## 13. 星火大模型与采集能力

未配置星火时，普通登录、种子数据、简历本地解析、规则匹配和 JSON 图谱浏览仍能运行。

需要真实星火的功能包括：

- 默认数据接入中的 LLM 标准化；
- 多来源 LLM 数据更新；
- 手工图谱同步；
- 部分岗位演化 AI 分析；
- 简历解析全程使用本地文本提取、OCR（需要时）和规则，不调用模型。

未配置时，这些功能会失败、跳过或使用规则/演示回退。回退结果不能标记为真实模型生成。

外部招聘网站采集还依赖网络、网页结构、Chromium/Playwright、网站访问策略以及数据采集合规要求。仓库中存在采集脚本不代表所有网站能长期稳定抓取。

## 14. 生产部署边界

当前 Compose 面向单机和本地演示。公网或多人使用前，至少需要完成以下工作。

### 14.1 网络与 HTTPS

- 在 Docker 前增加正式 HTTPS 反向代理；
- 配置域名和证书；
- 设置 `AUTH_COOKIE_SECURE=true`；
- 限制 CORS；
- 不直接公开 PostgreSQL、FastAPI 和 Neo4j；
- 增加限流、上传控制和安全响应头。

### 14.2 密钥与容器加固

- 更换全部演示密码；
- 使用密钥管理服务或 Docker Secret；
- 后端改为非 root 用户；
- 使用只读根文件系统和最小 Linux 权限；
- 分离开发、测试和生产账号。

### 14.3 业务数据库

PostgreSQL 已承担主业务数据和治理数据。生产应继续完善：

- 统一数据库迁移与恢复演练；
- 配置连接池和最小权限账号；
- 明确 PostgreSQL、JSON、Neo4j 和 SQLite 图谱索引的权威边界；
- 建立自动备份与恢复演练。

### 14.4 后台任务

当前部分任务使用进程内线程和内存字典。生产应改为：

- 持久化队列和独立 worker；
- 可恢复任务状态；
- 幂等重试、取消和超时；
- 多实例协调；
- 结构化日志与监控。

### 14.5 权限与隐私

- 为所有后端 API 建立统一 RBAC；
- 完成企业租户隔离；
- 对草稿图谱实施读取权限；
- 为简历增加病毒扫描、静态加密、保留和删除策略；
- 对下载、导出、管理员操作和模型调用记录审计。

### 14.6 可观测性

- 接入 API 延迟、错误率和容器监控；
- 监控 PostgreSQL、磁盘和任务队列；
- 建立集中日志与告警；
- 实现真实评测中心和系统状态接口；
- 监控备份是否成功。

## 15. 如何理解当前项目

可以把 RolePulse 当前版本理解为四层：

```text
第一层：可运行的认证、岗位、简历、匹配和成长业务原型
第二层：证据驱动的数据治理与 JSON 知识图谱体系
第三层：PostgreSQL core、ops、rag 的结构化扩展
第四层：Neo4j 镜像层、大模型和生产基础设施
```

其中：

- PostgreSQL 是当前主业务、治理、证据、运维和 RAG 的统一结构化数据库；
- SQLite 只保留知识图谱本地索引和历史备份用途；
- JSON 是当前默认知识图谱存储；
- Neo4j 是默认随 Docker 启动的图数据库镜像层；
- `Data/` 是 LLM 治理流水线的阶段产物，纯规则路径主要状态仍在内存；
- Docker 负责把组件组织成可重复启动的单机环境。

后续开发建议优先完成：统一后端权限、企业租户隔离、任务持久化、企业工作台联调、未实现接口清理、备份恢复与生产安全配置，再扩大 Neo4j 或 RAG 能力。

## 16. 相关文档

- [使用与部署手册](USER_GUIDE.md)
- [API 合同](API_CONTRACT.md)
- [知识图谱 Schema](KNOWLEDGE_GRAPH_SCHEMA.md)
- [前端实现规范](FRONTEND_IMPLEMENTATION_SPEC.md)
- [PostgreSQL 数据库设计](../Storage/DATABASE_DESIGN.md)
- [RAG 数据库设计](../Storage/RAG_DATABASE_DESIGN.md)
- [后端说明](../backend/README.md)
