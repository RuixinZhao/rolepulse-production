# RolePulse 人岗匹配自动化评测 CLI

本文档说明如何用合成基准集对 RolePulse 执行可复现、可审计的 JD 解析、简历抽取、能力图谱和人岗匹配评测。所有命令均从仓库的 `backend` 目录执行。

当前基准集包含 120 条 JD、360 份虚构简历和 720 个人岗对，划分为 `dev`、`validation` 和 `blind_test`。数据全部为合成数据，不含真实候选人个人信息。

## 1. 评测轨道与结果边界

| 轨道 | 命令 | 系统输入 | 主要检查 |
|---|---|---|---|
| JD 解析 | `run --track jd` | 原始 JD 文本 | 岗位名、技能及必备/可选类型、职责 |
| 简历抽取 | `run --track resume` | DOCX/PDF 合成简历 | 基本信息、技能、熟练度、项目及证据定位 |
| 能力图谱 | 随 JD 轨道评分 | JD 解析结果中的图谱或兼容字段 | 岗位/技能/职责节点，岗位—职责、岗位—技能类型、职责—技能关系 |
| HTTP 系统对象匹配 | `run --track matching` | 经审计 ID map 指向的系统 JD/简历对象 | 匹配分数、硬门槛、high/medium/low 标签和技能状态 |
| 纯匹配器隔离测试 | `run-matcher` | Gold 结构化 JD/简历，不含匹配标签 | 仓库 MatchEngine 自身的算法效果 |

`run-matcher` 与 HTTP 匹配轨道必须分开报告。前者绕过了 JD 和简历抽取误差，只能用来定位匹配算法问题，不能宣称为真实业务的端到端准确率，更不能外推为真实招聘录用效果。只有当岗位对象和简历对象均能证明由本次原始输入创建、且对象创建日志与 ID map 一并归档时，HTTP 匹配结果才可称为“原始输入端到端”；否则应称为“系统对象匹配”。

为避免标签泄漏，HTTP 适配器会递归拒绝任何包含 `gold`、`reference_rule`、`scenario` 或 `generation_scenario` 的请求载荷；匹配请求只使用公开的 case/job/resume 关联与系统 ID map。`run-matcher` 会读取 JD/简历 Gold 来建立结构化输入，但生成预测时不读取匹配标签或技能状态 Gold；`dev_calibrated` 的唯一额外例外是读取 dev 迁移注释来校准迁移目录。

## 2. 环境与依赖

```bash
cd /Users/zhaoruixin/Desktop/graph/jobgraph-kg/backend
python3 -m pip install -r requirements.txt
```

完整依赖是最稳妥的运行方式。如只运行部分命令，需注意：

- `validate-dataset`、`score` 和 `materialize-resumes --mode fast` 可在纯 Python 标准库环境运行；无 `python-docx` 时会生成最小合法 DOCX。
- HTTP `run` 需要 `httpx`，并且需要已启动的 RolePulse API。
- `materialize-resumes --mode faithful` 的 PDF、双栏 PDF 和扫描 PDF 需要 `PyMuPDF`；高保真 DOCX 建议安装 `python-docx`。
- `run-matcher --transfer-mode system` 需要后端依赖、SQLAlchemy 以及可读的系统数据库；缺少 SQLAlchemy 时会以退出码 `1` 结束并提示安装 `requirements.txt`。`none` 在 SQLAlchemy 缺失时仍可使用标准库兼容引擎运行。

启动后端并检查健康状态：

```bash
npm run dev
```

另开终端：

```bash
curl http://127.0.0.1:5172/api/v1/health
```

CLI 总帮助：

```bash
python3 -m app.evaluation.cli --help
```

## 3. 建议的路径变量和环境变量

下面的路径与当前工作区一致：

```bash
export ROLEPULSE_BENCHMARK_DIR=/Users/zhaoruixin/Desktop/graph/outputs/rolepulse_benchmark_20260826/machine_readable
export ROLEPULSE_EVAL_OUTPUT_ROOT=/Users/zhaoruixin/Desktop/graph/outputs/rolepulse_evaluation_runs
```

HTTP 评测可用环境变量：

```bash
export ROLEPULSE_API_BASE_URL=http://127.0.0.1:5172/api/v1
export ROLEPULSE_EVAL_ACCOUNT='eval-account@example.invalid'
export ROLEPULSE_EVAL_PASSWORD='replace-with-a-dedicated-secret'
```

