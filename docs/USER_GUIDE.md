# RolePulse 使用与部署手册

> 仓库名：`jobgraph-kg`
> 产品名：RolePulse
> 适用范围：当前仓库的本机 Docker 部署、角色使用、日常运维与故障排查
> 核对日期：2026-08-13

## 1. 先了解 Docker 在本项目中的作用

Docker 把 RolePulse 需要的 Python、Node.js、Nginx、PostgreSQL、LibreOffice、Chromium 和项目依赖封装在镜像中，并通过 Compose 按正确顺序启动服务。

使用 Docker 后，本机不需要分别安装和配置这些运行环境。它解决的是“环境一致”和“服务编排”问题，不会自动把 SQLite、PostgreSQL、JSON 图谱和 Neo4j 合并成一个数据库，也不会自动备份数据。

默认核心栈包含四个服务：

| 服务 | 作用 | 默认本机地址 |
|---|---|---|
| `frontend` | Nginx 提供 Vue 页面，并代理后端 API | <http://127.0.0.1:5173> |
| `backend` | FastAPI、认证、简历解析、匹配、治理和图谱接口 | <http://127.0.0.1:5172> |
| `postgres` | JD 治理、证据、任务和 RAG 数据结构 | `127.0.0.1:5432` |
| `neo4j` | 图谱镜像层、版本导入和补充查询 | `127.0.0.1:7474` / `127.0.0.1:7687` |

## 2. 系统要求

必须安装：

- Docker Desktop，或支持 Docker Compose v2 的 Docker Engine；
- Git，仅在需要克隆或更新代码时使用。

建议至少预留：

- 8 GB 可用内存；
- 10 GB 可用磁盘空间；
- 可访问 Docker Hub 和 Python/Node 软件源的网络。

检查 Docker：

```bash
docker version
docker compose version
```

本文的 Shell 示例默认面向 macOS/Linux 的 Bash 或 Zsh。Windows PowerShell 中，常用等价命令包括：

```powershell
Copy-Item .env.example .env
New-Item -ItemType Directory -Force backups
Get-NetTCPConnection -LocalPort 5173

$bytes = New-Object byte[] 32
[System.Security.Cryptography.RandomNumberGenerator]::Fill($bytes)
[Convert]::ToHexString($bytes).ToLowerInvariant()
```

Docker 与 Compose 命令本身可直接在 PowerShell 中运行；遇到 `cp`、`mkdir -p`、`lsof`、`$PWD` 或 Shell 重定向时，请使用上面的 PowerShell 语法或 Docker Desktop 自带的终端环境。

## 3. 首次完整部署

以下命令均从项目根目录执行：

进入已克隆的项目根目录，例如：

```bash
cd jobgraph-kg
```

### 3.1 创建环境变量文件

```bash
cp .env.example .env
```

编辑 `.env`，至少配置以下内容：

```dotenv
POSTGRES_DB=jobgraph_kg
POSTGRES_USER=jobgraph
POSTGRES_PASSWORD=1234567890

AUTH_LOOKUP_SECRET=请替换为至少32位且长期保持不变的随机字符串
AUTH_CANDIDATE_ACCOUNT=candidate@rolepulse.cn
AUTH_CANDIDATE_PASSWORD=RolePulse123
AUTH_HR_ACCOUNT=hr@rolepulse.cn
AUTH_HR_PASSWORD=RolePulse123
AUTH_ADMIN_ACCOUNT=expert@rolepulse.cn
AUTH_ADMIN_PASSWORD=RolePulse123

# Neo4j 默认随 Compose 启动；是否镜像图谱由同步开关控制。
NEO4J_USER=neo4j
NEO4J_PASSWORD=请设置一个仅保存在本机.env中的密码
KNOWLEDGE_GRAPH_SYNC_NEO4J=true
```

可以生成一个随机 `AUTH_LOOKUP_SECRET`：

```bash
openssl rand -hex 32
```

注意：

- `.env` 已被 Git 忽略，不要把它提交、粘贴到公开文档或截图中；
- `AUTH_LOOKUP_SECRET` 用于账号查询哈希，已有用户后不要随意更换；
- `1234567890`、`RolePulse123` 只适合当前本地演示，对外部署必须更换；
- 不要把真实星火、Neo4j 或数据库凭证写进 `.env.example`。

### 3.2 处理旧的 Storage 数据库栈

