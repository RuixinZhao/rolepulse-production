# RolePulse 人岗匹配测试方案与验证结果

生成日期：2026-08-30

本文档面向赛题演示和答辩，说明如何用合成基准集对 RolePulse 做自动化评测，并记录本次已执行的验证结果。数据集、候选人、岗位样本均为合成数据，不含真实个人隐私。

## 1. 测试目标

本轮测试覆盖四个层次：

| 层次 | 目标 | 对应命令 |
|---|---|---|
| 数据集校验 | 证明数据包结构、数量、哈希、外键、标签与硬门槛规则一致 | `validate-dataset` |
| 文档物化 | 将合成简历转为可上传 DOCX/PDF，并生成带哈希的 manifest | `materialize-resumes` |
| 匹配器隔离测试 | 在结构化 Gold JD/简历输入上验证 MatchEngine 的打分、硬门槛和标签逻辑 | `run-matcher` |
| 真实 HTTP 测试 | 调用本机 RolePulse API，采集系统真实输出，再按同一评分器评分 | `run` |

注意：`run-matcher` 是匹配算法隔离测试，绕过了 JD 解析和简历抽取误差；它可以说明匹配规则链路是否自洽，但不能宣传为真实招聘泛化准确率。真实端到端成绩必须通过 HTTP 三轨测试，并归档岗位对象、简历对象与 ID map 的来源。

## 2. 基准集概况

数据集位置：

```bash
/Users/zhaoruixin/Desktop/graph/outputs/rolepulse_benchmark_20260826/machine_readable
```

数据集 ID 与哈希：

```text
dataset_id: rolepulse-synth-benchmark-v1.0
dataset_sha256: e9bbbb382c5f8667f5c32037cd22ca72f50b2812ae13c56578d6aba71738c629
```

规模与划分：

| 项目 | 总量 | dev | validation | blind_test |
|---|---:|---:|---:|---:|
| 岗位 JD | 120 | 60 | 20 | 40 |
| 简历 | 360 | 120 | 120 | 120 |
| 人岗匹配对 | 720 | 360 | 120 | 240 |
| 岗位原型 | 20 | - | - | - |
| 技能目录 | 117 | - | - | - |

匹配标签分布：

| split | high | medium | low |
|---|---:|---:|---:|
| dev | 120 | 120 | 120 |
| validation | 40 | 40 | 40 |
| blind_test | 80 | 80 | 80 |

覆盖的 20 类岗位包括：具身智能数据工程师、AI Agent 编排工程师、模型评测运营工程师、大模型应用工程师、机器人算法工程师、实时数据平台工程师、多模态算法工程师、AI 安全评测工程师、云原生平台工程师、机器学习平台工程师、数据治理工程师、智能产品经理、大模型算法工程师、AI 训练与推理框架工程师、Java AI 应用开发工程师、前端可视化工程师、测试开发工程师、AIOps/SRE 工程师、知识图谱工程师、IoT 边缘计算工程师。

## 3. 自动化评测脚本

评测 CLI 已放在：

```text
/Users/zhaoruixin/Desktop/graph/jobgraph-kg/backend/app/evaluation
```

主要入口：

```bash
cd /Users/zhaoruixin/Desktop/graph/jobgraph-kg/backend
/Users/zhaoruixin/Desktop/graph/jobgraph-kg/backend/.venv/bin/python -m app.evaluation.cli --help
```

可用子命令：

| 命令 | 作用 |
|---|---|
| `validate-dataset` | 校验基准集 schema、数量、hash、split、外键、硬门槛、迁移关系 |
| `materialize-resumes` | 把 `resume_inputs` 物化成可上传文件，并写 `resume_files.json` |
| `score` | 对已有预测 JSONL 目录评分并生成报告 |
| `run` | 调真实 HTTP API 采集预测，再评分 |
| `run-matcher` | 调仓库 MatchEngine 做隔离匹配评测 |

相关测试文件：

```text
/Users/zhaoruixin/Desktop/graph/jobgraph-kg/backend/tests/test_rolepulse_evaluation_core.py
/Users/zhaoruixin/Desktop/graph/jobgraph-kg/backend/tests/test_rolepulse_evaluation_cli.py
/Users/zhaoruixin/Desktop/graph/jobgraph-kg/backend/tests/test_rolepulse_match_engine_runner.py
/Users/zhaoruixin/Desktop/graph/jobgraph-kg/backend/tests/test_evaluation_adapters_documents.py
```