| 变量 | 作用 |
|---|---|
| `ROLEPULSE_API_BASE_URL` | HTTP 适配器根地址，默认 `http://127.0.0.1:5172/api/v1` |
| `ROLEPULSE_EVAL_ACCOUNT` | 简历和匹配轨道的专用评测账号 |
| `ROLEPULSE_EVAL_PASSWORD` | 专用评测账号密码 |
| `ROLEPULSE_EVALUATION_CJK_FONT` | `faithful` PDF 模式找不到系统中文字体时，指向 `.ttf`/`.otf`/`.ttc` 文件 |
| `BACKEND_DATABASE_URL` | 后端和 `run-matcher --transfer-mode system` 使用的数据库 URL |

可用 `--account-env` 和 `--password-env` 换成其他环境变量名，避免将密码写入命令行、脚本或报告。

## 4. 数据集完整性校验

任何测试前先执行：

```bash
python3 -m app.evaluation.cli validate-dataset \
  --dataset-dir "$ROLEPULSE_BENCHMARK_DIR"
```

该命令会校验：

- 必需文件和 `manifest.json` 结构；
- manifest 中每个数据文件的 SHA-256，并按生成器算法重新计算整体 `dataset_sha256`；
- JD、简历、匹配对数量和 split 分布；
- 标签、外键、技能 ID、原文 hash、硬门槛一致性、人岗对唯一性、简历覆盖率和迁移关系合法性。

成功时输出 `"status": "valid"`。如哈希不匹配，不要绕过校验；应恢复原数据包或创建有新版本号和新 manifest 的数据集。

## 5. 物化可上传简历

快速回归模式会把每份简历生成 DOCX：

```bash
python3 -m app.evaluation.cli materialize-resumes \
  --dataset-dir "$ROLEPULSE_BENCHMARK_DIR" \
  --split dev \
  --mode fast \
  --output-dir "$ROLEPULSE_EVAL_OUTPUT_ROOT/materialized/dev-fast"
```

版式高保真模式会保留基准中指定的 DOCX、可搜索 PDF、双栏 PDF 或扫描 PDF，用于测试 OCR 和复杂版式：

```bash
python3 -m app.evaluation.cli materialize-resumes \
  --dataset-dir "$ROLEPULSE_BENCHMARK_DIR" \
  --split validation \
  --mode faithful \
  --output-dir "$ROLEPULSE_EVAL_OUTPUT_ROOT/materialized/validation-faithful"
```

输出目录包含：

- `resume_files.json`：每个 `RES-*` 的绝对路径、格式、SHA-256 和字节数，作为 HTTP 简历轨道的输入 manifest；
- `materialization_run.json`：数据集哈希、split、模式、数量和运行环境；
- `RES-*.docx`/`RES-*.pdf`：实际上传的合成文档。

`--split all` 可一次物化全部简历。正式盲测建议仅物化 `blind_test` 并加 `--frozen`，输出目录必须为新建或空目录。

HTTP 适配器会要求 `resume_files.json` 每条记录都包含合法的 SHA-256 和正整数字节数，并核对同目录 `materialization_run.json` 中的数据集 ID、数据集 SHA-256 和 split。文档路径必须位于 manifest 所在目录内；文件被替换、损坏、交换或指向目录外时，会在对应上传请求发出前终止。已经成功上传并保存 `system_resume_id` 的样本在安全续跑时不再依赖本地源文件仍然存在。

## 6. 通过真实 HTTP API 运行三轨评测

`run` 会先采集系统原始预测，再立即评分并生成报告。`--track` 可以重复使用，也可写成 `--track jd,resume,matching` 或 `--track all`。

### 6.1 JD 解析与能力图谱

JD 轨道不需要登录：

```bash
python3 -m app.evaluation.cli run \
  --dataset-dir "$ROLEPULSE_BENCHMARK_DIR" \
  --split dev \
  --track jd \
  --base-url "$ROLEPULSE_API_BASE_URL" \
  --output-dir "$ROLEPULSE_EVAL_OUTPUT_ROOT/http/dev-jd"
```

适配器调用 `POST /api/v1/enterprise/jd/analyze`。能力图谱可位于 `capability_graph`、`knowledge_graph` 或 `graph` 字段；若没有独立图谱对象，评分器会把顶层 `normalized_title`、`skills`/`required_skills`/`optional_skills` 和 `responsibilities` 作为兼容图谱。职责—技能关系需通过每条职责的 `linked_skill_ids`/`skill_ids`/`skills` 或顶层 `responsibility_skills` 输出，否则图谱关系召回率会下降。

