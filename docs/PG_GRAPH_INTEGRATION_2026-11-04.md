# PostgreSQL 治理数据到图谱的对接记录

日期：2026-11-04（Asia/Shanghai）。

后续：同日已按用户要求切换至 DeepSeek 并完成 117 份真实图谱的生成保存。
以下为此前 PG 对接及星火试跑的历史记录；最终数据和镜像限制见
[DeepSeek 生成记录](DEEPSEEK_GRAPH_RUN_2026-11-04.md)。

## 完成内容

现有“机构图谱同步”任务可以直接读取 PostgreSQL，不再要求先导出固定的
`backend/data/governed_jds.json`。Docker 默认选择 PG；文件模式继续保留。

链路为：治理 JD → 已审核主岗位归属 → 来源与质量门禁 → 星火两阶段专业技能
复核 → 严格 v2.0 校验 → 不可变 JSON 草稿 → SQLite 展示索引与 Neo4j 镜像。
不会自动发布正式岗位版本，也不会因数据库错误静默使用历史 JSON。

新岗位沿用 PG 标准岗位 ID。旧同名图谱首次接入时保留旧 ID，并保存来源 ID
绑定，以支持重启、改名和连续版本。绑定文件位于图谱目录
`.sync/source-role-bindings.json`，应与图谱一起备份。

重复同步不新增相同内容版本；Neo4j 失败后可在未变化版本上重新同步。
数据库读取和 Neo4j 同步在线程中执行，避免阻塞异步任务进度接口。

## 实际数据库核对

运行中的 Docker 后端通过新增适配器读取：

| 项目 | 数量 |
|---|---:|
| 输入 JD | 3,728 |
| 合格 JD | 1,525 |
| 合格标准岗位 | 117 |
| 排除 JD | 2,203 |
| 未通过来源门禁 | 1,311 |
| 不是最新版 | 456 |
| 上游已丢弃 | 180 |
| 模板 JD | 55 |
| 缺少当前分类版本的已审核主岗位归属 | 201 |

排除原因按候选门禁的首个失败条件计数；不代表原因相互独立。
PG 的治理、岗位及原始证据数据仅做读取，没有执行迁移、覆盖或全量图谱生成。

## 验证结果

- 后端全量测试：363 通过、2 跳过。
- 新 Docker 镜像内图谱相关测试：42 通过；使用隔离容器、禁用网络。
- 前端 lint：0 错误，存在既有的 Vue 格式等警告。
- 前端 typecheck：通过。
- 前端单元测试：85 通过。
- 前端 build：通过；存在既有的大包体等提示。
- 图谱相关 Playwright 测试：3 通过，覆盖星云/经典图谱、搜索、编辑、删除和回退。
- Docker 后端已重建并更新，四个业务服务均 healthy。
- 运行时确认 `sync_source=postgresql`，HTTP 模型配置已注入。
- 现有全量图谱 API 正常返回 974 个可视节点、1,484 条关系，
  `generated_from=local_sqlite_v2_index`。

本地旧 node_modules 缺少锁文件已声明的 three 等依赖，已使用
`pnpm install --frozen-lockfile` 对齐；没有修改依赖版本或锁文件。
验证使用 pnpm 11.25.0，关闭自动管理 pnpm 版本及运行前依赖自动安装；
后端使用本机已有 JobGraph-KG Python 环境，并在实际镜像内做了针对性复核。

## 真实模型联调的限制

用户明确授权了小样本真实模型联调。使用一个标准岗位的一条合格 JD，
调用项目已有的星火大模型配置，仅向临时目录写入结果，不发布图谱。

首次试验在 90 秒超时、2 次重试后失败；第二次使用 180 秒单次超时、
关闭自动重试，仍报告“连接星火 API 失败或请求超时”。没有成功生成新版本。
因此本次验证了真实 PG 读取以及测试环境中的完整生成/校验/索引链路，
不能声称真实模型端到端生成已经成功。

Docker 原先未注入模型凭据，已复用本机 `backend/.env` 中已有的 HTTP 配置
写入被 Git 忽略的根目录 `.env`，未将凭据写入代码、日志或提交。
模型响应问题仍待后续排查；本次没有执行 117 个岗位的全量模型同步。

## 修改文件

- `backend/app/repositories/data_governance/knowledge_graph_source.py`：PG 来源适配器。
- `backend/app/repositories/data_governance/file_knowledge_graph.py`：历史 ID 绑定。
- `backend/app/services/data_governance/knowledge_graph_sync.py`：来源选择、任务对接与索引刷新。
- `backend/app/services/data_governance/spark_knowledge_graph.py`：按已审核标准岗位分组。
- `backend/app/api/v1/endpoints/panorama_graph/graph.py`：PG 模式不再检查旧 JSON 文件。
- `backend/app/schemas/data_governance/knowledge_graph_sync.py`：任务来源字段。
- `backend/app/core/config.py`、`backend/.env.example`、`docker-compose.yml`：来源配置。
- `backend/tests/test_knowledge_graph_postgres_sync.py`：门禁、SQL 归属、异常、版本与索引测试。
- `frontend/src/api/graph.ts`、`frontend/src/types/knowledgeGraph.ts`：同步响应与 Mock 对齐。
- `docs/API_CONTRACT.md`、`docs/PROJECT_OVERVIEW.md`、`docs/USER_GUIDE.md`、
  `docs/IMPLEMENTATION_PLAN.md` 与本记录：同步行为和验证说明。

代码没有提交或推送至 GitHub。