仓库内还有旧的 `Storage/docker-compose.storage.yml`，它只用于单独运行 PostgreSQL。完整系统与旧栈不能同时启动，否则会争用容器名、5432 端口和数据卷。

先检查容器，并在停止旧栈前记录 PostgreSQL 实际挂载的数据卷：

```bash
docker ps -a --filter name=jobgraph-postgres
docker inspect jobgraph-postgres --format '{{range .Mounts}}{{if eq .Destination "/var/lib/postgresql/data"}}type={{.Type}} name={{.Name}} source={{.Source}}{{end}}{{end}}'
```

如果第二条命令输出的卷名是 `storage_jobgraph_postgres_data`，根目录 Compose 可以直接复用它。如果输出的是其他卷名或宿主机目录，先记录结果，不要直接创建同名空卷并启动新栈；应先用 `pg_dump`/`pg_restore` 迁移，或把根目录 `docker-compose.yml` 中外部卷的 `name` 调整为刚刚确认的真实卷名。

如果容器不存在，`docker inspect` 会报错；全新机器可忽略该错误并继续下一节。

如果旧 Storage Compose 仍在运行，应从其配置目录无损停止，且不要加 `-v`：

```bash
docker compose --env-file Storage/.env -f Storage/docker-compose.storage.yml down
```

如果本机没有 `Storage/.env`，先确认旧栈的实际启动方式，再仅停止容器，不要删除数据卷。

### 3.3 创建外部 PostgreSQL 卷

根目录 Compose 显式复用外部卷 `storage_jobgraph_postgres_data`。确认没有其他旧卷需要迁移后，全新机器首次运行前创建一次：

```bash
docker volume create storage_jobgraph_postgres_data
```

`docker volume create` 对已经存在的同名卷不会执行清空操作。

### 3.4 构建并启动

```bash
docker compose --env-file .env build
docker compose --env-file .env up -d
docker compose --env-file .env ps
```

刚启动时服务可能暂时显示 `starting`。等待健康检查完成后再次执行 `docker compose --env-file .env ps`，正常结果应看到 `frontend`、`backend`、`postgres` 和 `neo4j` 都是 `healthy`。

首次构建后端镜像会下载较多依赖，耗时通常明显长于后续构建。

## 4. 访问系统

| 入口 | 地址 |
|---|---|
| 产品首页与登录入口 | <http://127.0.0.1:5173/login> |
| 直接显示登录面板 | <http://127.0.0.1:5173/login?mode=login> |
| Swagger API 文档 | <http://127.0.0.1:5173/docs> |
| ReDoc | <http://127.0.0.1:5173/redoc> |
| OpenAPI JSON | <http://127.0.0.1:5173/api/v1/openapi.json> |
| 健康检查 | <http://127.0.0.1:5173/api/v1/health> |

`/login` 同时是产品落地页，首次打开时可能先看到产品介绍。点击“登录平台”，或使用带 `?mode=login` 的地址进入登录卡片。

### 4.1 当前本机演示账号

如果沿用本项目当前本地 `.env`：

| 身份 | 登录入口 | 账号 | 密码 |
|---|---|---|---|
| 个人求职者 | 个人账号 | `candidate@rolepulse.cn` | `RolePulse123` |
| 企业 HR | 机构账号 | `hr@rolepulse.cn` | `RolePulse123` |
| 专家管理员 | 机构账号 | `expert@rolepulse.cn` | `RolePulse123` |

普通求职者也可以使用“个人账号”自行注册。注册密码至少 8 位，并同时包含大写字母、小写字母和数字。

PostgreSQL 的 `jobgraph / 1234567890 / jobgraph_kg` 是数据库连接信息，不是网页登录账号。

账号初始化规则：上述三个演示系统账号会在后端启动时创建或同步到 `.env` 中的密码。不要把 `admin@rolepulse.cn` 和 `expert@rolepulse.cn` 同时当成专家账号；当前标准专家账号是 `expert@rolepulse.cn`，它对应专家管理员权限。

## 5. 三类用户如何使用

### 5.1 普通求职者

注册或登录后默认进入 `/resumes`。

推荐流程：

1. 在“简历解析”选择保存方式，再上传 PDF、DOC 或 DOCX，单文件最大 15 MiB；
2. 等待安全检查、文本提取和画像解析完成；
3. 检查识别出的技能、项目和证据，对待确认技能逐项点击“确认”；
4. 待确认项归零后点击“确认画像”；
5. 进入“人岗匹配”，选择目标岗位和数据范围，点击“开始匹配”；
6. 查看综合分、各维度分数、缺失技能、证据不足项、风险和建议；
7. 进入“成长路径”，设置 4/8/12 周周期和每周投入，生成学习顺序与技能提升模拟；
8. 在“全景能力图谱”搜索岗位或技能，查看岗位—职责—技能—证据关系。