### 6.2 简历上传、解析与确认

先物化同一 split 的简历，然后运行：

```bash
python3 -m app.evaluation.cli run \
  --dataset-dir "$ROLEPULSE_BENCHMARK_DIR" \
  --split dev \
  --track resume \
  --base-url "$ROLEPULSE_API_BASE_URL" \
  --resume-files-manifest "$ROLEPULSE_EVAL_OUTPUT_ROOT/materialized/dev-fast/resume_files.json" \
  --output-dir "$ROLEPULSE_EVAL_OUTPUT_ROOT/http/dev-resume"
```

该轨道依次执行上传、发起解析、轮询解析状态、读取 profile 和确认证据。默认单次 HTTP 超时 30 秒、解析总超时 600 秒、轮询间隔 1 秒，可分别用 `--timeout-seconds`、`--parse-timeout-seconds` 和 `--poll-interval-seconds` 调整。

成功后会在预测目录生成 `resume_id_map.json`，后续匹配轨道可直接使用。

### 6.3 HTTP 系统对象人岗匹配

匹配 API 使用系统数据库 ID，而基准集使用 `JOB-*` 和 `RES-*`，因此必须提供 ID map。命令会先检查本 split 中的所有映射；如有缺失，不会发出任何匹配请求。

```bash
python3 -m app.evaluation.cli run \
  --dataset-dir "$ROLEPULSE_BENCHMARK_DIR" \
  --split dev \
  --track matching \
  --base-url "$ROLEPULSE_API_BASE_URL" \
  --job-id-map /absolute/path/to/dev_job_id_map.json \
  --resume-id-map "$ROLEPULSE_EVAL_OUTPUT_ROOT/http/dev-resume/predictions/resume_id_map.json" \
  --output-dir "$ROLEPULSE_EVAL_OUTPUT_ROOT/http/dev-matching"
```

适配器调用 `POST /api/v1/matches`。匹配标签的固定推导规则是：

```text
hard_gate_passed = false       -> low
score >= 75                    -> high
55 <= score < 75               -> medium
score < 55                     -> low
```

硬门槛优先于分数。匹配 Gold 正式标签只读取 `matching_gold.gold.label`，评分时不使用 `reference_rule.label`、`reference_rule.score`、`scenario` 或 `generation_scenario`。

岗位与简历 map 的原文件 SHA-256、规范化内容 SHA-256、条目数和来源会写入 HTTP 运行契约。同一次运行刚解析出的简历映射作为本次运行的来源；若外部 `--resume-id-map` 与之存在重复 key，CLI 会拒绝运行，不允许静默覆盖。ID map 契约只能证明“本次使用了哪些对象”，不能自动证明这些对象由原始 JD/简历生成；如需对外报告端到端成绩，还必须归档对应对象的创建任务和来源记录。

### 6.4 一次运行三轨

一次运行三轨时，简历轨道产生的系统简历 ID 会直接供本次匹配使用，因而可省略 `--resume-id-map`；`--job-id-map` 仍为必需。

```bash
python3 -m app.evaluation.cli run \
  --dataset-dir "$ROLEPULSE_BENCHMARK_DIR" \
  --split validation \
  --track all \
  --base-url "$ROLEPULSE_API_BASE_URL" \
  --resume-files-manifest "$ROLEPULSE_EVAL_OUTPUT_ROOT/materialized/validation-faithful/resume_files.json" \
  --job-id-map /absolute/path/to/validation_job_id_map.json \
  --output-dir "$ROLEPULSE_EVAL_OUTPUT_ROOT/http/validation-all"
```

### 6.5 断点续跑

`run --resume` 会读取已有 `predictions/*.jsonl`，跳过有效的已成功样本，并从简历上传/解析/确认的已保存阶段继续。空预测不会被视为成功。

```bash
python3 -m app.evaluation.cli run \
  --dataset-dir "$ROLEPULSE_BENCHMARK_DIR" \
  --split dev \
  --track resume \
  --resume \
  --resume-files-manifest "$ROLEPULSE_EVAL_OUTPUT_ROOT/materialized/dev-fast/resume_files.json" \
  --output-dir "$ROLEPULSE_EVAL_OUTPUT_ROOT/http/dev-resume"
```

HTTP 首次运行会在 `predictions/http_run_contract.json` 写入续跑契约，绑定数据集 ID/SHA-256、split、API base URL、轨道集合、物化 manifest 和 ID map 的文件/内容指纹。续跑时任一配置或输入漂移都会被拒绝；存在旧预测但缺少契约时同样拒绝复用。