## 4. 评分门禁

默认匹配标签规则：

```text
hard_gate_passed = false -> low
score >= 75             -> high
55 <= score < 75        -> medium
score < 55              -> low
```

默认验收门禁：

| 轨道 | 指标 | 目标 |
|---|---|---:|
| JD 解析 | `jd_core_micro_f1` | >= 0.90 |
| 能力图谱 | `capability_graph_node_f1` | >= 0.90 |
| 能力图谱 | `capability_graph_relation_f1` | >= 0.90 |
| 能力图谱 | `capability_graph_required_skill_recall` | >= 0.95 |
| 简历抽取 | `resume_skill_micro_f1` | >= 0.90 |
| 匹配 | `matching_accuracy` | >= 0.90 |
| 匹配 | `matching_macro_f1` | >= 0.90 |

安全约束：

- HTTP 请求会递归拒绝 `gold`、`reference_rule`、`scenario`、`generation_scenario`，防止答案泄漏。
- `blind_test` 必须加 `--frozen`，固定阈值为 high=75、low=55。
- 输出目录不能放在数据集目录内，冻结评测要求新建或空目录。
- HTTP 续跑会绑定数据集哈希、split、base URL、轨道、物化 manifest 和 ID map 指纹，防止配置漂移。
- 缺失预测保留在分母，不能通过漏报样本抬高成绩。

## 5. 本次执行命令

推荐统一使用后端虚拟环境：

```bash
cd /Users/zhaoruixin/Desktop/graph/jobgraph-kg/backend
export PY=/Users/zhaoruixin/Desktop/graph/jobgraph-kg/backend/.venv/bin/python
export ROLEPULSE_BENCHMARK_DIR=/Users/zhaoruixin/Desktop/graph/outputs/rolepulse_benchmark_20260826/machine_readable
```

语法与单元测试：

```bash
$PY -m py_compile app/evaluation/*.py
$PY -m unittest \
  tests.test_rolepulse_evaluation_core \
  tests.test_rolepulse_evaluation_cli \
  tests.test_rolepulse_match_engine_runner \
  tests.test_evaluation_adapters_documents -v
```

数据集严格校验：

```bash
$PY -m app.evaluation.cli validate-dataset \
  --dataset-dir "$ROLEPULSE_BENCHMARK_DIR"
```

dev 简历物化：

```bash
$PY -m app.evaluation.cli materialize-resumes \
  --dataset-dir "$ROLEPULSE_BENCHMARK_DIR" \
  --split dev \
  --mode fast \
  --output-dir /Users/zhaoruixin/Desktop/graph/outputs/rolepulse_docs_dev_20260830
```

匹配器隔离测试：

```bash
$PY -m app.evaluation.cli run-matcher \
  --dataset-dir "$ROLEPULSE_BENCHMARK_DIR" \
  --split dev \
  --transfer-mode none \
  --evaluation-month 2026-08 \
  --output-dir /Users/zhaoruixin/Desktop/graph/outputs/rolepulse_eval_dev_20260830 \
  --bootstrap-iterations 200 \
  --seed 20260826

$PY -m app.evaluation.cli run-matcher \
  --dataset-dir "$ROLEPULSE_BENCHMARK_DIR" \
  --split validation \
  --transfer-mode none \
  --evaluation-month 2026-08 \
  --output-dir /Users/zhaoruixin/Desktop/graph/outputs/rolepulse_eval_validation_20260830 \
  --bootstrap-iterations 200 \
  --seed 20260826

$PY -m app.evaluation.cli run-matcher \
  --dataset-dir "$ROLEPULSE_BENCHMARK_DIR" \
  --split blind_test \
  --frozen \
  --transfer-mode none \
  --evaluation-month 2026-08 \
  --output-dir /Users/zhaoruixin/Desktop/graph/outputs/rolepulse_eval_blind_frozen_20260830 \
  --bootstrap-iterations 200 \
  --seed 20260826
```

真实 HTTP JD 轨道：

