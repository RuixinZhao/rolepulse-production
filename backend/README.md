# jobgraph-kg Backend

This directory is the shared FastAPI backend for the team.

It currently provides:

- FastAPI app entry: `app/main.py`
- Unified API prefix: `/api/v1`
- Health check: `GET /api/v1/health`
- Contract placeholders: route modules under `app/api/v1/endpoints/`
- Knowledge graph v2.0 read/sync APIs under `app/api/v1/endpoints/panorama_graph/`
- Seed-backed Dashboard, emerging-role radar, job and role-evolution APIs
- Resume upload, parsing, evidence confirmation and profile persistence
- Multi-dataset matching, enterprise talent analysis and career-path planning
- RolePulse account registration, organization login and HttpOnly cookie sessions
- SQL-backed enterprise role applications with administrator approval and evidence requests
- Administrator-only knowledge graph draft CRUD and version publishing
- Pydantic schemas for evidence-grounded role graphs
- File and Neo4j repositories for graph storage
- Spark sync scaffolding for governed JD to graph generation
- API docs after startup: `http://localhost:5172/docs`

Data governance tasks, evidence review, evaluation and system-operations routes that
are not listed above still return `501 Not Implemented` until their owning module is
implemented.

## One-Command Startup

If you use Anaconda, activate the backend environment first:

```powershell
conda activate jobgraph
```

Install dependencies once:

```powershell
cd backend
npm run setup
```

Start the backend in development mode:

```powershell
npm run dev
```

If PowerShell blocks `npm.ps1`, use the Windows command shim:

```powershell
npm.cmd run dev
```

From the repository root:

```powershell
.\scripts\start-backend.ps1
```

