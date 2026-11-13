# 仓库与本地代码核查（2026-10-21）

## 发现

- 仓库默认分支是 `main`。核查开始时，本地 `main` 比 `origin/main` 多 12 个提交；本地工作树另有 20 个已修改文件和 8 个未跟踪文件。
- `git ls-files -u` 没有未解决的索引冲突，当前源文件也没有残留 Git 冲突标记。现有风险主要来自长期分支和本地 `main` 与 GitHub 版本分叉，而非一次中断的 merge。
- `origin/codex/safe-latest` 比 `origin/main` 多一个简历提取修复提交。把它与本地已有工作合并时 Git 可自动合并，已经合入本次整理分支。
- 核查开始时，GitHub 唯一开放 PR 是 [#4](https://github.com/RuixinZhao/jobgraph-kg/pull/4)（`codex/job-radar-knowledge-graph` → `main`，97 个文件）。该旧分支与当前项目发生了广泛文件冲突；本地用三方合并预检发现 41 个冲突，涉及 API、知识图谱、前端、依赖锁文件、测试和文档。GitHub API 当时未给出可合并状态。
- 所有远端旧分支中，大多数提交已包含在本地历史或已过时；`codex/safe-latest` 的简历修复是本次发现的、尚未进入本地 `main` 的唯一最新独立提交。
- GitHub branches API 将 `main` 返回为 `protected=false`；查询 branch protection 和 rulesets 详情时 API 返回 403，因此未能读取具体规则。仓库同时允许 merge、squash、rebase 三种合并方式。请在 GitHub Settings 确认保护设置，再启用强制 PR、CI 和 review。
- 发现前端已加入的 85 项单元测试都通过，但 backend 有两个脆弱测试：岗位雷达测试的快照预期仍是 54 个隔离岗位，本地真实快照已经产生 55 个；另一个测试直接依赖开发者机器上的、被 `.gitignore` 忽略的 SQLite 数据库，因此本机得到 332 个岗位而断言仍写 12 个，干净 CI checkout 也无法可靠运行。
- 生成的 `docker-packages/rolepulse-docker-quickstart-20260903.zip` 是 22 MB 本地交付产物。本次只保存在本地，没有纳入 Git 提交。
- 本地 Compose 曾把 PostgreSQL 卷名从原来的 `storage_jobgraph_postgres_data` 改成 `jobgraph_postgres_data`。由于 Docker daemon 当时未运行，无法核对磁盘上的卷；改名会让已有数据库看起来像消失。本次恢复原卷名，同时保留由 Compose 管理的配置，避免悄悄切换到一个新空库。

## 凭据输出说明

排查 Compose 配置时曾执行配置展开命令，展开结果包含本机忽略文件 `.env` 中的环境值，并被工具输出显示。本地 `.env` 和 `backend/.env` 均被 Git 忽略，没有提交到当前分支；版本库中的 Compose 文件使用环境变量引用。若工具输出里的 Spark、数据库、Neo4j 或认证值是真实可用凭据，应在对应服务轮换。后续检查只验证 Compose 语法，不再打印展开后的环境配置。

## 本次整理

- 把核查前的本地改动提交到 `chore/repository-reconcile-20261020`，然后合并 `origin/codex/safe-latest`；保留完整 Git bundle、原始 diff 和本地文件归档于工作仓库的上一级目录 `repository-audit-backup-20261020/`。
- 将岗位目录幂等测试改为由测试自行创建小型 SQLite 样本库；更新岗位雷达快照计数到当前 100 条已治理 JD 数据的预期。
- 保留本地 Compose PostgreSQL 卷的原名称，避免启动时意外选用另一卷。
- 增加 GitHub Actions 前后端质量检查和 [`CONTRIBUTING.md`](../CONTRIBUTING.md)。
- 整理分支经 [PR #8](https://github.com/RuixinZhao/jobgraph-kg/pull/8) 审查、修复并通过最新提交的前后端 CI 后，于 2026-10-21 squash 合并到 `main`，合并提交为 `f64ffdfb248aa7fcb32c51e7237078f4b375292e`。本地 `main` 已同步；原本地历史保存在 `backup/main-before-pr8-squash-20261021` 分支。旧 PR #4 仍开放且 GitHub 标记为有冲突，尚未关闭，也未更改仓库保护设置。

## 仓库建议

### PR #8 合并前复查

后续检查发现最初的本地通过结果未覆盖干净 Linux CI 的系统依赖：后端采集器测试缺少 Node Playwright，PDF 评测样本生成缺少中文字体。质量工作流已补齐这两项依赖，不通过跳过测试解决失败。前端两项旧 E2E 断言已按现有交互更新：先展开演化明细再检查表格，图谱返回总览时核对节点数量与导航状态。

本地复验为后端 345 passed / 2 skipped、前端 85 项单元测试通过、15 项 Chromium Mock E2E 通过；lint 无错误，类型检查和构建通过。PR #8 最新提交的 GitHub 前后端检查均通过后完成合并。Docker 实际启动和真实模型服务调用不在本轮验证范围。

Linux 的 PDF 评测固定使用文泉驿字体：当前 PyMuPDF 与 Noto CJK 字体集合的子集压缩存在兼容问题，会生成约 13 MB 的小样本 PDF。保留原有 2 MB 体积断言，通过显式字体配置确保评测环境可重复。

README、Quickstart、贡献指南与 API 合同已同步整理；学习建议接口由旧 `/learning-blueprints` 改为 `/learning-guides`，需成套部署前后端，并配置星火才能生成 AI 建议。匹配目录包含合成评测岗位，其规模不代表真实招聘市场。

使用 `main` 作为稳定集成分支。每个改动从最新 `main` 新建一个短期 `feat/*`、`fix/*` 或 `chore/*` 分支；保持一个分支解决一个问题，提交小 PR，以 `main` 为目标。通过自动检查和至少一名维护者 review 后，用 squash merge 合并，并删除已合并的短期分支。生产 `main` 开启分支保护：禁止直接推送和 force push，要求 PR、CI 通过和 review。对已经过时并与主线广泛冲突的 PR 重新从最新 `main` 拣出仍需保留的实际功能，旧 PR 在替代 PR 确认后关闭；不要把几个相距很远的历史分支整体合进 `main`。