当前页面主要支持对识别技能做确认，尚未提供完整的技能文本编辑、删除和任意重构界面。

简历保存方式分两类：

- 私有档案：默认保存原文件与解析画像，只有本人可查看、下载和删除。“我的简历档案”可切换历次上传；历史已删除的原文件需要重新上传。
- 加入人才库：本人明确确认后，HR 和专家可查看这份简历的原文件、联系方式与画像；确认画像后可进入候选榜。可随时退出人才库，停止后续访问；删除会清除线上原文件、画像及关联记录。受限备份按保留策略轮换。

求职者可访问：

- `/resumes`
- `/matching`
- `/career-path`
- `/graph`
- `/jobs/:jobId`

求职者不能访问企业 Dashboard、数据治理、岗位演化和管理员页面。

### 5.2 企业 HR

机构登录后默认进入 `/enterprise`。

当前较稳定的使用路径：

1. 在“新增岗位申请”填写岗位定义、行业、场景、职责、技术栈、技能点和证据说明；
2. 提交申请，并在“我的申请”查看 `submitted`、`needs_evidence`、`approved` 或 `rejected` 状态；
3. 在“新岗位雷达”“岗位能力演化”和“全景能力图谱”查看岗位趋势及图谱；
4. 在“数据接入”上传 JD 数据集或粘贴文本，创建治理任务；
5. 如需处理候选人，可使用“简历解析”和“人岗匹配”。

数据接入支持 JSON、CSV、TXT、MD、XLS、XLSX 和文本型 PDF。前端校验上限为 30 MB，但推荐 Docker 入口的 Nginx 当前限制为 20 MiB，因此实际应控制在 20 MiB 以内。扫描 PDF 需要先做 OCR；该数据集上传接口不会自动对扫描 PDF 执行 OCR。

当前数据接入页面默认启用 LLM 标准化，但没有展示关闭开关。未配置星火时，上传仍可完成，创建清洗任务会在 LLM 标准化阶段失败。开发人员可通过 API 将 `use_llm_normalizer=false` 切换为规则处理。

企业工作台当前还有以下边界：

- 企业 JD 分析前后端字段暂不一致，真实后端模式下按钮可能返回 422；
- 能力模型权重滑块当前没有可靠回写，页面“提交专家审核”实际只调用保存接口；
- 人才报告当前主要生成 JSON 数据和页面预览，文件下载链路未打通；
- 候选人排行只展示用户明确选择“保存到人才库”且已确认画像的脱敏候选人；当前尚未完成严格的企业租户隔离，只适合本地演示数据；
- 收到 `needs_evidence` 后，企业补证、编辑并重新提交的完整界面尚未完成。

### 5.3 专家管理员

机构登录后默认进入 `/admin`。

推荐流程：

1. 在“专家治理台”查看待审核岗位、待补证项目、图谱草稿和已发布版本；
2. 在“新岗位审核”打开企业申请，填写意见并选择补证、驳回或通过；
3. “通过”只会生成知识图谱草稿，不会直接发布；
4. 进入“图谱治理”，编辑岗位定义、职责、技能、证据和关系；
5. 校验通过后显式发布版本；
6. 已发布版本保持只读，继续修改时应从发布版创建新草稿。

删除图谱草稿不可恢复，操作前应备份 `backend/data/knowledge-graphs`。

当前“评测中心”和“系统状态”在真实后端模式下仍是占位模块，后端对应接口返回 501；“系统状态”页面中的管理按钮均只修改前端内存并显示提示，不会真正改变服务、用户或数据源。不要把它们作为生产运维入口。

管理员按当前前端权限不能访问简历、匹配和成长路径页面。

## 6. 常用 Docker 命令

### 6.1 查看状态

```bash
docker compose --env-file .env ps
```

### 6.2 查看日志

```bash
docker compose --env-file .env logs -f --tail=100
```

只看某个服务：

```bash
docker compose --env-file .env logs -f --tail=200 backend
docker compose --env-file .env logs -f --tail=200 frontend
docker compose --env-file .env logs -f --tail=200 postgres
```

### 6.3 停止并保留数据

```bash
docker compose --env-file .env down
```