注意：冻结运行要求新建或空输出目录，因此当前 CLI 不支持在非空目录中对 `blind_test --frozen` 断点续跑。正式盲测前应先在 validation 上确认稳定性，并为盲测预留完整运行窗口。

## 7. ID map 格式

### 7.1 岗位 ID map

简单形式：

```json
{
  "JOB-0001": "system-job-uuid-1",
  "JOB-0002": "system-job-uuid-2"
}
```

如需固定到具体岗位版本，使用对象形式：

```json
{
  "mapping": {
    "JOB-0001": {
      "system_job_id": "system-job-uuid-1",
      "system_job_version_id": "system-job-version-uuid-1"
    },
    "JOB-0002": {
      "job_id": "system-job-uuid-2",
      "job_version_id": "system-job-version-uuid-2"
    }
  }
}
```

JD 预测响应如果包含 `job_id` 或 `role_id`，会在 `jd_predictions.jsonl` 的 `system_job_id` 字段保留，可用于制作 map。如 JD 分析接口不创建持久化岗位，应先通过系统正常岗位创建/发布流程建立对象，再由评测人员维护显式映射，不要根据标题模糊猜测 ID。

### 7.2 简历 ID map

简历轨道自动产生的文件为：

```json
{
  "RES-0001": "system-resume-uuid-1",
  "RES-0002": "system-resume-uuid-2"
}
```

也接受下列对象形式：

```json
{
  "mapping": {
    "RES-0001": {"system_resume_id": "system-resume-uuid-1"},
    "RES-0002": {"resume_id": "system-resume-uuid-2"}
  }
}
```

map 必须使用基准集 ID 作为 key，且仅对应同一 split 和同一次已冻结的系统数据。

## 8. 运行纯 MatchEngine 隔离测试

不使用迁移关系的最小可复现基线：

```bash
python3 -m app.evaluation.cli run-matcher \
  --dataset-dir "$ROLEPULSE_BENCHMARK_DIR" \
  --split dev \
  --transfer-mode none \
  --evaluation-month 2026-08 \
  --output-dir "$ROLEPULSE_EVAL_OUTPUT_ROOT/matcher/dev-none"
```

使用仓库数据库中当前迁移关系：

```bash
python3 -m app.evaluation.cli run-matcher \
  --dataset-dir "$ROLEPULSE_BENCHMARK_DIR" \
  --split validation \
  --transfer-mode system \
  --evaluation-month 2026-08 \
  --output-dir "$ROLEPULSE_EVAL_OUTPUT_ROOT/matcher/validation-system"
```

`--evaluation-month` 必须是 `YYYY-MM`，用于固定技能时效性计算，避免相同代码在不同日期得到不同分数。

`dev_calibrated` 会只从 development Gold 的迁移注释建立迁移边：

```bash
python3 -m app.evaluation.cli run-matcher \
  --dataset-dir "$ROLEPULSE_BENCHMARK_DIR" \
  --split validation \
  --transfer-mode dev_calibrated \
  --evaluation-month 2026-08 \
  --output-dir "$ROLEPULSE_EVAL_OUTPUT_ROOT/matcher/validation-dev-calibrated"
```

该结果必须标记为“基于 dev Gold 校准”，与未修改系统基线分开报告。`run-matcher` 在 `predictions/` 中生成两个审计文件：

- `matching_run_metadata.json`：记录引擎后端、迁移来源、边数量、catalog 哈希、成功/失败/重试数量和解读警告；
- `matching_run_contract.json`：冻结续跑契约，包括 dataset ID/SHA-256、split、`evaluation_month`、`transfer_mode`、迁移来源、边数量、catalog SHA-256、预测 schema 版本、匹配器实现 SHA-256 和 `engine_backend`。

如运行中断，可使用原输出目录和 `--resume` 继续：

```bash
python3 -m app.evaluation.cli run-matcher \
  --dataset-dir "$ROLEPULSE_BENCHMARK_DIR" \
  --split dev \
  --transfer-mode none \
  --evaluation-month 2026-08 \
  --resume \
  --output-dir "$ROLEPULSE_EVAL_OUTPUT_ROOT/matcher/dev-none"
```

续跑时 CLI 会校验契约；数据集、split、评估月份、迁移模式/catalog 或引擎后端任一不一致，都会拒绝复用旧预测。如 `matching_predictions.jsonl` 存在但契约文件缺失，也会拒绝不安全的续跑。