If PowerShell blocks local scripts, use either:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\start-backend.ps1
```

or:

```cmd
scripts\start-backend.cmd
```

The backend listens on:

```text
http://localhost:5172
```

Health check:

```text
http://localhost:5172/api/v1/health
```

Knowledge graph endpoints:

```text
GET  /api/v1/graph/knowledge-graphs
GET  /api/v1/graph/knowledge-graphs/{graph_id}
POST /api/v1/graph/knowledge-graphs/sync-tasks
GET  /api/v1/graph/knowledge-graphs/sync-tasks/{task_id}
POST /api/v1/graph/knowledge-graphs
POST /api/v1/graph/knowledge-graphs/{graph_id}/drafts
PATCH /api/v1/graph/knowledge-graphs/{graph_id}/role
POST /api/v1/graph/knowledge-graphs/{graph_id}/collections/{collection}
PATCH /api/v1/graph/knowledge-graphs/{graph_id}/collections/{collection}/{item_id}
DELETE /api/v1/graph/knowledge-graphs/{graph_id}/collections/{collection}/{item_id}
POST /api/v1/graph/knowledge-graphs/{graph_id}/publish
DELETE /api/v1/graph/knowledge-graphs/{graph_id}
```

Implemented talent and evolution endpoints include:

```text
GET  /api/v1/dashboard/*
GET  /api/v1/emerging-roles
GET  /api/v1/jobs/*
GET  /api/v1/evolution/*
GET  /api/v1/resumes
POST /api/v1/resumes
POST /api/v1/matches
POST /api/v1/path-plans
GET  /api/v1/enterprise/*
GET  /api/v1/role-applications
POST /api/v1/role-applications
POST /api/v1/role-applications/{application_id}/submit
POST /api/v1/role-applications/{application_id}/request-evidence
POST /api/v1/role-applications/{application_id}/approve
POST /api/v1/role-applications/{application_id}/reject
GET  /api/v1/reviews
GET  /api/v1/reviews/{review_id}
POST /api/v1/reviews/{review_id}/approve
POST /api/v1/reviews/{review_id}/reject
POST /api/v1/reviews/{review_id}/request-evidence
```

Resume uploads are owned by the authenticated `auth_user`. Resume parsing,
profile updates, matching results, and career-path plans enforce the same owner
boundary; cross-account resource IDs return `404 Not Found`.

Authentication endpoints:

```text
POST   /api/v1/auth/register
POST   /api/v1/auth/login
POST   /api/v1/auth/logout
GET    /api/v1/auth/me
GET    /api/v1/auth/sessions
DELETE /api/v1/auth/sessions/{session_id}
```

Personal registration always creates `ROLE_USER`. Organization roles are read
from the backend account and are never accepted from the frontend request.
Passwords use Argon2id and sessions are carried by an HttpOnly, SameSite=Lax
cookie. Configure the HR account and the single expert-administrator account
through `AUTH_HR_*` and `AUTH_ADMIN_*` in `backend/.env`. Startup disables
legacy expert or duplicate administrator accounts and revokes their sessions.

Run frontend and backend together:

```powershell
.\scripts\start-dev.ps1
```

## Team Module Ownership

Use the nine product centers under `app/api/v1/endpoints/` as ownership
boundaries. Public API paths are still mounted from `app/api/v1/router.py`, so
the frontend-facing `/api/v1` contract does not change when files move inside
these folders.

```text
backend/app/api/v1/endpoints/
  data_governance/        # 1. 数据采集与治理中心
  emerging_role_radar/    # 2. 新岗位发现雷达
  role_evolution/         # 3. 既有岗位能力演化中心
  panorama_graph/         # 4. 岗位能力全景图谱
  evidence_audit/         # 5. 证据审计与幻觉防控中心
  talent_profile/         # 6. 简历解析与人才画像中心
  matching_diagnosis/     # 7. 人岗匹配与差距诊断中心
  career_path/            # 8. 职业成长与学习路径中心
  evaluation_ops/         # 9. 系统评测与运维管理中心
```

Suggested layering when a module grows:

```text
app/api/v1/endpoints/{center}/{module}.py  # HTTP route boundary
app/schemas/{center}/{module}.py           # Pydantic schemas
app/services/{center}/{module}.py          # business logic
app/repositories/{center}/{module}.py      # database or graph access
```

Keep route paths aligned with `docs/API_CONTRACT.md`.

## Frontend Integration

When connecting the frontend to this backend:

```env
VITE_USE_MOCK=false
VITE_API_BASE_URL=http://localhost:5172/api/v1
```

Then restart the frontend dev server.

The frontend graph page can also run fully from Mock data with:

```env
VITE_USE_MOCK=true
VITE_API_BASE_URL=/api/v1
```

## Environment

Copy the sample if local configuration is needed:

```powershell
Copy-Item backend\.env.example backend\.env
```

The backend automatically loads `backend/.env` with `python-dotenv` and also honors environment variables already provided by the shell.

JD dynamic-source crawlers reuse the Playwright dependency from `frontend`. After
installing frontend dependencies on a new Windows or macOS machine, install the
cross-platform browser engines once:

```bash
cd frontend
pnpm playwright:install-browsers
```

The crawler tries Playwright Chromium first, then system Chrome, Windows Edge,
and finally Playwright WebKit as the Safari-compatible fallback. Playwright
WebKit uses the same browser engine family as Safari; it does not automate the
macOS Safari application directly.

Not every JD source depends on a browser. OPPO uses its public recruitment JSON
API and falls back to a local full-text filter when the site's title-only search
returns no rows. Bilibili uses its public recruitment JSON API after obtaining a
short-lived CSRF token. These structured acquisition paths work without a local
Chrome/Edge installation, while browser and OCR crawlers remain available for
sources that only expose rendered or image-based content.

Important graph-related variables:

```text
KNOWLEDGE_GRAPH_STORE_PATH=./data/knowledge-graphs
KNOWLEDGE_GRAPH_SYNC_NEO4J=true
NEO4J_URI=bolt://localhost:7687
NEO4J_USER=neo4j
NEO4J_PASSWORD=jobgraph-neo4j-password
SPARK_TRANSPORT=auto
SPARK_API_PASSWORD=APIKey:APISecret
SPARK_APP_ID=
SPARK_API_KEY=
SPARK_API_SECRET=
JD_LLM_CONCURRENCY=20
EVIDENCE_LLM_CONCURRENCY=20
```

Authentication variables are documented in `backend/.env.example`. Set a long,
random `AUTH_LOOKUP_SECRET` before deploying, and enable
`AUTH_COOKIE_SECURE=true` behind HTTPS.

推荐优先使用 MaaS HTTP：将控制台显示的完整 APIPassword（`APIKey:APISecret`）
写入 `SPARK_API_PASSWORD`。也可以使用 WebSocket 三元组：分别配置
`SPARK_APP_ID`、`SPARK_API_KEY` 和 `SPARK_API_SECRET`。当
`SPARK_API_KEY` 中直接包含冒号时，后端会自动拆分为 APIKey 和 APISecret。

Do not commit real Neo4j, Spark, or resume/JD secrets.
# 技能词典自动同步

每次 LLM 数据采集任务在治理结果持久化后，会默认将 `skills` 直接同步到业务 `skill_catalog`。已知标准名或别名会自动关联；新技能会自动创建为正式词典条目，立即用于简历规则提取。`skill_candidates` 仍保留作为追溯审计记录。每条观察保留 JD 来源、企业、摘录、置信度和采集任务 ID。

对现有治理 JD 进行预览：

```bash
python scripts/sync_collected_skills.py
```

确认后执行幂等回填：

```bash
python scripts/sync_collected_skills.py --apply
```

将早期已同步但仍为 `pending` 的技能一次性升级为正式词典条目：

```bash
python scripts/sync_collected_skills.py --apply --promote-pending
```

采集请求可传 `sync_skill_catalog=false` 跳过该步骤；默认为 `true`。同步失败会写入任务结果的 `skill_sync` 字段，不会删除已生成的采集和治理产物。