### 6.4 再次启动

```bash
docker compose --env-file .env up -d
```

### 6.5 修改代码后重建

```bash
docker compose --env-file .env up -d --build
```

只重建后端：

```bash
docker compose --env-file .env up -d --no-deps --build --force-recreate backend
docker compose --env-file .env restart frontend
```

第二条命令用于让 Nginx 重新解析新建后端容器的地址，避免短时 502。

### 6.6 检查 Compose 配置

```bash
docker compose --env-file .env config --quiet
```

## 7. 数据保存在哪里

| 数据 | 保存位置 | 删除后的影响 |
|---|---|---|
| PostgreSQL | 外部卷 `storage_jobgraph_postgres_data` | 治理、证据、ops、RAG 结构和数据丢失 |
| PostgreSQL 主业务与治理库 | 外部卷 `storage_jobgraph_postgres_data` | 账号、会话、简历元数据、画像、岗位、匹配、路径和治理数据丢失 |
| 上传简历原文件 | 宿主机 `backend/storage/resumes` | 用户上传文件丢失 |
| 知识图谱 JSON | 宿主机 `backend/data/knowledge-graphs` | 默认图谱版本丢失 |
| LLM 治理阶段产物 | 宿主机 `Data` | 原始、标准化、清洗、报告和图谱产物丢失；规则路径主要状态仍在内存 |
| Neo4j 数据 | 卷 `jobgraph_neo4j_data` | Neo4j 图数据丢失 |
| Neo4j 日志 | 卷 `jobgraph_neo4j_logs` | Neo4j 日志丢失 |

严禁在需要保留数据时执行：

```bash
docker compose --env-file .env down -v
docker volume rm storage_jobgraph_postgres_data
docker system prune --volumes
```

容器镜像可以重建，数据卷和宿主机绑定目录不能随意删除。

## 8. 数据库分工与检查

### 8.1 SQLite 图谱本地索引与历史备份

SQLite 不再承载认证、简历、匹配或岗位主数据。它只用于符合知识图谱规范的本地展示索引
`backend/data/knowledge-graph-index.db`，以及保留的历史 `jobgraph.db` 备份。不得将后端
`BACKEND_DATABASE_URL` 指回 SQLite。

### 8.2 PostgreSQL

PostgreSQL 是唯一运行时业务与治理数据库：`public` 保存认证、简历元数据、画像、岗位、
匹配和成长路径；`core`、`ops`、`rag` 保存治理、任务、审计和检索结构。

进入数据库：

```bash
docker exec -it jobgraph-postgres psql -U jobgraph -d jobgraph_kg
```

列出 schema 和表：

```bash
docker exec jobgraph-postgres psql -U jobgraph -d jobgraph_kg \
  -c "SELECT table_schema, table_name FROM information_schema.tables WHERE table_schema IN ('core','ops','rag') ORDER BY 1,2;"
```

PostgreSQL 的治理与业务表均由 `backend-migrate` 执行同一条 Alembic 版本链。复用旧卷时，升级前先备份，再运行 `docker compose --env-file .env run --rm backend-migrate`；不得依赖 PostgreSQL 初始化目录补跑迁移。

仅修改 `.env` 中的 `POSTGRES_PASSWORD` 也不会自动修改已有数据库角色密码；已有卷需要在 PostgreSQL 内执行密码变更。

### 8.3 安全修改 PostgreSQL 密码

已有数据库建议通过交互式 `psql` 修改密码，避免新密码进入 Shell 历史：

```bash
docker exec -it jobgraph-postgres psql -U jobgraph -d jobgraph_kg
```

进入 `psql` 后执行：

```text
\password jobgraph
\q
```

随后把 `.env` 中的 `POSTGRES_PASSWORD` 更新为同一个新密码，并让 PostgreSQL 容器环境和后端连接串重新加载：

```bash
docker compose --env-file .env up -d --force-recreate postgres backend
docker compose --env-file .env restart frontend
```

不要把密码直接写进 `ALTER ROLE ... PASSWORD '...'` 的终端命令、脚本参数或聊天截图中。

## 9. Neo4j 图数据库

启动：

```bash
docker compose --env-file .env up -d neo4j
docker compose --env-file .env ps neo4j
```

访问：

- Neo4j Browser：<http://127.0.0.1:7474>
- Bolt：`bolt://127.0.0.1:7687`

停止服务：

```bash
docker compose --env-file .env stop neo4j
```

重要说明：