续跑只跳过已有成功预测；旧检查点中的失败记录会先被安全移除并自动重试，避免失败样本被永久当成已完成，也避免 JSONL 中出现重复 `case_id`。

此续跑能力用于 dev/validation 调试。与 HTTP `run` 相同，`blind_test --frozen` 要求新建或空输出目录，不能在原非空目录中续跑。

## 9. 对已有预测文件单独评分

`score` 不调用系统 API，适用于重复分析已冻结预测或接入其他系统。

```bash
python3 -m app.evaluation.cli score \
  --dataset-dir "$ROLEPULSE_BENCHMARK_DIR" \
  --split dev \
  --track all \
  --predictions-dir /absolute/path/to/predictions \
  --output-dir "$ROLEPULSE_EVAL_OUTPUT_ROOT/scored/dev-existing"
```

`--predictions-dir` 中按轨道使用固定文件名：

```text
jd_predictions.jsonl
resume_predictions.jsonl
matching_predictions.jsonl
```

每行是一个 JSON 对象，建议用统一外层包装：

```json
{"jd_id":"JOB-0001","prediction":{"normalized_title":"具身智能数据工程师","required_skills":["Python3"],"optional_skills":[],"responsibilities":[{"description":"建设机器人数据流程","linked_skill_ids":["skill_6e3604888c4b"]}]},"latency_ms":120.5}
```

```json
{"resume_id":"RES-0001","prediction":{"basic_info":{"name":"赵沐辰","target_role":"具身智能数据工程师"},"skills":[{"skill_id":"skill_6e3604888c4b","name":"Python3","proficiency":3,"project_id":"PRJ-1","evidence_line":8}],"projects":[{"id":"PRJ-1","name":"机器人数据项目"}]},"latency_ms":350.0}
```

```json
{"case_id":"CASE-00001","prediction":{"score":90,"hard_gate_passed":true,"matched_skill_ids":["skill_6e3604888c4b"],"partial_skill_ids":[],"missing_skill_ids":[],"insufficient_evidence_ids":[],"transferable_skills":[]},"latency_ms":18.2}
```

预测文件可缺少样本，但缺失样本会作为错误保留在评分分母中，不会因“没输出”而被忽略。预测目录只能包含当前 split 的样本；其他 split 的 ID、未知 ID、重复 ID 或非法 JSONL 会直接使评分失败。

## 10. 门禁、指标和输出文件

默认验收门禁为：

| 轨道 | 门禁 | 目标 |
|---|---|---:|
| JD | `jd_core_micro_f1` | ≥ 0.90 |
| 能力图谱 | `capability_graph_node_f1` | ≥ 0.90 |
| 能力图谱 | `capability_graph_relation_f1` | ≥ 0.90 |
| 能力图谱 | `capability_graph_required_skill_recall` | ≥ 0.95 |
| 简历 | `resume_skill_micro_f1` | ≥ 0.90 |
| 匹配 | `matching_accuracy` | ≥ 0.90 |
| 匹配 | `matching_macro_f1` | ≥ 0.90 |

报告同时记录 micro/macro precision、recall、F1、混淆矩阵、bootstrap 95% 置信区间、预测覆盖率、硬门槛漏判率、按难度/文档格式/岗位/场景的分层结果和 Top 错误。

`run`、`run-matcher` 和 `score` 的报告目录包含：

| 文件 | 内容 |
|---|---|
| `report.md` | 人可读摘要、门禁、覆盖范围和审计说明 |
| `summary.json` | 核心指标、门禁、错误数和运行元数据 |
| `metrics.json` | 全量指标、置信区间、覆盖率和字段支持情况 |
| `confusion_matrix.csv` | matching high/medium/low 混淆矩阵；未评 matching 时为空 |
| `stratified_metrics.csv` | JD、简历和匹配的分层结果 |
| `errors_all.jsonl` | 全部字段级/样本级错误 |
| `errors_top20.jsonl` | 按严重度和任务排序的前 20 条错误 |
| `<track>_details.csv/jsonl` | 每样本的分数、是否正确、是否缺失和延迟 |
| `run_manifest.json` | 数据集哈希、split、阈值、随机种子、Git commit/dirty 状态和环境 |
| `predictions/*.jsonl` | `run`/`run-matcher` 采集的原始可审计预测 |
| `predictions/http_run_contract.json` | HTTP 数据集、split、API、物化文档和 ID map 指纹的续跑契约 |
| `predictions/matching_run_contract.json` | MatchEngine 数据集、split、时钟、迁移目录和引擎后端续跑契约 |
| `predictions/matching_run_metadata.json` | MatchEngine 隔离运行的迁移来源、catalog hash、引擎后端和执行统计 |

