# JobResearchHub 已并入项目原数据库

`main` 里的两份原数据库快照已经合入 JobResearchHub `ee359ec` 的完整增量。新成员按原有 Docker 启动流程即可使用合并后的数据库和批次档案。

## 共享数据库包含什么

| 内容 | 共享快照总数 | 本次新增 |
|---|---:|---:|
| JD | 60,001 | 59,162 |
| 有效最新版 JD | 59,622 | 59,162 |
| 标准岗位目录 | 313 | 106 |
| 岗位归类 | 6,358 | 6,061 |
| JobResearchHub 治理批次 | 134 | 134 |
| Data 档案文件 | 1,261 | 940 |

共享快照以仓库原有的 839 条 JD 为基础，在隔离数据库中完成迁移与增量合并后导出。维护者本机原有 848 条，因此本机合并后是 60,010 条；两者的 JobResearchHub 数据均完整包含 59,162 条。

数据库快照保留原有图谱、岗位、技能和证据数据。本次不生成或发布新的知识图谱，也不把维护者的账号、会话、简历或环境密钥复制进共享快照。

## 新成员直接启动

安装 Git、Git LFS 和 Docker Desktop，使用有仓库读取权限的 GitHub 账号克隆：

```bash
git lfs install
git clone https://github.com/RuixinZhao/jobgraph-kg.git
cd jobgraph-kg
git lfs pull
```

已克隆仓库的成员更新 `main` 后同样执行 `git lfs pull`。数据库和档案以 Git LFS 跟踪在原路径：

- `quickstart/data/postgres-jobgraph-kg.dump`：标准部署与 quickstart 首次初始化使用的完整数据库。
- `Storage/snapshot/database.dump`：原 Storage 恢复脚本使用的同一份完整数据库。
- `Storage/snapshot/Data.zip`：原有 321 个档案文件及本次新增的 940 个档案，路径统一为跨平台 `/` 分隔。

快速体验继续使用原命令：

```bash
sh quickstart/scripts/start_quickstart.sh
```

也可按根目录 [README](../../README.md#完整系统启动) 配置 `.env` 并运行完整系统：

```bash
docker compose --env-file .env --profile neo4j up -d --build
```

首次创建 PostgreSQL 数据卷时自动恢复合并后的数据库；`data-archives` 服务在后端启动前补齐 `Data` 档案。已有档案保留本地版本，重复启动不会覆盖本地修改。数据库健康检查等待首次恢复结束，避免后端提前连接未完成的数据库。

登录专家管理员后在 `/data` 查询 JD，在 `/data/provenance` 查看治理批次。首次启动需为 Docker 数据卷和档案预留空间；建议可用空间至少 10 GB。

## 已有数据库追加更新

已有数据卷不会被新快照覆盖。需要把增量追加到自己的原数据库时，下载本仓库 [Release](https://github.com/RuixinZhao/jobgraph-kg/releases/tag/data-jobresearchhub-ee359ec) 中的 `RolePulse-JobResearchHub-ee359ec-increment.zip`，保留 ZIP，然后运行：

```bash
docker compose --env-file .env run --build --rm backend-migrate
python3 scripts/import_jobresearchhub_increment.py RolePulse-JobResearchHub-ee359ec-increment.zip
```

Windows 可用 `py -3`。脚本要求 Python 3.9+，先核对固定 SHA-256，再以单事务追加数据库并补齐档案。已有同 ID 记录和审核状态保留；同 ID 内容冲突会停止。已导入成员再次执行时数据库新增数和档案新增数均为 0。不要为更新数据删除已有数据卷。

quickstart 用户先按当前 Compose 启动一次，新增的 `backend-migrate` 会自动迁移其 PostgreSQL，`data-archives` 会准备后端档案卷；随后追加已有库数据：

```bash
python3 scripts/import_jobresearchhub_increment.py RolePulse-JobResearchHub-ee359ec-increment.zip --container rolepulse-quickstart-postgres
```

有本地数据时应先备份。该命令保留已有记录，不需要删除数据卷。

只校验增量 ZIP，不连接数据库：

```bash
python3 scripts/import_jobresearchhub_increment.py RolePulse-JobResearchHub-ee359ec-increment.zip --verify-only
```

自定义容器或数据库：

```bash
python3 scripts/import_jobresearchhub_increment.py /path/to/increment.zip --container YOUR_POSTGRES_CONTAINER --database YOUR_DATABASE --repo /path/to/jobgraph-kg
```

增量包成功时返回 `verified_job_research_hub_jds = 59162`。其他已有数据库的全库总数取决于其原有记录。

## 版本和使用范围

[manifest.json](manifest.json) 固定增量版本、原始 ID 清单与数量；[shared_snapshot.json](shared_snapshot.json) 记录合并后快照及档案的大小、哈希和数量；[SHA256SUMS](SHA256SUMS) 用于核对增量 ZIP。

完整增量 ZIP 为 812,995,222 字节，SHA-256：

```text
5f1c72cbdb268f0dd1de256e1cd2277137e99409a0d84047114cbbd21f92b711
```

第三方原文使用范围见 [DATA_NOTICE.md](DATA_NOTICE.md)。项目 MIT 许可证不授予第三方招聘原文的再许可权。