- 启动 Neo4j 不会自动导入现有 JSON 图谱；
- 默认 `KNOWLEDGE_GRAPH_SYNC_NEO4J=true` 时，图谱同步任务会额外镜像到 Neo4j；
- 默认图谱 API 使用 `backend/data/knowledge-graphs/*.json`；
- PostgreSQL 中的治理 JD 可通过全景图谱页“机构图谱同步”生成到默认图谱库。
  Docker 默认从 PG 读取，先按已审核主岗位归属聚合，再通过来源/质量门禁与
  选定模型两阶段复核生成 v2.0 草稿，并刷新 SQLite 展示索引；不会自动发布正式版本。
  无已审核主岗位归属的 JD 应先在岗位归一化流程审核。任务会报告输入、候选、
  排除、新版本和未变化数量。PG 读取失败不会改读旧文件。
  需要旧文件模式时显式配置 `KNOWLEDGE_GRAPH_SYNC_SOURCE=file`；
  图谱生成使用已有星火配置；读取已保存图谱不调用模型。
  图谱任务结果保存在 `.sync/tasks/`，需与图谱一起备份。
- 只有显式执行导入或同步流程后，Neo4j 才会有业务图数据；
- Neo4j 停止会影响图谱兜底读取。

## 10. 可选星火大模型

### 10.1 可选 DeepSeek 简历语义辅助

完整系统可单独为简历解析配置 OpenAI 兼容的 DeepSeek 接口，不会改变岗位治理等功能使用的星火配置。模型在规则解析后只接收尚未被规则锚定的脱敏原文及相邻语境，辅助归类并生成教育、工作、项目、技能等待确认候选。字段与引用必须能在原文中找到，模型候选不会自动确认；接口不可用时继续使用规则结果：

```dotenv
BACKEND_RESUME_LAYOUT_NORMALIZE=true
BACKEND_RESUME_LAYOUT_NORMALIZE_TIMEOUT_SECONDS=30
BACKEND_RESUME_SEMANTIC_ENRICHMENT=true
BACKEND_RESUME_SEMANTIC_TIMEOUT_SECONDS=45
BACKEND_RESUME_LLM_BASE_URL=https://api.deepseek.com/v1
BACKEND_RESUME_LLM_API_KEY=your-deepseek-api-key
BACKEND_RESUME_LLM_MODEL=deepseek-chat
```

版式辅助只在 OCR 文档、章节标题不足或文本布局复杂时调整原文行顺序，并通过逐行完整性校验。姓名、电话、邮箱和身份证号会在请求前遮盖。语义辅助仅处理未归类原文，严格检查分类引用和候选字段；无法溯源的模型内容会被丢弃。未启用或未配置 Key 时，简历解析继续使用本地文本提取、OCR 与规则。

修改后重建后端：

```bash
docker compose --env-file .env up -d --no-deps --build --force-recreate backend
```

启用后，符合触发条件的脱敏简历文本行会发送到 DeepSeek。不要使用未获授权的简历；API Key 只放在本机 `.env`，不要提交到仓库。

推荐 MaaS HTTP 配置：

```dotenv
SPARK_TRANSPORT=http
SPARK_API_BASE_URL=https://maas-api.cn-huabei-1.xf-yun.com/v2
SPARK_API_PASSWORD=APIKey:APISecret
SPARK_MODEL=xsparkx2
```

也可使用 WebSocket：

```dotenv
SPARK_TRANSPORT=websocket
SPARK_APP_ID=your-app-id
SPARK_API_KEY=your-api-key
SPARK_API_SECRET=your-api-secret
```

修改后重建后端：

```bash
docker compose --env-file .env up -d --no-deps --build --force-recreate backend
docker compose --env-file .env restart frontend
```

未配置星火时：

- 登录、种子岗位、JSON 图谱浏览、简历本地解析、规则匹配等仍可使用；
- 简历解析使用本地文本提取、OCR（需要时）和规则，不调用星火；
- 默认启用 LLM 标准化的数据接入任务会失败；
- LLM 数据更新和手工图谱同步会提示未配置；
- 部分 AI 分析可能使用规则或演示回退，不能视为真实模型结果。

手工“同步图谱”还不是开箱即用流程：后端默认读取 `/app/backend/data/governed_jds.json`，仓库中没有这个文件；实际 LLM 治理输出位于 `/app/Data/<task_id>/governed/governed_jds.json`。如需使用同步按钮，应在 `.env` 增加对应容器内绝对路径，例如：

