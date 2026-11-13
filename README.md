# RolePulse 私有生产仓库

本仓库以 2026-11-13 本地工作版本为发布基线。生产部署请使用 [`deploy/DEPLOYMENT_GUIDE.md`](deploy/DEPLOYMENT_GUIDE.md)，不要直接运行历史快照 quickstart 命令。

源码、测试和部署脚本保存在 Git；数据库、证据文件、简历和密钥分别备份，不存入 GitHub。服务器按提交编号发布，线上数据放在固定 shared 目录，更新源码不会覆盖数据。

以下保留原项目开发说明。

---

<div align="center">

<img src="frontend/public/role-pulse-mark.png" width="88" alt="RolePulse 标志" />

# RolePulse

### 岗位能力情报与人才决策平台

岗位能力演化 · 可追溯证据 · 人岗诊断 · 职业成长

RolePulse 将岗位、技能、人才与行业信号组织为版本化知识图谱，帮助团队理解岗位如何变化、核查结论依据，并把能力差距转化为可执行的下一步。

[![简体中文](https://img.shields.io/badge/Language-%E7%AE%80%E4%BD%93%E4%B8%AD%E6%96%87-1677ff?style=for-the-badge)](README.md)
[![English](https://img.shields.io/badge/Language-English-59636e?style=for-the-badge)](README.en.md)

[![Vue](https://img.shields.io/badge/Vue-3.5-42b883?logo=vuedotjs&logoColor=white)](https://vuejs.org/)
[![TypeScript](https://img.shields.io/badge/TypeScript-5.7-3178c6?logo=typescript&logoColor=white)](https://www.typescriptlang.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-Python-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-4169e1?logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![Neo4j](https://img.shields.io/badge/Neo4j-5-008cc1?logo=neo4j&logoColor=white)](https://neo4j.com/)
[![质量检查](https://github.com/RuixinZhao/jobgraph-kg/actions/workflows/quality.yml/badge.svg?branch=main)](https://github.com/RuixinZhao/jobgraph-kg/actions/workflows/quality.yml)

</div>

![RolePulse 产品首页](docs/assets/rolepulse-home-current-2026-11-05.png)

<details>
<summary>展开查看岗位能力全景图谱</summary>

![RolePulse 岗位能力全景图谱](docs/assets/rolepulse-panorama-2026-08-17.png)

</details>

## 项目简介

RolePulse（仓库名：jobgraph-kg）是一个面向新一代信息技术岗位、可在本地运行的岗位能力知识图谱与人才决策原型系统。它把多源岗位描述、岗位版本、技能、职责、原文证据、人才画像和学习资源组织到同一套数据与图谱体系中。

系统遵循“证据优先”原则：规则和模型可以提出候选结论，重要判断应能追溯到来源、时间、原文片段、置信度与审核状态。平台面向求职者、企业 HR 和专家管理员，覆盖岗位洞察、人岗诊断、职业成长与图谱治理。

## 核心业务闭环

```mermaid
flowchart TB
    A[多源岗位数据与行业信号] --> B[解析、清洗、去重与证据治理]
    B --> C[新岗位发现与能力演化]
    C --> D[版本化岗位能力图谱]
    D --> E[简历画像与可解释人岗匹配]
    E --> F[职业成长路径]
    F --> G[专家审核与图谱版本发布]
    G --> C
```

## 功能一览

| 能力 | 说明 |
|---|---|
| 岗位洞察 | 新岗位发现、岗位画像、版本对比与能力演化 |
| 全景图谱 | 检索岗位、技能、关系、前置条件与证据 |
| 证据治理 | 来源追溯、质量检查、置信度分析与人工复核 |
| 人才画像 | 解析 PDF / DOC / DOCX 简历并审核结构化画像 |
| 人岗诊断与成长 | 解释技能差距，生成学习步骤和职业路径 |
| 企业与图谱治理 | 岗位申请、候选人诊断、图谱草稿、审核与发布 |

## 共享数据库（2026-11-13）

JobResearchHub `ee359ec` 的 **59,162 条 JD 已合入项目原有数据库快照**，随 `main` 通过 Git LFS 分发。标准部署和 quickstart 首次创建数据库时自动恢复合并后的快照，后端启动前自动补齐批次档案。

| 内容 | 数量 |
|---|---:|
| 共享数据库 JD 总数 | 60,001（原有 839 + 新增 59,162） |
| 标准岗位目录 / 岗位归类总数 | 313 / 6,358 |
| 本次新增治理批次 / 档案文件 | 134 / 940 |

安装 Git LFS 后执行 `git lfs install` 和 `git lfs pull`，再按下方原有 Docker 启动命令运行即可。完整数据库位于 `quickstart/data/postgres-jobgraph-kg.dump` 与 `Storage/snapshot/database.dump`，档案位于 `Storage/snapshot/Data.zip`。

已有数据卷会保留原库。已有环境需要追加这批数据时，使用 [数据库同步说明](datasets/job-research-hub-ee359ec/README.md) 中的幂等增量命令。维护者本机原有 848 条，因此合并后的本机总数为 60,010；共享快照以仓库原有的 839 条为基础。

## 当前图谱数据

以下为 2026-11-04 同步的研究与演示快照。各项指标统计范围不同，图谱文件数不等于全景页面投影的节点数。

| 指标 | 数量 | 统计范围 |
|---|---:|---|
| 标准岗位图谱草稿 | 117 | PostgreSQL 合格岗位批次 |
| 全景节点 | 2,498 | 330 个岗位节点、2,168 个技能节点 |
| 全景关系 | 4,496 | 3,720 条岗位技能要求、776 条技能前置关系 |
| 本地不可变 JSON 版本 | 413 | 包含历史版本 |

以上数据不代表实时或完整的招聘市场。本批 117 份图谱均已保存，其中 110 份成功镜像到 Neo4j，另有 7 份受既有历史版本链缺失影响。全景页面使用 SQLite 投影，仍可展示完整图谱。详见[图谱生成审计记录](docs/DEEPSEEK_GRAPH_RUN_2026-11-04.md)。

## 角色与权限

| 角色 | 能力 |
|---|---|
| 求职者（ROLE_USER） | 简历画像、人岗匹配、技能差距分析与职业路径 |
| 企业 HR（ROLE_HR） | 企业工作台、岗位申请与人才诊断 |
| 专家管理员（ROLE_ADMIN） | 申请审核、图谱治理、版本发布与系统管理 |

个人用户可自行注册。HR 与管理员账号由服务端配置。权限由后端身份决定，不能通过前端请求参数提升。

## 完整系统启动

完整部署包含 PostgreSQL、Alembic 数据库迁移、FastAPI、Vue/Nginx 和 Neo4j，并连接配置的项目工作数据库，适合开发和本地联调。公开部署必须设置独立强密码与密钥，禁止提交凭据或简历数据。

### 获取代码并配置

先安装 Git、[Git LFS](https://git-lfs.com/) 和 Docker Desktop。数据库与档案文件通过 Git LFS 随代码同步。

```bash
git lfs install
git clone https://github.com/RuixinZhao/jobgraph-kg.git
cd jobgraph-kg
git lfs pull
cp .env.example .env
```

编辑 .env，设置安全且非默认的 PostgreSQL、Neo4j、认证密钥及机构账号密码。

### 启动服务

```bash
docker compose --env-file .env --profile neo4j up -d --build
docker compose --env-file .env --profile neo4j ps
```

| 服务 | 地址 |
|---|---|
| RolePulse 前端 | http://127.0.0.1:5173 |
| 登录入口 | http://127.0.0.1:5173/login |
| FastAPI 接口文档 | http://127.0.0.1:5172/docs |
| API 健康检查 | http://127.0.0.1:5172/api/v1/health |
| Neo4j Browser | http://127.0.0.1:7474 |
| PostgreSQL | 127.0.0.1:5432 |

除非确定要删除数据库数据卷，否则不要运行 docker compose down -v。

## 隔离演示环境

快速体验环境使用独立端口和数据卷，并从演示快照初始化，不连接完整系统的默认数据卷。

```bash
sh quickstart/scripts/start_quickstart.sh
```

| 服务 | 地址 |
|---|---|
| 演示首页 | http://localhost:55173 |
| API 健康检查 | http://localhost:55172/api/v1/health |
| Neo4j Browser | http://localhost:57474 |

演示账号及快照重置方式见 [quickstart/README.md](quickstart/README.md)。这些账号仅供本地演示，公开部署前必须替换。

## 本地开发

后端和前端可在不同终端分别启动。完整系统推荐使用 Docker，本地模式适合前端迭代和接口调试。

### 后端

```bash
cd backend
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
python -m uvicorn app.main:app --host 127.0.0.1 --port 5172 --reload
```

### 前端

```bash
cd frontend
corepack enable
pnpm install --frozen-lockfile
pnpm dev
```

前端默认地址为 http://localhost:5173，通过 VITE_API_BASE_URL 连接后端。单独体验模拟数据时，运行 VITE_USE_MOCK=true pnpm dev。

## 技术架构

```mermaid
flowchart TB
    UI[Vue 3 · TypeScript · Element Plus]
    API[FastAPI · Pydantic]
    AUTH[Argon2id · HttpOnly 会话 Cookie]
    PG[(PostgreSQL 16)]
    GRAPH[版本化 JSON 图谱存储]
    NEO[(Neo4j 5)]
    INDEX[(SQLite 图谱查询索引)]
    DOC[PDF / DOCX 解析 · 可选 OCR]
    LLM[可选星火大模型集成]

    UI -->|REST · 同源代理| API
    API --> AUTH
    API --> PG
    API --> GRAPH
    API --> NEO
    API --> INDEX
    API --> DOC
    API -.可选.-> LLM
```

| 层级 | 技术 |
|---|---|
| Web 前端 | Vue 3、TypeScript、Vite、Vue Router、Pinia |
| 界面与图表 | Element Plus、ECharts、AntV G6 |
| API 服务 | FastAPI、Pydantic、SQLAlchemy、Alembic |
| 数据存储 | PostgreSQL 16、Neo4j 5、版本化 JSON 图谱文件、SQLite 查询索引 |
| 文档处理 | PDF / DOC / DOCX 解析与可选 OCR |
| 测试 | Pytest、Vitest、Vue Test Utils、Playwright |

## 主要页面

| 路由 | 页面 | 访问角色 |
|---|---|---|
| /login | 公共首页、图谱预览与登录 | 公开 |
| /dashboard | 系统总览 | HR、管理员 |
| /emerging-roles | 新岗位雷达 | HR、管理员 |
| /evolution | 岗位能力演化 | HR、管理员 |
| /graph | 岗位能力图谱 | 已登录用户 |
| /resumes | 简历与人才画像 | 求职者、HR |
| /matching | 人岗匹配 | 求职者、HR |
| /career-path | 职业成长路径 | 求职者、HR |
| /enterprise | 企业工作台 | HR |
| /graph-governance | 图谱治理 | 管理员 |

## 质量检查

提交 Pull Request 前执行前端检查和后端测试：

```bash
cd frontend
pnpm lint
pnpm typecheck
pnpm test:unit
pnpm build
cd ../backend
python -m pytest -q
```

面向 main 的 Pull Request 会由 GitHub Actions 运行质量检查，详情见 [quality 工作流](.github/workflows/quality.yml)。

## 文档

| 文档 | 内容 |
|---|---|
| [QUICKSTART_DOCKER.md](QUICKSTART_DOCKER.md) | 隔离 Docker 演示 |
| [quickstart/README.md](quickstart/README.md) | 演示账号、快照与重置 |
| [docs/API_CONTRACT.md](docs/API_CONTRACT.md) | API 请求与响应 |
| [docs/KNOWLEDGE_GRAPH_SCHEMA.md](docs/KNOWLEDGE_GRAPH_SCHEMA.md) | 知识图谱 v2.0 数据规范 |
| [docs/USER_GUIDE.md](docs/USER_GUIDE.md) | 用户操作指南 |
| [docs/PROJECT_OVERVIEW.md](docs/PROJECT_OVERVIEW.md) | 产品范围与实现边界 |
| [docs/PG_GRAPH_INTEGRATION_2026-11-04.md](docs/PG_GRAPH_INTEGRATION_2026-11-04.md) | PostgreSQL 图谱接入记录 |
| [CONTRIBUTING.md](CONTRIBUTING.md) | 协作与 Pull Request 约定 |

## 安全与使用范围

RolePulse 是用于本地运行、演示和持续开发的研究与产品原型。部分流程可能使用种子数据、规则回退、内存任务状态或占位接口；实际实现边界见 [docs/PROJECT_OVERVIEW.md](docs/PROJECT_OVERVIEW.md)。不要将其作为生产级招聘 SaaS，也不要依据系统输出自动作出高影响决策。

演示数据和合成评测数据不代表完整劳动力市场。人岗匹配结果只用于辅助判断，必须结合现有证据进行人工复核。不要提交 .env、API 凭据、真实简历、数据库转储文件或受限数据集。部署时使用独立强密钥；HTTPS 环境启用 AUTH_COOKIE_SECURE=true。简历原文由后端按保留策略管理，不得存入前端存储。

<div align="center">

RolePulse · 让每一次岗位变化，都有证据可见。

</div>
