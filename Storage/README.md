# jobgraph-kg Storage Docker 部署

## 1. 准备环境变量

```powershell
cd D:\jobgraph-kg\Storage
Copy-Item .env.example .env
```

如需修改数据库密码，编辑 `.env`：

```text
POSTGRES_DB=jobgraph_kg
POSTGRES_USER=jobgraph
POSTGRES_PASSWORD=你的密码
POSTGRES_PORT=5432
```

## 2. 启动 PostgreSQL

```powershell
docker compose --env-file .env -f docker-compose.storage.yml up -d
```

启动数据库后，所有业务与治理表均由仓库根目录的统一 Alembic 服务创建：

```powershell
cd ..
docker compose --env-file .env run --rm backend-migrate
```

治理 SQL 源文件集中位于 `backend/migrations/postgresql/`，并由
`20260901_01_unify_postgresql_storage` 纳入同一版本链；不要再把 SQL 文件挂载到
`/docker-entrypoint-initdb.d`。

外部技术 Evidence 的时效性结果复用 `core.source_documents.metadata.freshness` 与
`core.evidence_items.metadata.freshness`，不新增业务字段或额外 migration。

## 3. 查看状态

```powershell
docker ps --filter "name=jobgraph-postgres"
docker logs jobgraph-postgres
```

## 4. DBeaver 连接参数

```text
Host: localhost
Port: 5432
Database: jobgraph_kg
Username: jobgraph
Password: 使用 .env 中的 POSTGRES_PASSWORD
```

JDBC URL：

```text
jdbc:postgresql://localhost:5432/jobgraph_kg
```

## 5. 停止容器

```powershell
docker compose --env-file .env -f docker-compose.storage.yml down
```

## 6. 重建空数据库

这会删除 PostgreSQL volume，已有数据库数据会被清空。

```powershell
docker compose --env-file .env -f docker-compose.storage.yml down -v
docker compose --env-file .env -f docker-compose.storage.yml up -d
```

## 7. 已有旧库执行迁移

升级前先备份，再在仓库根目录执行统一迁移服务：

```powershell
docker compose --env-file .env run --rm backend-migrate
```

迁移服务会检测已有的 `core.normalized_jds` 表，跳过历史引导脚本并补齐后续治理
结构；它与简历、匹配和学习路径表使用同一个 Alembic 版本记录。

## 7.1 后端写入治理结果

后端默认仍使用 SQLite 运行库。要把 `llm-updates` 产生的数据采集治理结果写入本 PostgreSQL，需要在 `backend/.env` 打开：

```text
GOVERNANCE_STORAGE_ENABLED=true
GOVERNANCE_STORAGE_STRICT=false
GOVERNANCE_STORAGE_DATABASE_URL=postgresql://jobgraph:123456@localhost:5432/jobgraph_kg
```

写入策略是按 `task_id` 重建当前任务快照：先删除该任务旧的 `normalized_jds / cleaning_reports / duplicate_clusters` 数据，再写入最新治理产物。

岗位能力动态演化直接读取 `core.normalized_jds`，重新计算产生的待审核结果写入
`core.evolution_runs / core.role_evolution_events / core.role_evolution_event_evidences`。
`governed_jds.json` 仅保留为开发导出物，不再作为岗位演化功能的数据源。

标准岗位复用 `core.roles`；通用岗位名称规则存入 `core.role_aliases`，每条 JD 的实际归属和
审核结果存入 `core.jd_role_assignments`。演化计算只消费审核通过的主岗位归属，中置信度结果
通过前端“岗位归一化”入口审核，审核通过时可沉淀为后续批次复用的别名。

## 8. 导出快照

```powershell
.\scripts\export_snapshot.ps1
```

快照固定输出到：

```text
D:\jobgraph-kg\Storage\snapshot
```

## 9. 导入快照

```powershell
.\scripts\import_snapshot.ps1 -ResetDatabase
```