```dotenv
GOVERNED_JDS_PATH=/app/Data/llm_update_xxx/governed/governed_jds.json
```

Compose 已将该变量透传给 backend；修改 `.env` 后按上面的方式重建 backend 并重启 frontend。路径未配置或文件不存在时接口会返回 400；开启 `KNOWLEDGE_GRAPH_SYNC_NEO4J=true` 会让同步任务额外镜像到 Neo4j。

## 11. 备份与恢复建议

只有经过校验并实际演练过恢复的文件才算有效备份。PostgreSQL、简历原文件、JSON 图谱
和 `Data/` 应作为同一批次保存；历史 SQLite 可额外归档，但不再是运行时恢复来源。

| 内容 | 是否必备 | 说明 |
|---|:---:|---|
| PostgreSQL 自定义格式 dump | 是 | 保存 `core`、`ops` 和 `rag` 中的结构化数据 |
| `backend/data/jobgraph.db` | 建议 | 已迁移的历史审计备份，不用于运行时恢复 |
| `backend/storage/resumes` 中的简历原文件 | 是 | 必须与 PostgreSQL 元数据同一批次备份 |
| `backend/data/knowledge-graphs` | 是 | 默认 JSON 图谱版本 |
| `Data` | 是 | LLM 治理阶段文件、候选和报告 |
| `.env` 与外部密钥 | 是 | 应单独加密或存入密钥管理系统 |
| Neo4j 数据卷 | 使用时 | 仅在 Neo4j 中存在不可由 JSON 重新导入的数据时必须备份 |

### 11.1 推荐的核心数据备份流程

下面的 Bash/Zsh 脚本每次生成唯一时间戳目录，目标已存在时立即拒绝覆盖；任一步骤失败或被中断时，`EXIT` 兜底会尝试恢复 backend 和 frontend。脚本会在全部核心文件复制完成前暂停应用写入，因此属于单机应用一致性备份，但它不是 PostgreSQL 和文件系统之间的事务级原子快照。

```bash
(
  set -euo pipefail

  backup_stamp="$(date +%Y%m%d-%H%M%S)"
  backup_dir="$PWD/backups/$backup_stamp"
  pg_tmp="/tmp/jobgraph_kg_${backup_stamp}.dump"

  [ ! -e "$backup_dir" ] || { echo "backup target already exists: $backup_dir"; exit 1; }
  mkdir -p "$backup_dir"

  backend_was_running="$(docker inspect -f '{{.State.Running}}' jobgraph-backend 2>/dev/null || printf false)"
  frontend_was_running="$(docker inspect -f '{{.State.Running}}' jobgraph-frontend 2>/dev/null || printf false)"

  restore_services() {
    docker exec jobgraph-postgres rm -f "$pg_tmp" >/dev/null 2>&1 || true
    [ "$backend_was_running" = true ] && docker compose --env-file .env up -d backend >/dev/null 2>&1 || true
    [ "$frontend_was_running" = true ] && docker compose --env-file .env up -d frontend >/dev/null 2>&1 || true
  }
  trap restore_services EXIT
  trap 'exit 130' INT
  trap 'exit 143' TERM

  [ "$frontend_was_running" = true ] && docker compose --env-file .env stop frontend || true
  [ "$backend_was_running" = true ] && docker compose --env-file .env stop backend || true

  docker exec jobgraph-postgres pg_dump -U jobgraph -d jobgraph_kg -Fc -f "$pg_tmp"
  docker exec jobgraph-postgres test -s "$pg_tmp"
  docker exec jobgraph-postgres pg_restore --list "$pg_tmp" >/dev/null
  docker cp "jobgraph-postgres:$pg_tmp" "$backup_dir/jobgraph_kg.dump"

  cp -R backend/storage/resumes "$backup_dir/resumes"
  cp -R backend/data/knowledge-graphs "$backup_dir/knowledge-graphs"
  cp -R Data "$backup_dir/Data"

  test -s "$backup_dir/jobgraph_kg.dump"

  [ "$backend_was_running" = true ] && docker compose --env-file .env up -d backend || true
  [ "$frontend_was_running" = true ] && docker compose --env-file .env up -d frontend || true
  docker exec jobgraph-postgres rm -f "$pg_tmp"
  trap - EXIT INT TERM

  echo "backup completed: $backup_dir"
)
```

即使脚本失败，也要执行 `docker compose --env-file .env ps` 确认服务已经恢复。若有其他程序直接写 PostgreSQL 或宿主机目录，也必须在快照期间暂停。