```bash
curl -fsS --max-time 3 http://127.0.0.1:5172/api/v1/health

$PY -m app.evaluation.cli run \
  --dataset-dir "$ROLEPULSE_BENCHMARK_DIR" \
  --split validation \
  --track jd \
  --base-url http://127.0.0.1:5172/api/v1 \
  --output-dir /Users/zhaoruixin/Desktop/graph/outputs/rolepulse_http_jd_validation_venv_20260830 \
  --bootstrap-iterations 200 \
  --seed 20260826
```

## 6. 本次验证结果

### 6.1 工程测试

| 检查项 | 结果 |
|---|---|
| `py_compile app/evaluation/*.py` | 通过 |
| 新增评测相关单元测试 | 69/69 通过 |
| `git diff --check` | 通过，无空白错误 |
| 后端健康检查 | 通过，`service=jobgraph-kg-backend`，`mode=competition_demo` |

### 6.2 数据集校验

| 指标 | 结果 |
|---|---|
| `status` | `valid` |
| JD 数 | 120 |
| 简历数 | 360 |
| 人岗对数 | 720 |
| 岗位原型数 | 20 |
| 技能数 | 117 |
| 警告 | 匹配标签为 synthetic draft Gold，正式答辩前仍需双人独立复核 |

### 6.3 简历物化

| 项目 | 结果 |
|---|---|
| split | dev |
| mode | fast |
| 输入记录 | 120 |
| 生成文件 | 120 个 DOCX |
| manifest | `/Users/zhaoruixin/Desktop/graph/outputs/rolepulse_docs_dev_20260830/resume_files.json` |
| 运行记录 | `/Users/zhaoruixin/Desktop/graph/outputs/rolepulse_docs_dev_20260830/materialization_run.json` |

每条 manifest 都包含 `resume_id`、绝对路径、格式、SHA-256 和字节数。HTTP 简历轨道会在上传前复核这些字段。

### 6.4 MatchEngine 隔离测试结果

| split | 样本数 | 输出预测 | status | accuracy | macro-F1 | hard-gate miss | coverage | 门禁 |
|---|---:|---:|---|---:|---:|---:|---:|---|
| dev | 360 | 360 | passed | 1.000 | 1.000 | 0.000 | 1.000 | 通过 |
| validation | 120 | 120 | passed | 1.000 | 1.000 | 0.000 | 1.000 | 通过 |
| blind_test frozen | 240 | 240 | passed | 1.000 | 1.000 | 0.000 | 1.000 | 通过 |

对应报告：

```text
/Users/zhaoruixin/Desktop/graph/outputs/rolepulse_eval_dev_20260830/report.md
/Users/zhaoruixin/Desktop/graph/outputs/rolepulse_eval_validation_20260830/report.md
/Users/zhaoruixin/Desktop/graph/outputs/rolepulse_eval_blind_frozen_20260830/report.md
```

细粒度诊断：在 `--transfer-mode none` 下，匹配总标签仍全对，但部分“可迁移能力”没有走迁移目录，因此技能状态中的 `partial` 会被预测为 `missing`。例如 validation 的技能状态分类 accuracy 为 0.979167，macro-F1 为 0.845674；这不影响 high/medium/low 门禁，但说明后续如要展示技能级解释，应启用或完善迁移目录。

### 6.5 真实 HTTP JD 轨道结果

本机 API 健康检查通过，JD 轨道成功采集 20 条 validation 预测，HTTP 采集错误数为 0。但评分未通过门禁：

| 指标 | 实际值 | 目标 | 结果 |
|---|---:|---:|---|
| `jd_core_micro_f1` | 0.265625 | 0.90 | 未通过 |
| `jd_required_skill_recall` | 0.670000 | 参考指标 | 需改进 |
| `capability_graph_node_f1` | 0.500000 | 0.90 | 未通过 |
| `capability_graph_relation_f1` | 0.137640 | 0.90 | 未通过 |
| `capability_graph_required_skill_recall` | 0.060000 | 0.95 | 未通过 |
| `jd_prediction_coverage` | 1.000000 | 1.00 | 已覆盖 |

输出报告：

