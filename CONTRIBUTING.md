# 贡献与 GitHub 协作

围绕一个明确问题提交一个可验证的变更。`main` 保持稳定集成，短期分支承载开发，PR 记录变更理由、测试结果与审查结论。

## 工作流

`同步 main → 创建分支 → 实现与测试 → Draft PR → 审查与 CI → Squash merge → 清理分支`

| 分支 | 用途 | 示例 |
|---|---|---|
| `main` | 已通过检查的集成版本 | 不直接开发 |
| `feat/*` | 新功能 | `feat/resume-evidence` |
| `fix/*` | 缺陷修复 | `fix/task-reconnect` |
| `chore/*` / `docs/*` | 工程维护与文档 | `docs/quickstart` |

## 分支

- `main` 是可交付分支，只接受通过 PR 的合并。
- 功能使用 `feat/<topic>`，缺陷使用 `fix/<topic>`，文档或依赖使用 `chore/<topic>`。
- 一个分支只处理一个问题，分支从最新 `origin/main` 创建。
- 不要直接在 `main` 上开发，也不要把本地数据库、`.env`、简历、日志或 ZIP 交付包提交进 PR。
- 版本 ZIP 是交付产物，应附在 GitHub Release；不直接提交到源码历史。

```bash
git fetch origin --prune
git switch -c feat/short-topic origin/main
```

## 提交与 PR

提交标题使用 `feat:`、`fix:`、`chore:`、`test:` 或 `docs:` 前缀，正文说明原因和验证方式。PR 应包含：

- 目标和用户可见变化；
- 关键修改文件或接口；
- `frontend` 的 lint、typecheck、unit test、build 结果；
- `backend` 的 pytest 结果；
- 数据库迁移、环境变量和已知风险。

PR 必须以 `main` 为目标，保持小而可审查。CI 全绿并完成至少一名维护者 review 后再合并；冲突应在功能分支上解决，避免在 GitHub 页面堆叠自动生成的 merge commit。

Draft PR 用于尽早展示工作，完成前不要标记为 Ready。推荐在仓库 Settings 中为 `main` 启用 PR、审查和状态检查要求，并禁止 force push。本文是协作约定，实际保护是否生效以 GitHub 设置为准。

检查项名称：`Frontend lint, typecheck, test and build`、`Backend tests`。没有冲突只表示 Git 能组合文件，不代表测试通过或业务行为正确。

## 合并与发布

默认使用 squash merge，让一个 PR 对应一个清晰变更。合并前先同步分支：

下面的 rebase 适用于自己独占的短期分支。多人共用分支时应先协调，或合并最新 `origin/main` 后普通推送，避免改写他人的提交历史。

```bash
git fetch origin
git rebase origin/main
pnpm --dir frontend lint
pnpm --dir frontend typecheck
pnpm --dir frontend test:unit
pnpm --dir frontend build
backend/.venv/bin/python -m pytest -q
git push --force-with-lease origin feat/short-topic
```

合并后删除功能分支。只有可复现的交付版本才创建 `v<major>.<minor>.<patch>` 标签；不要用日期 ZIP 文件名代替版本标签。

若本地 `main` 有未发布提交，先建立备份分支并核对差异；不要直接 reset。新任务可直接从 `origin/main` 建分支，避免把旧提交再次带入 PR。

## 冲突处理

```bash
git fetch origin --prune
git rebase origin/main
git status
# 逐个编辑冲突文件，删除 <<<<<<< / ======= / >>>>>>> 标记
git add <resolved-files>
git rebase --continue
git diff --check
```

先处理数据模型/API，再处理前端类型和页面，最后更新测试与文档。若同一功能在多个长期分支重复实现，应保留最新 PR，关闭旧 PR，避免交叉合并同一批文件。