PowerShell 应使用唯一目录并用 `try/finally` 按备份前状态恢复服务，不要逐行照搬 Bash 的 `trap`、`$PWD` 和重定向语法。

### 11.2 校验备份

PostgreSQL 至少应能列出归档目录：

```bash
docker run --rm -v "$PWD/backups/20260813-120000:/backup:ro" postgres:16 \
  pg_restore --list /backup/jobgraph_kg.dump >/dev/null

```

把示例时间戳替换为实际备份目录。重要环境还应定期把 PostgreSQL dump 恢复到新建测试数据库，并核对表数和关键记录。历史 SQLite 备份如需保留，可额外执行完整性检查，但不作为运行时恢复来源。

上传简历包含个人敏感信息，备份必须加密并限制访问。`.env`、星火凭证、数据库密码和 Neo4j 密码应保存到密码管理器、企业密钥服务或加密归档中，不要把明文 `.env` 放入普通网盘或 Git。

`Data/` 主要保存 LLM 治理路径的完整阶段文件；纯规则治理的记录和报告目前仍主要在内存中，备份 `Data/` 不能把它们补回来。

### 11.3 Neo4j

默认 JSON 图谱通常可以重新导入 Neo4j。只有 Neo4j 已启用且含独有数据时，才运行下列独立快照；脚本失败或中断时会尝试重新启动 Neo4j：

```bash
(
  set -euo pipefail
  neo4j_stamp="$(date +%Y%m%d-%H%M%S)"
  neo4j_dir="$PWD/backups/neo4j-$neo4j_stamp"
  [ ! -e "$neo4j_dir" ] || { echo "backup target already exists: $neo4j_dir"; exit 1; }
  mkdir -p "$neo4j_dir"

  neo4j_was_running="$(docker inspect -f '{{.State.Running}}' jobgraph-neo4j 2>/dev/null || printf false)"
  [ "$neo4j_was_running" = true ] || { echo "Neo4j is not running; no live volume snapshot was taken."; exit 1; }

  restore_neo4j() {
    [ "$neo4j_was_running" = true ] && docker compose --env-file .env up -d neo4j >/dev/null 2>&1 || true
  }
  trap restore_neo4j EXIT
  trap 'exit 130' INT
  trap 'exit 143' TERM

  docker compose --env-file .env stop neo4j
  docker run --rm -v jobgraph_neo4j_data:/source:ro -v "$neo4j_dir:/backup" \
    alpine:3.20 sh -c 'tar -czf /backup/neo4j-data.tgz -C /source .'
  test -s "$neo4j_dir/neo4j-data.tgz"

  docker compose --env-file .env up -d neo4j
  trap - EXIT INT TERM
  echo "Neo4j backup completed: $neo4j_dir"
)
```

PowerShell 使用卷挂载时，应使用 `$($PWD.Path)` 对应的绝对路径，并同样用 `try/finally` 恢复服务。

### 11.4 恢复原则

- 恢复前先停止会写入目标数据的服务，并为当前数据再做一份快照；
- 不要覆盖手中唯一一份数据库或数据卷，先在新数据库、新卷或项目副本中演练；
- PostgreSQL 先通过 `pg_restore --list`，再恢复到新建测试数据库并检查表数和关键记录；
- PostgreSQL 与简历目录必须使用同一批次一起恢复；历史 SQLite 备份仅在审计需要时校验完整性；
- JSON 图谱和 `Data/` 先恢复到副本目录，确认版本、数量和权限后再切换；
- 密钥恢复后检查文件权限，不要把密钥打印到日志；
- 最后检查 Compose 健康状态和健康接口，并用三类账号分别完成一次关键流程冒烟测试。

生产环境应把这些步骤做成定时、加密、异地保存且有告警的自动任务。

## 12. 常见问题

### 12.1 `external volume ... not found`

先按 3.2 节确认旧 `jobgraph-postgres` 实际挂载卷。只有确定没有旧数据需要复用或迁移时，才执行：

```bash
docker volume create storage_jobgraph_postgres_data
docker compose --env-file .env up -d
```

### 12.2 端口或容器名冲突

检查旧栈和占用端口：

```bash
docker ps -a --filter name=jobgraph
lsof -iTCP:5173 -sTCP:LISTEN
lsof -iTCP:5172 -sTCP:LISTEN
lsof -iTCP:5432 -sTCP:LISTEN
```