默认 bootstrap 次数为 1000，随机种子为 `20260826`。开发阶段可用 `--bootstrap-iterations` 和 `--seed` 显式调整；正式评测应在执行前固定并记录这两项。

CLI 退出码：

- `0`：校验/物化成功，或所选轨道全部通过门禁；
- `3`：评分完成，但至少一个门禁未通过；
- `2`：数据集、CLI 参数、ID map 文件格式或其他可预先解析的输入无效；
- `1`：HTTP、依赖、文档生成、匹配前置检查发现映射覆盖不完整、任一 HTTP 样本采集失败，或其他运行时错误。HTTP 采集失败时仍会尽量评分并写出报告，但不能被解释为单纯质量门禁失败。

CI 中不要把退出码 `3` 与脚本崩溃混为一谈：前者表示评测正常完成但质量未达标。

## 11. dev → validation → frozen blind 正式流程

### 阶段 A：development

1. 执行 `validate-dataset`，记录 `dataset_sha256`。
2. 在 `dev` 运行三轨和必要的 `run-matcher` 基线。
3. 仅在 dev 分析错误、调整提示词/字典/算法；如试验阈值，显式记录 `--high-threshold` 和 `--low-threshold`。
4. 对各难度、文档格式、岗位和匹配场景检查分层结果，不只看总分。

### 阶段 B：validation

1. 选定一套候选代码、提示词、技能归一化表、迁移边模式和评估月份。
2. 在 `validation` 上完整运行，不再使用 validation Gold 反向拟合单个样本。
3. 确认 API 稳定性、ID map 完整性、文档物化依赖和运行时间。
4. 将最终代码与配置提交，保证 Git worktree 无未记录变更，并归档 validation 报告。

### 阶段 C：frozen blind test

`blind_test` 必须使用 `--frozen`。冻结模式强制 high/medium 阈值为 75/55，并要求每个输出目录为新建或空目录。例如：

```bash
python3 -m app.evaluation.cli materialize-resumes \
  --dataset-dir "$ROLEPULSE_BENCHMARK_DIR" \
  --split blind_test \
  --frozen \
  --mode faithful \
  --output-dir "$ROLEPULSE_EVAL_OUTPUT_ROOT/frozen/blind-materialized"

python3 -m app.evaluation.cli run \
  --dataset-dir "$ROLEPULSE_BENCHMARK_DIR" \
  --split blind_test \
  --frozen \
  --track all \
  --resume-files-manifest "$ROLEPULSE_EVAL_OUTPUT_ROOT/frozen/blind-materialized/resume_files.json" \
  --job-id-map /absolute/path/to/frozen_blind_job_id_map.json \
  --output-dir "$ROLEPULSE_EVAL_OUTPUT_ROOT/frozen/blind-http-all"
```

正式执行时还应做到：

- 由未参与最后调参的评测人员或 CI 账号执行；
- 运行前固定 Git commit、后端配置、模型版本、prompt/字典、ID map、随机种子、bootstrap 次数和评估月份；
- 不在盲测过程中读取 Gold、查看中间错误后重跑，也不替换预测文件；
- 完成后将整个输出目录、数据集 manifest、Git commit 和系统配置一并归档。

`--frozen` 能强制关键 CLI 规则，但不能替代人员权限隔离和流程审计。数据包中存在 Gold 文件，所以竞赛级盲测应由管理者对 Gold 设置读取权限，或将预测收集与评分分成两个受控环节。

## 12. Gold 复核和对外声明要求

当前 matching Gold 是根据合成规则生成的草案标注，`manifest.json` 也明确标记了“双人独立复核+分歧仲裁”警告。在正式答辩、验收或对外发布成绩前，必须：

1. 由两名标注者独立复核冻结盲测集中的人岗匹配标签、硬门槛和关键技能状态；
2. 统计一致性，对所有分歧进行第三方仲裁，记录修改原因和标注版本；
3. 重新生成数据集版本号、文件 SHA-256 和 manifest，不得原地悄然替换 Gold；
4. 报告中明确说明这是合成基准结果，不代表真实候选人群、真实招聘决策或真实就业结果。

尤其不得将 `run-matcher` 在 Gold 结构化输入下的高分表述为“RolePulse 真实人岗匹配准确率”。可以说明的只是：在指定版本的合成规则基准上，当 JD 和简历已被正确结构化时，该匹配器达到了相应的隔离测试指标。