```text
/Users/zhaoruixin/Desktop/graph/outputs/rolepulse_http_jd_validation_venv_20260830/report.md
/Users/zhaoruixin/Desktop/graph/outputs/rolepulse_http_jd_validation_venv_20260830/errors_top20.jsonl
```

主要问题：

- 系统能返回岗位名，validation 标题准确率为 0.60。
- 技能实体识别有一定基础，`skill_entity_micro.f1=0.741818`，但 required/optional 类型识别弱，`typed_skill_micro.f1=0.305455`。
- 当前 HTTP JD 输出中 `required_skills` 大量为空，技能被放入 `optional_skills`，导致必备技能召回和能力图谱必备技能召回偏低。
- 职责常被整段原文或元信息污染，`responsibility_micro.f1=0.142132`。
- 能力图谱缺少职责-技能关系，`capability_graph_responsibility_skill_micro.f1=0.0`。

## 7. 典型案例

以下案例来自 dev split 的 `JOB-0001`，岗位为“具身智能数据工程师”。

| case | 场景 | 候选人 | Gold | 系统隔离分数 | 硬门槛 | 判定说明 |
|---|---|---|---|---:|---|---|
| CASE-00001 | 直接匹配：核心技能、等级、经验与项目证据充分 | 赵沐辰 | high | 89.5 | 通过 | 核心门槛满足，7 项技能匹配，只有 1 项非核心缺口 |
| CASE-00002 | 可迁移匹配：硬门槛满足，一项能力由相邻技能迁移 | 钱沐辰 | high | 84.1 | 通过 | 标签判 high；在 `transfer-mode none` 下迁移技能会被细粒度诊断为 missing |
| CASE-00003 | 可补齐缺口：硬门槛通过，但一项非核心必备能力不足 | 孙沐辰 | medium | 73.8 | 通过 | 分数落在 55-75 区间，缺口可补齐，不触发硬门槛失败 |
| CASE-00004 | 证据不足：技能名称命中，但项目证据与量化结果偏弱 | 李沐辰 | medium | 69.3 | 通过 | 多个技能为证据不足，适合面试复核而非直接淘汰 |
| CASE-00005 | 硬门槛缺失：首要核心技能没有可靠证据 | 周沐辰 | low | 59.0 | 未通过 | 即使分数高于 55，硬门槛失败优先，最终判 low |
| CASE-00006 | 关键词陷阱：否定句出现岗位关键词，实际能力来自不相关方向 | 吴沐辰 | low | 47.5 | 未通过 | 简历出现关键词但语义为否定或调研，项目证据不支持能力 |

真实 HTTP JD 典型错误：

| 样本 | 岗位 | 现象 | 影响 |
|---|---|---|---|
| JOB-0004 | 具身智能数据工程师 | 系统识别岗位名正确，但 `required_skills=[]`，9 个技能都进入 optional；职责包含企业、薪资、发布日期等整段文本 | 必备技能召回和职责抽取大幅扣分 |
| JOB-0010 | AI Agent 编排工程师 | 岗位名正确，但 OCR 噪声样本中只抽到部分职责，并产生 `unknown:任务规划` | 图谱节点和关系产生 FP/FN |

## 8. 如何继续测试完整系统

### 8.1 快速自检

```bash
cd /Users/zhaoruixin/Desktop/graph/jobgraph-kg/backend
export PY=/Users/zhaoruixin/Desktop/graph/jobgraph-kg/backend/.venv/bin/python
export ROLEPULSE_BENCHMARK_DIR=/Users/zhaoruixin/Desktop/graph/outputs/rolepulse_benchmark_20260826/machine_readable

$PY -m app.evaluation.cli validate-dataset \
  --dataset-dir "$ROLEPULSE_BENCHMARK_DIR"

$PY -m app.evaluation.cli run-matcher \
  --dataset-dir "$ROLEPULSE_BENCHMARK_DIR" \
  --split validation \
  --transfer-mode none \
  --evaluation-month 2026-08 \
  --output-dir /Users/zhaoruixin/Desktop/graph/outputs/rolepulse_eval_validation_quick \
  --bootstrap-iterations 200 \
  --seed 20260826
```

### 8.2 测真实 API 的 JD 轨道

先启动后端：

```bash
cd /Users/zhaoruixin/Desktop/graph/jobgraph-kg
npm run dev
```

另开终端：