优先无损停止旧的 Storage Compose；也可以在 `.env` 调整 `FRONTEND_PORT`、`BACKEND_PORT` 或 `POSTGRES_PORT`。

### 12.3 登录提示账号不属于当前入口

- 普通注册用户选择“个人账号”；
- HR 和管理员选择“机构账号”；
- 机构角色由后端账号决定，前端不能手动选择 HR 或管理员。

### 12.4 登录连续失败后无法继续

默认连续失败 5 次会锁定 15 分钟。等待锁定结束，或由维护人员检查 PostgreSQL 中的用户和登录审计状态。

### 12.5 登录成功后又变成未登录

本地 HTTP 部署应保持：

```dotenv
AUTH_COOKIE_SECURE=false
```

只有通过 HTTPS 访问时才设置为 `true`。HTTP 下误设 `true` 时，浏览器不会发送安全 Cookie。

### 12.6 页面显示后端异常

```bash
docker compose --env-file .env ps
curl -fsS http://127.0.0.1:5173/api/v1/health
docker compose --env-file .env logs --tail=200 backend frontend postgres
```

### 12.7 简历解析失败

- 确认扩展名和实际文件签名一致；
- 文件不能超过 15 MiB；
- DOC 转换依赖容器内 LibreOffice；
- 扫描 PDF 默认最多对前 12 页执行 OCR；
- 查看后端日志获取具体错误。

### 12.8 数据接入任务失败并提示缺少 Spark

当前页面默认使用 LLM 标准化。配置星火凭证，或由开发人员通过 API 设置：

```json
{
  "dataset_id": "dataset_xxx",
  "options": {
    "deduplicate": true,
    "filter_soft_skills": true,
    "normalize_skills": true,
    "discover_emerging_roles": true,
    "write_graph": true,
    "use_llm_normalizer": false
  }
}
```

### 12.9 重启后看不到之前的治理任务

普通数据治理任务的状态和日志仍有一部分保存在后端内存。重启后 LLM 路径已有的 `Data/` 文件和已经写入 PostgreSQL 的快照还在，但内存任务列表不会自动恢复；纯规则路径的记录和报告也不会恢复。这是当前实现边界。

### 12.10 Neo4j 已启动但没有节点

这是正常现象。Neo4j 只负责数据库本身，不会自动导入 JSON。需要显式执行图谱同步或导入。

## 13. 局域网与生产部署提醒

局域网临时访问前端可设置：

```dotenv
FRONTEND_BIND_ADDRESS=0.0.0.0
```

然后重建或重启前端：

```bash
docker compose --env-file .env up -d --force-recreate frontend
```

这不等于生产部署。公网部署至少还需要：

- HTTPS 反向代理和合法证书；
- `AUTH_COOKIE_SECURE=true`；
- 更换全部演示密码和密钥；
- 可信 CORS；
- 防火墙和限流；
- 不公开 PostgreSQL、FastAPI 和 Neo4j 端口；
- PostgreSQL、图谱索引、图谱文件和简历的自动备份；
- 后端非 root 运行、最小权限和只读文件系统等容器加固；
- 完整后端 RBAC、多租户隔离和隐私合规审计。

当前 Compose 是单机本地演示配置，不是已完成的公网生产方案。

## 14. 相关文档

- [项目说明](PROJECT_OVERVIEW.md)
- [API 合同](API_CONTRACT.md)
- [知识图谱 Schema](KNOWLEDGE_GRAPH_SCHEMA.md)
- [数据库设计](../Storage/DATABASE_DESIGN.md)
- [后端说明](../backend/README.md)


岗位雷达的雏形池和招聘岗位候选支持搜索下拉选择，每次展示一个岗位详情。扫描时的百分比表示处理阶段；模型抽取及历史岗位 RAG 对比期间可能保持 35%，下方仍展示上次已完成的结果。

扫描任务目前保存在后端内存中，服务重启后旧任务会失效。页面收到任务不存在或权限失效时停止显示运行进度，提示同步已停止并允许重新发起扫描；上次已完成的结果仍保留。

后台任务抽屉独立挂载到页面根部，支持完整高度滚动。入口只统计已确认状态的运行任务；同步暂停及已完成任务在抽屉内分别说明，并显示任务编号。

后台任务中的“结束任务”支持岗位雏形扫描、手动治理与简历解析；完成或失效记录可移除。暂不支持服务端取消的采集和图谱同步任务提供“停止跟踪”，后台仍继续执行。
