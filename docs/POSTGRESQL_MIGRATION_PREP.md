# 人岗匹配 PostgreSQL 统一存储

> 状态：2026-09-01 已完成切换。PostgreSQL 是所有业务表、岗位目录和治理表的唯一运行时数据库。
> 旧 `backend/data/jobgraph.db` 仅作为经迁移核对后的历史备份；它不再是后端启动时的回退数据源。

## 本次范围

本次完成了可验证的统一迁移：`BACKEND_DATABASE_URL`、治理库和证据库均指向同一
PostgreSQL 实例；账号、会话、简历元数据、画像、成长路径和技能治理记录已从旧 SQLite
迁入。简历原文件仍留在受控文件目录，数据库只保存其元数据和访问归属。

## 2026-09-01：岗位匹配目录已同步

已在本机 PostgreSQL 中执行受控岗位同步。当前共有 402 条去重后的岗位记录：332 条
为 `active`，均有非空的岗位版本和技能要求，可交给现有匹配引擎评分；70 条为
`pending_evidence`，因缺少结构化技能证据而保持不可匹配，不会生成误导性的匹配分数。

同步使用以下来源，且不迁移历史账号、简历、会话、匹配结果或简历原文：

- 旧 SQLite 的岗位、岗位版本及技能目录；
- 符合 `docs/KNOWLEDGE_GRAPH_SCHEMA.md` 的最新知识图谱；草稿图谱只作为候选岗位；
- 外部治理库 dump 恢复的 `core`、`ops` 数据中，`primary + approved` 的有效 JD 归属。

同名岗位跨来源会复用同一条 `talent_jobs` 记录，而不是重复创建；因此来源 ID 总数不会
等于最终岗位记录数。治理 JD 仅在可提取到技能时按出现率生成候选要求；否则标记为待补
证据。所有 active 岗位均已验证存在岗位版本、非空要求，且其技能 ID 都存在于技能目录。

再次同步（幂等）可在后端容器中执行：

```powershell
docker compose --env-file .env exec backend python scripts/sync_matching_catalog.py
```

若直接在宿主机运行后端，请将 `.env` 中连接串的主机从 `postgres` 改为 `localhost` 后再
运行同一脚本。脚本只更新上述岗位目录，不会读取或复制简历等敏感业务数据。

## 已具备的准备条件

- `psycopg2-binary` 已纳入后端依赖，SQLAlchemy 模型可使用 PostgreSQL；
- Docker Compose 增加 `backend-migrate` 一次性服务，启动后端前执行
  `alembic upgrade head`；业务表及 `core / ops / rag` 治理表都进入同一条版本链；
- 当主库是 PostgreSQL 且 `BACKEND_AUTO_CREATE_SCHEMA=false` 时，后端拒绝通过
  `create_all` 静默建表，避免跳过迁移历史；
- 初始 Alembic 迁移按历史版本重建表，随后版本迁移可在全新数据库上顺序执行；
- `backend/scripts/check_postgresql_readiness.py` 会检查数据库连通性、匹配表和
  Alembic 版本表，输出时自动隐藏密码。

## 切换前检查

1. 备份现有 SQLite 文件及 PostgreSQL 卷；切换窗口内暂停简历上传、匹配和路径生成，
   防止新旧库同时写入。
2. 在根目录 `.env` 中设置 Docker 网络内的连接串（密码必须 URL 编码）：

   ```dotenv
   BACKEND_DATABASE_URL=postgresql+psycopg2://jobgraph:replace-with-url-encoded-password@postgres:5432/jobgraph_kg
   BACKEND_AUTO_CREATE_SCHEMA=false
   ```

   本地直接运行后端时，将主机名改为 `localhost`。
3. 启动 PostgreSQL 后先运行数据库迁移：

   ```powershell
   docker compose --env-file .env run --rm backend-migrate
   ```

4. 验证匹配所需表和迁移状态：

   ```powershell
   docker compose --env-file .env run --rm backend python scripts/check_postgresql_readiness.py
   ```

5. 通过后启动应用：

   ```powershell
   docker compose --env-file .env up -d --build
   ```

## 数据迁移与切换验收

数据库结构迁移不等于业务数据迁移。若需要保留 SQLite 中的简历、匹配结果或路径计划，
应在维护窗口内导出、按外键依赖顺序导入 PostgreSQL，并逐表核对记录数；简历原始文件
必须连同受控文件存储一并迁移，且不得复制到浏览器或日志中。

至少验证以下业务路径：上传简历、确认画像、岗位推荐、创建匹配、读取匹配解释、生成
学习路径，以及跨账号读取拒绝。确认 PostgreSQL 中的 `match_results`、`resumes`、
`resume_profiles`、`talent_jobs` 与 `talent_job_versions` 记录符合预期后，才可将流量
完全切到新主库。

若验收失败，应从已验证的 PostgreSQL 备份恢复；不得重新把运行流量切回旧 SQLite，
以免形成双写和数据分叉。