```bash
cd /Users/zhaoruixin/Desktop/graph/jobgraph-kg/backend
export PY=/Users/zhaoruixin/Desktop/graph/jobgraph-kg/backend/.venv/bin/python
export ROLEPULSE_BENCHMARK_DIR=/Users/zhaoruixin/Desktop/graph/outputs/rolepulse_benchmark_20260826/machine_readable

$PY -m app.evaluation.cli run \
  --dataset-dir "$ROLEPULSE_BENCHMARK_DIR" \
  --split validation \
  --track jd \
  --base-url http://127.0.0.1:5172/api/v1 \
  --output-dir /Users/zhaoruixin/Desktop/graph/outputs/rolepulse_http_jd_validation_next \
  --bootstrap-iterations 200 \
  --seed 20260826
```

### 8.3 测真实 API 的简历轨道

需要专用评测账号环境变量：

```bash
export ROLEPULSE_EVAL_ACCOUNT='eval-account@example.invalid'
export ROLEPULSE_EVAL_PASSWORD='replace-with-a-dedicated-secret'
```

先生成上传文件：

```bash
$PY -m app.evaluation.cli materialize-resumes \
  --dataset-dir "$ROLEPULSE_BENCHMARK_DIR" \
  --split validation \
  --mode fast \
  --output-dir /Users/zhaoruixin/Desktop/graph/outputs/rolepulse_docs_validation_next
```

再跑简历抽取评测：

```bash
$PY -m app.evaluation.cli run \
  --dataset-dir "$ROLEPULSE_BENCHMARK_DIR" \
  --split validation \
  --track resume \
  --base-url http://127.0.0.1:5172/api/v1 \
  --resume-files-manifest /Users/zhaoruixin/Desktop/graph/outputs/rolepulse_docs_validation_next/resume_files.json \
  --output-dir /Users/zhaoruixin/Desktop/graph/outputs/rolepulse_http_resume_validation_next \
  --bootstrap-iterations 200 \
  --seed 20260826
```

### 8.4 测真实 API 的人岗匹配轨道

匹配轨道必须准备岗位 ID map。当前系统只内置部分岗位对象，跑满 720 对前需要先导入剩余岗位，或至少为当前 split 中全部 `JOB-*` 建立明确映射。

岗位 ID map 示例：

```json
{
  "mapping": {
    "JOB-0004": {
      "system_job_id": "system-job-uuid",
      "system_job_version_id": "system-job-version-uuid"
    }
  }
}
```

有岗位 map 和简历轨道输出的 `resume_id_map.json` 后执行：

```bash
$PY -m app.evaluation.cli run \
  --dataset-dir "$ROLEPULSE_BENCHMARK_DIR" \
  --split validation \
  --track matching \
  --base-url http://127.0.0.1:5172/api/v1 \
  --job-id-map /absolute/path/to/validation_job_id_map.json \
  --resume-id-map /Users/zhaoruixin/Desktop/graph/outputs/rolepulse_http_resume_validation_next/predictions/resume_id_map.json \
  --output-dir /Users/zhaoruixin/Desktop/graph/outputs/rolepulse_http_matching_validation_next \
  --bootstrap-iterations 200 \
  --seed 20260826
```

## 9. 结论

本次自动化评测框架已经可用，且已在本机完成以下验证：

- 数据集严格校验通过，规模满足 100+ 且覆盖 20 类岗位。
- 文档物化链路可生成可上传简历文件。
- MatchEngine 隔离链路在 dev、validation、frozen blind_test 三个 split 上都能完整产出预测和审计报告，匹配标签门禁通过。
- 真实 HTTP JD 轨道可以完成采集和评分，但当前系统 JD 解析与能力图谱输出未达门禁，主要短板是 required/optional 技能类型、职责切分、职责-技能关系图谱。

正式展示时建议这样表述：

```text
我们已经建立了可复现的合成基准集和自动化评测框架。匹配算法在结构化输入隔离测试中通过门禁；真实 API 的 JD 解析轨道已跑通并暴露了能力图谱和必备技能抽取短板。下一步需要补齐岗位导入与 ID map，运行简历和匹配 HTTP 轨道，并对 synthetic Gold 做双人复核后再给出正式盲测成绩。
```
