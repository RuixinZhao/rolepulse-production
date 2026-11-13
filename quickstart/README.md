# RolePulse Docker 快速安装包

这个目录是 RolePulse / JobGraph KG 的本地快速安装包，目标是让评审、老师或队友不用手动配置 Python、Node、PostgreSQL、Neo4j，也能一键启动完整系统。

如果需要生成完整源码 + 数据快照压缩包，请在仓库根目录运行：

```bash
python quickstart/scripts/create_quickstart_archive.py
```

生成结果位于 `docker-packages/rolepulse-docker-quickstart-20260903.zip`。该文件是本地构建产物；维护者可将经过验证的包上传至 [GitHub Releases](https://github.com/RuixinZhao/jobgraph-kg/releases)，与版本标签对应。

## 包含内容

- 前端 Vue 3 / Vite / Nginx 镜像构建配置；
- 后端 FastAPI 镜像构建配置；
- PostgreSQL 16；
- Neo4j 5 Community；
- 当前本地同步后的 PostgreSQL 数据快照；
- Neo4j 图谱自动装载脚本；
- 演示账号自动初始化配置；
- 一键启动、验证、停止命令。

打包时记录的快照核心数据规模如下；运行后的目录可能因初始化合成评测岗位或后续导入而变化，实际规模以查询结果为准。

| 数据项 | 数量 |
|---|---:|
| PostgreSQL 图谱节点 | 2541 |
| PostgreSQL 图谱关系 | 4431 |
| 岗位目录 | 313 |
| 岗位版本 | 197 |
| 归一化 JD | 60,001 |
| 有效最新版 JD | 59,622 |
| 技能 | 885 |
| 职责 | 915 |
| 职责-技能关系 | 2087 |
| 岗位技能要求 | 1429 |
| 本地 JSON 图谱文件 | 296 |
| 可视岗位图谱 | 222 |

## JobResearchHub 已合入原数据库

2026-11-13 的快照在原有 839 条 JD 上追加了 59,162 条 JD、6,061 条岗位归类和 134 个批次。首次启动时直接恢复这份合并后的数据库；`data-archives` 服务把共享档案补齐到后端的持久化 `Data` 卷。

先安装 Git LFS，并在仓库根目录运行 `git lfs install`、`git lfs pull`，确保数据库和 `Data.zip` 是完整文件。已有 quickstart 数据卷保持原状，更新方法见 [数据库同步说明](../datasets/job-research-hub-ee359ec/README.md)。

## 前置要求

本机只需要安装：

- Git 与 Git LFS（同步仓库里的完整数据库和档案）；
- Docker Desktop；
- Docker Compose v2，也就是能运行 `docker compose version`。

首次构建需要联网拉取基础镜像和安装依赖。

## 一键启动

在项目根目录运行：

```bash
docker compose --env-file quickstart/.env.quickstart -f quickstart/docker-compose.quickstart.yml up -d --build
```

或者直接运行脚本：

```bash
sh quickstart/scripts/start_quickstart.sh
```

启动脚本会读取本机被 Git 忽略的 `backend/.env` 中的星火配置；直接使用 Compose 命令不会读取该文件。需要 AI 学习建议时，请在本地配置有效星火凭据。简历规则解析与基本页面不依赖该模型服务。

启动完成后访问：

- 前端系统：http://localhost:55173
- 后端健康检查：http://localhost:55172/api/v1/health
- Neo4j Browser：http://localhost:57474

> quickstart 默认使用 `55173 / 55172 / 55432 / 57474 / 57687` 端口，避免覆盖你本机原来已经运行的 `5173 / 5172 / 5432 / 7474 / 7687`。

## 演示账号

| 类型 | 账号 | 密码 |
|---|---|---|
| 个人用户 | `candidate@rolepulse.cn` | `Rp3sA3U2PeY8iU` |
| 企业 / HR | `hr@rolepulse.cn` | `RpZ18Dd3SyzXeX` |
| 管理员 / 专家 | `expert@rolepulse.cn` | `RpaCmelJH9CE7A` |

这些账号只用于本地演示。公开部署前请修改 `quickstart/.env.quickstart` 里的密码和 `AUTH_LOOKUP_SECRET`。

## 验证是否启动成功

```bash
sh quickstart/scripts/verify_quickstart.sh
```

预期能看到：

- 后端健康检查返回 `status: ok`；
- 岗位接口返回非空目录；
- 全景图谱包含节点与关系。

岗位接口与图谱投影使用各自的业务口径，不能将 JD 总数解释为岗位或图谱节点数。新建共享数据库的 `core.normalized_jds` 为 60,001 条，其中 JobResearchHub 为 59,162 条；后续导入会改变总数。

Neo4j 里的明细图谱规模可用下面命令验证：

```bash
docker compose --env-file quickstart/.env.quickstart -f quickstart/docker-compose.quickstart.yml exec neo4j \
  cypher-shell -u neo4j -p rolepulse-quickstart-neo4j-2026 \
  "MATCH (n:JobGraphNode) RETURN count(n) AS nodes; MATCH ()-[r:JobGraphEdge]->() RETURN count(r) AS relationships;"
```

预期：

- `nodes = 2541`
- `relationships = 4431`

## 停止服务

```bash
docker compose --env-file quickstart/.env.quickstart -f quickstart/docker-compose.quickstart.yml down
```

或者：

```bash
sh quickstart/scripts/stop_quickstart.sh
```

这个命令只停止容器，不删除数据卷。下次启动仍会保留本地 quickstart 数据。

## 重置 quickstart 数据

如果想完全恢复到压缩包内置快照，运行：

```bash
docker compose --env-file quickstart/.env.quickstart -f quickstart/docker-compose.quickstart.yml down -v
docker compose --env-file quickstart/.env.quickstart -f quickstart/docker-compose.quickstart.yml up -d --build
```

注意：`down -v` 只会删除 `rolepulse-quickstart` 自己创建的 Docker volumes，不会删除原项目默认 compose 使用的 `storage_jobgraph_postgres_data`，也不会覆盖网页原来的数据。

## 数据恢复机制

首次启动 PostgreSQL 容器时，Docker 会自动执行：

```text
quickstart/postgres-init/010_restore_postgres_snapshot.sh
```

该脚本会把：

```text
quickstart/data/postgres-jobgraph-kg.dump
```

恢复到 quickstart 专用 PostgreSQL volume。

随后 `graph-loader` 服务会把 PostgreSQL 中的 `core.graph_nodes` 和 `core.graph_edges` 同步到 Neo4j。这个同步是幂等的，可以重复执行：

```bash
docker compose --env-file quickstart/.env.quickstart -f quickstart/docker-compose.quickstart.yml run --rm graph-loader
```

## 不覆盖原网页数据的说明

quickstart 使用独立容器名和独立 volume：

- `rolepulse-quickstart-postgres`
- `rolepulse-quickstart-neo4j`
- `rolepulse_quickstart_postgres_data`
- `rolepulse_quickstart_neo4j_data`

因此它不会覆盖本地原先的：

- `jobgraph-postgres`
- `jobgraph-neo4j`
- `storage_jobgraph_postgres_data`
- `jobgraph_neo4j_data`

如果你正在用原开发环境，也可以同时运行 quickstart，只要端口没有手动改成相同即可。
