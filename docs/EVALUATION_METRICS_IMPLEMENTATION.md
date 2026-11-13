# RolePulse 核心指标与评测落地规范

本文是 RolePulse 面向 XH-202621 赛题的可执行评测规范。它把“JD 解析准确率、简历提取准确率、人岗匹配准确率 ≥90%”转换为：

1. 可复核的金标准数据；
2. 固定的字段、标签和匹配规则；
3. 可自动运行的指标计算；
4. 可导出的错误案例和审计报告；
5. 可在模型、提示词或规则变化后重复运行的验收门禁。

本规范不允许使用“演示看起来不错”代替指标。所有正式指标必须在模型版本、规则版本、数据集版本和提示词版本冻结后计算。

## 1. 评测目标与验收门槛

### 1.1 竞赛核心门槛

| 指标 | 正式主指标 | 目标 | 说明 |
|---|---|---:|---|
| JD 解析 | 字段级 micro-F1 | ≥90% | 岗位名称、职责、技能、必备/加分、场景等字段 |
| 简历提取 | 技能实体 micro-F1 | ≥90% | 技能名称、别名、技能证据和项目绑定分别报告 |
| 人岗匹配 | 三分类准确率 | ≥90% | 高匹配、部分匹配、低匹配；专家金标准独立标注 |
| 单元测试 | 行覆盖率 | ≥60% | 后端、前端和评测代码合计，不能只统计测试文件 |

### 1.2 必须同时报告的辅助指标

只报告一个 90% 容易掩盖错误分布，因此每个主指标同时报告：

- macro-F1：避免大类样本数量掩盖小类失败；
- Precision、Recall、F1：区分误报和漏报；
- 95% bootstrap 置信区间；
- 按岗位、来源、年份、格式和难度分层的结果；
- 错误样例 Top 20；
- 运行版本、数据版本、随机种子和时间。

正式通过条件为：

```text
主指标达到赛题门槛
AND 没有关键安全/证据一致性阻断项
AND 盲测集指标不低于开发集指标 5 个百分点以上
AND 评测任务可从原始输入重跑并生成同样结果
```

## 2. 当前数据基线与需要补齐的内容

当前仓库中：

- `backend/data/governed_jds.json` 有 99 条治理后 JD，距离赛题“至少 100 条”还差 1 条；
- 根目录 `sample_jds.json` 只有 9 条，不能作为正式测试集；
- `backend/scripts/generate_demo_resumes.py` 可生成 30 份合成简历，但目前只有 12 份带 gold annotation；
- 后端已有大量业务测试，但前端尚未形成有效的 `.spec.ts`/`.test.ts` 单元测试集；
- 评测接口在 API 契约中已设计，但当前评测中心后端仍为占位实现。

因此建议准备：

```text
JD：120 条正式评测（其中 40 条盲测；如条件允许另留 20 条不参与调参的备用数据）
简历：30 份，全部有结构化 gold；其中至少 10 份 PDF、10 份 DOCX、5 份扫描 PDF
匹配：100 组简历-岗位对，全部有专家标签
图谱：1 个新岗位、1 个既有岗位的版本化 gold 图谱
```

正式验收不得从 `governed_jds.json` 直接抽取预测字段作为 gold，避免“用系统答案评系统答案”。Gold 必须由人工从原始 JD/简历独立标注。

## 3. 数据集目录与版本

建议新增以下目录：

```text
backend/evaluation/
├── __init__.py
├── schemas.py
├── dataset.py
├── normalize.py
├── metrics.py
├── runner.py
├── report.py
└── cli.py

backend/tests/fixtures/evaluation/
├── jd_gold_120.jsonl
├── jd_cases.csv
├── resume_gold_30.jsonl
├── matching_gold_100.jsonl
├── graph_gold_emerging_agent.json
├── graph_gold_java_ai_v1_v2.json
└── annotation_guideline.md
```

每次评测建立一个不可变数据集版本，例如：

```json
{
  "dataset_id": "xh202621-v1",
  "created_at": "2026-08-21T12:00:00+08:00",
  "jd_count": 120,
  "resume_count": 30,
  "matching_pair_count": 100,
  "gold_schema_version": "1.0",
  "sha256": "由脚本对所有输入文件排序后计算"
}
```

数据划分：

| 子集 | 建议数量 | 用途 |
|---|---:|---|
| dev | 60 条 JD、12 份简历、30 组匹配 | 调规则、调提示词、选择阈值 |
| validation | 20 条 JD、6 份简历、30 组匹配 | 版本冻结前检查 |
| blind test | 40 条 JD、12 份简历、40 组匹配 | 最终验收，不用于调参 |

上表的 60+20+40=120 条 JD 均属于正式评测集；备用数据不计入任何指标，只有在正式集损坏或需要新增独立复核时启用。

同一企业、同一原始模板、同一岗位跨平台转载的记录必须放在同一个 split，防止数据泄漏。

## 4. Gold 标注原则

### 4.1 标注人员与一致性

每条数据由两名标注员独立标注，分歧由第三名仲裁员处理。保存：

- annotator_id；
- 标注时间；
- gold_revision；
- 分歧字段；
- 仲裁理由；
- 原文定位（页码、段落、字符区间或行号）。

类别型字段要求 Cohen's kappa ≥0.80；实体边界型字段要求 span-F1 ≥0.90。低于门槛时先修订标注指南，再重新标注，不能直接把低一致性数据用于验收。

### 4.2 统一文本规范化

Gold 和预测结果必须分别经过同一个 `normalize.py`，但不得把预测结果写回 gold。规范化包括：

- Unicode NFKC；
- 全角/半角统一；
- 大小写统一；
- 中文标点、连续空格和换行归一；
- 技能别名映射，例如 `Type script` → `TypeScript`、`ClaudeCode` → `Claude Code`；
- 公司后缀规范化；
- 日期统一为 ISO-8601；
- 仅用于匹配的停用词移除，原文仍完整保存。

## 5. JD 解析指标

### 5.1 JD Gold 字段

每条 JD 至少标注：

```json
{
  "jd_id": "jd_0001",
  "source": {"name": "企业官网", "domain": "example.com"},
  "title": "智能体全栈工程师（上海）",
  "published_at": "2026-04-08",
  "gold": {
    "normalized_title": "智能体全栈工程师",
    "responsibilities": [
      {"id": "resp_001", "text": "构建基于大模型的智能体应用"}
    ],
    "skills": [
      {"name": "Python", "type": "required", "level": "intermediate"},
      {"name": "统计学", "type": "bonus", "level": "basic"}
    ],
    "scenarios": ["企业级 AI 应用", "智能体工程化"],
    "education": "本科及以上",
    "experience_min_years": 0,
    "is_duplicate": false,
    "duplicate_cluster_id": null,
    "is_current": true
  },
  "spans": {
    "normalized_title": [{"start": 0, "end": 12}],
    "skills": [{"start": 120, "end": 126, "text": "Python"}]
  }
}
```

### 5.2 字段匹配规则

| 字段 | 匹配方式 |
|---|---|
| 岗位名称 | 规范化后 exact match；别名由岗位词典映射 |
| 日期、学历、年限 | 规范化后 exact match，允许等价数值表示 |
| 技能 | 规范化技能 ID 一对一匹配；同一技能不能重复计数 |
| 职责 | 文本相似度 ≥0.80 且关键词覆盖 ≥0.70，采用最优一对一匹配 |
| 行业场景 | 场景 ID 集合匹配 |
| 必备/加分 | 技能已匹配后比较 `type` |
| 重复簇 | `duplicate_cluster_id` exact match |

职责文本相似度建议使用 token-level F1，不直接用大模型打分。大模型可作为辅助判断，但正式指标必须使用确定性匹配。

### 5.3 字段级指标

#### 标量字段准确率

```text
Accuracy(field) = 正确样本数 / 该字段有 gold 的样本数
```

适用于岗位名称、日期、学历、最低年限和重复标记。

#### 集合字段 Precision / Recall / F1

对技能、场景等集合：

```text
TP = 预测集合 ∩ Gold 集合
FP = 预测集合 - Gold 集合
FN = Gold 集合 - 预测集合
Precision = TP / (TP + FP)
Recall = TP / (TP + FN)
F1 = 2 × Precision × Recall / (Precision + Recall)
```

零预测且 gold 为空记为 1；gold 非空而零预测记为 0；分母为 0 的样本不参与 macro 平均，但必须在报告中计数。

#### 总体 JD 主指标

```text
JD_micro_F1 = 所有 JD 的 TP 总和对应的 micro-F1
JD_macro_F1 = 每条 JD F1 的算术平均
```

赛题主指标建议采用 `JD_micro_F1`，同时要求 `JD_macro_F1 ≥ 85%`，避免只在容易 JD 上取得高分。

### 5.4 JD 解析必须分层报告

至少输出以下表格：

| 分层 | 必须报告 |
|---|---|
| 岗位类型 | Agent、Java AI、其他 AI 岗位 |
| 来源 | 企业官网、招聘平台、人工上传 |
| 文本难度 | 结构化、半结构化、纯文本、噪声文本 |
| 时间 | 2024、2025、2026 |
| 文本长度 | ≤500 字、501-1500 字、>1500 字 |
| 去重状态 | 原始、疑似重复、确定重复 |

### 5.5 JD 示例计算

某条 JD 的 gold 技能为 `{Python, RAG, Java}`，预测为 `{Python, RAG, Cursor}`：

```text
TP = 2（Python、RAG）
FP = 1（Cursor）
FN = 1（Java）
Precision = 2 / 3 = 66.7%
Recall = 2 / 3 = 66.7%
F1 = 66.7%
```

## 6. 新岗位发现指标

### 6.1 新岗位 Gold 定义

为了让“新岗位”可判定，采用以下操作定义：

一个岗位簇在评测截止日之前满足以下条件，才标记为 `emerging=true`：

1. 至少 3 家独立企业发布过该岗位或高度同义岗位；
2. 至少来自 2 个独立来源域名；
3. 在时间窗口内出现频次呈上升趋势，或职责/技能形成稳定新组合；
4. 不是简单的公司内部命名、重复模板或传统岗位改名；
5. 两名标注员和仲裁员达成一致。

这一定义是本项目的评测操作定义，不宣称岗位的全市场诞生日期。系统返回的 `first_seen_at` 仍必须标注为“本地治理数据中的首次观察日期”。

### 6.2 新岗位指标

```text
Emerging Precision = 正确发现的新岗位数 / 系统发现的新岗位数
Emerging Recall = 正确发现的新岗位数 / Gold 新岗位总数
Emerging F1 = 2 × Precision × Recall / (Precision + Recall)
```

同时报告：

- 误报率：被系统标为新岗位但 Gold 为否的比例；
- 证据覆盖率：有 ≥2 个独立来源支撑的候选岗位比例；
- 幻觉拦截率：无原文依据的候选技能被阻断的比例；
- 发现提前量：Gold 首次确认日期 - 系统首次达到候选阈值日期。

## 7. 既有岗位能力演化指标

### 7.1 版本 Gold

对“Java 开发工程师（AI方向）”建立至少两个版本：

```json
{
  "job_id": "java_ai",
  "from_version": "v1",
  "to_version": "v2",
  "gold_changes": [
    {"skill": "RAG", "change": "added"},
    {"skill": "传统单体开发", "change": "removed"},
    {"skill": "Java", "change": "modified", "from_level": 2, "to_level": 3}
  ]
}
```

变化标签：

- `added`：新版本出现，旧版本不存在；
- `removed`：旧版本出现，新版本不存在；
- `modified`：技能等级、必备/加分属性或重要性发生规定阈值以上变化；
- `unchanged`：名称和关键属性均未变化。

建议将重要性变化 `abs(new_weight - old_weight) >= 0.10` 视为 `modified`。

### 7.2 变化识别指标

将变更项作为集合计算 Precision、Recall、F1：

```text
Evolution_F1 = change-level micro-F1
```

必须分别报告：

- 新增技能 F1；
- 删除技能 F1；
- 修改技能 F1；
- 技能等级变化准确率；
- 必备/加分变化准确率；
- 变更证据覆盖率。

## 8. 图谱正确性与幻觉防控指标

### 8.1 关系正确性

对图谱中的每条关系建立事实检查：

```text
relation_correct = 关系两端节点正确
                    AND 关系类型正确
                    AND 至少一个 evidence_id 有效
```

```text
Graph_Edge_Precision = 正确关系数 / 图谱关系总数
Graph_Edge_Recall = 正确关系数 / Gold 关系总数
Graph_Edge_F1 = 二者调和平均
```

### 8.2 独立证据覆盖率

```text
Evidence_Coverage
= 有效 evidence_id 的关键结论数 / 关键结论总数
```

关键结论包括：岗位定义、职责、必备技能、岗位变化和新岗位判定。

目标建议：

```text
关键结论证据覆盖率 ≥95%
无证据关系比例 ≤5%
```

### 8.3 幻觉率与拦截率

```text
Hallucination_Rate
= 无原文证据支撑且被发布的技能或关系数
  / 发布的技能或关系总数
```

```text
Hallucination_Block_Rate
= 被规则或人工审核拦截的无证据候选数
  / 无证据候选总数
```

目标建议：幻觉率 ≤5%，幻觉拦截率 ≥95%。

## 9. 简历提取指标

### 9.1 简历 Gold 字段

每份简历标注：

- `basic_info`：姓名、目标岗位；
- `education`：学校、学历、专业、时间；
- `experience`：公司、岗位、时间；
- `projects`：项目名称、时间、描述；
- `skills`：标准技能 ID、别名、熟练度；
- `evidence_items`：技能对应的原文、页码/行号、项目 ID；
- `industries`：行业标签。

示例：

```json
{
  "resume_id": "resume_001",
  "file_format": "pdf",
  "gold": {
    "skills": [
      {"skill_id": "skill_python", "name": "Python", "level": "advanced"}
    ],
    "projects": [
      {"id": "project_001", "name": "企业知识库问答系统"}
    ],
    "evidence_items": [
      {
        "skill_id": "skill_python",
        "project_id": "project_001",
        "text": "负责使用 Python 构建检索服务并完成上线",
        "source_location": {"page": 1, "line": 12}
      }
    ]
  }
}
```

### 9.2 技能实体指标

技能先映射到 canonical skill ID，再计算：

```text
Resume_Skill_P = TP / (TP + FP)
Resume_Skill_R = TP / (TP + FN)
Resume_Skill_F1 = 2 × P × R / (P + R)
```

正式主指标为所有简历合并计算的 `micro-F1`。

### 9.3 项目绑定与证据定位

技能名称提对但没有绑定正确项目，不能算完整正确。分别报告：

```text
Project_Link_Accuracy
= 正确绑定项目的技能证据数 / 有项目证据的技能证据总数
```

```text
Evidence_Localization_Accuracy
= 能定位到正确页码/行号/原文区间的证据数
  / Gold 证据总数
```

### 9.4 熟练度指标

熟练度分为 `basic/intermediate/advanced/expert`。允许相邻等级误差，但必须分别报告：

- exact accuracy；
- adjacent-tolerant accuracy；
- macro-F1。

赛题主指标不应只用宽松等级计算，exact accuracy 仍需保留。

## 10. 人岗匹配指标

### 10.1 专家 Gold 标注

每组“简历-岗位”由两名专家依据固定评分表独立标注：

| 标签 | 规则 |
|---|---|
| high | 必备技能覆盖充分，无关键硬门槛缺失，证据可信 |
| medium | 大部分必备技能具备，但存在可补齐的关键缺口 |
| low | 至少一个关键硬门槛缺失，或核心技能证据不足 |

专家不能看到系统输出。若两名专家不一致，由第三人仲裁，并记录理由。

### 10.2 三分类准确率

```text
Match_Accuracy
= 系统标签与专家 Gold 完全一致的样本数 / 匹配样本总数
```

同时报告混淆矩阵、macro-F1、每一类 Precision 和 Recall。

### 10.3 当前分数与标签映射

当前匹配服务产生 0-100 分，并区分 `matched/partial/missing/insufficient_evidence`。正式评测使用开发集确定阈值，冻结后应用到盲测集：

```text
high   = score >= T_high 且 hard_gate_passed=true
medium = T_low <= score < T_high，或存在可补齐缺口
low    = score < T_low，或 hard_gate_passed=false
```

`T_high`、`T_low` 不能根据盲测集调节。报告中必须写明阈值版本。

### 10.4 缺口识别

对每条岗位要求比较 Gold 缺口和系统缺口：

```text
Gap_P = 正确识别缺口数 / 系统识别缺口数
Gap_R = 正确识别缺口数 / Gold 缺口数
Gap_F1 = 2 × Gap_P × Gap_R / (Gap_P + Gap_R)
```

必须单独报告硬性技能漏检率：

```text
Hard_Gate_Miss_Rate
= 未识别的硬性缺口数 / Gold 硬性缺口总数
```

目标建议：硬性缺口漏检率 ≤5%。

### 10.5 排序指标

对每个候选岗位列表报告：

- `Hit@1`、`Hit@3`、`Hit@5`；
- `NDCG@5`；
- Kendall's tau 或 Spearman 相关系数；
- 专家 Top-5 与系统 Top-5 的重合率。

推荐学习技能使用 `Recall@5`：专家认为应优先补齐的技能是否出现在系统前 5 项。

## 11. 置信度校准指标

系统中的 confidence 不能只用于展示，必须检查是否可信。

### 11.1 Brier Score

对二分类事实（如技能是否满足）：

```text
Brier = 1/N × Σ(predicted_probability - gold_label)^2
```

越低越好。

### 11.2 ECE

将置信度分为 10 个区间：

```text
ECE = Σ(|B_i| / N) × |accuracy(B_i) - confidence(B_i)|
```

建议目标：`ECE ≤ 0.10`。如果达不到，界面必须显示“需要人工复核”，不能把置信度展示成确定结论。

## 12. 评测运行架构

### 12.1 推荐代码接口

```python
def run_evaluation(
    dataset_id: str,
    split: str,
    model_version: str,
    prompt_version: str,
    rule_version: str,
    seed: int = 42,
) -> EvaluationReport:
    """从不可变 gold 数据集运行一次完整评测。"""
```

`EvaluationReport` 至少包含：

```python
{
    "evaluation_id": "eval_20260821_001",
    "dataset_id": "xh202621-v1",
    "split": "blind_test",
    "versions": {
        "model": "spark-x2",
        "prompt": "jd-extract-v3",
        "rule": "evidence-gate-1.0"
    },
    "metrics": {},
    "stratified_metrics": {},
    "errors": [],
    "status": "passed"
}
```

### 12.2 CLI

建议提供以下命令：

```bash
cd backend
python -m app.evaluation.cli validate-dataset --dataset xh202621-v1
python -m app.evaluation.cli run --dataset xh202621-v1 --split dev
python -m app.evaluation.cli run --dataset xh202621-v1 --split blind_test --frozen
python -m app.evaluation.cli report --evaluation-id eval_20260821_001 --format html
python -m app.evaluation.cli errors --evaluation-id eval_20260821_001 --limit 50
```

`--frozen` 模式下禁止写入阈值、词典、提示词或 gold 文件；任何写入都使任务失败。

### 12.3 评测 API

实现 API 契约中已经规划的接口：

```http
POST /api/v1/evaluations
GET  /api/v1/evaluations
GET  /api/v1/evaluations/{evaluationId}
GET  /api/v1/evaluations/{evaluationId}/metrics
GET  /api/v1/evaluations/{evaluationId}/errors
POST /api/v1/evaluations/{evaluationId}/export
```

任务状态沿用项目的 `created → running → succeeded/failed`，结果必须包含 `request_id`、`task_id`、输入数据哈希和版本信息。

## 13. 错误案例格式

每个错误案例都必须能回到原文：

```json
{
  "case_id": "JD-0042-SKILL-03",
  "task": "jd_skill_extraction",
  "sample_id": "jd_0042",
  "field": "skills",
  "gold": "RAG",
  "prediction": "RAG 2.0",
  "error_type": "over_extraction",
  "source_location": {"line": 18},
  "source_excerpt": "熟悉 RAG 检索增强生成",
  "severity": "high",
  "suggested_action": "补充技能别名边界规则",
  "model_version": "spark-x2",
  "rule_version": "jd-normalize-v2"
}
```

错误类型至少包括：

- `missed_entity`：漏抽；
- `over_extraction`：过抽；
- `wrong_normalization`：标准化错误；
- `wrong_category`：必备/加分分类错误；
- `wrong_evidence`：证据绑定错误；
- `hallucinated_relation`：无证据关系；
- `wrong_match_label`：匹配分类错误；
- `hard_gate_missed`：硬性缺口漏检；
- `stale_data_error`：时效性判断错误；
- `duplicate_error`：重复治理错误。

## 14. 评测报告结构

最终 HTML/PDF 报告建议包含：

1. 执行摘要：通过/未通过、三项主指标、覆盖率；
2. 数据集说明：数量、来源、split、哈希；
3. 版本信息：模型、提示词、规则、代码提交号；
4. JD 解析指标；
5. 新岗位发现指标；
6. 既有岗位演化指标；
7. 图谱正确性与幻觉指标；
8. 简历提取指标；
9. 人岗匹配和排序指标；
10. 分层指标；
11. 置信区间和置信度校准；
12. 错误案例 Top 20；
13. 与上一版本对比；
14. 单元测试覆盖率和失败测试；
15. 结论、风险和下一步。

建议将报告摘要固化为：

```text
JD 解析 micro-F1：92.4%（95% CI 90.8%-93.8%）
简历技能 micro-F1：91.2%（95% CI 88.9%-93.1%）
人岗匹配准确率：90.0%（95% CI 84.6%-94.0%）
关键结论证据覆盖率：97.1%
图谱无证据关系比例：1.8%
单元测试行覆盖率：68.4%
最终结论：通过
```

示例数字仅用于报告格式，不能当作真实成绩。

## 15. 测试用例清单

### 15.1 JD 用例

`jd_cases.csv` 至少包含 `JD-001` 至 `JD-120`，每行一条真实输入与期望结果：

| 字段 | 含义 |
|---|---|
| case_id | 例如 JD-001 |
| jd_id | 对应 gold JD |
| scenario | normal/duplicate/noisy/stale/emerging |
| input_file | 原始 JD 文件 |
| expected_title | Gold 标准岗位名 |
| expected_skill_ids | Gold 技能集合 |
| expected_required_ids | Gold 必备技能集合 |
| expected_bonus_ids | Gold 加分技能集合 |
| expected_duplicate_cluster | Gold 重复簇 |
| acceptance | 本用例通过条件 |

必须包含以下边界样本：

- 中文、英文和中英混写技能；
- `Type script`、`ClaudeCode` 等别名；
- 相同 JD 不同企业名称；
- 相同企业不同岗位；
- 过期 JD；
- 缺失发布日期；
- 未来发布日期；
- 复制粘贴模板；
- 只有职责没有技能；
- 只有技能列表没有完整职责；
- 大模型生成但原文不存在的技能。

### 15.2 简历用例

至少包含：

- `RES-001` 至 `RES-030`；
- PDF、DOCX、扫描 PDF；
- 技能出现在项目、工作经历、技能列表和证书中的不同位置；
- 同一技能多个别名；
- 只提到技能但没有项目证据；
- 项目名称与技能错位；
- 页眉页脚和表格干扰；
- 时间倒序或缺失；
- 中英文简历混排。

### 15.3 匹配用例

至少包含：

- `MATCH-001` 至 `MATCH-100`；
- 高匹配、部分匹配、低匹配各占一定比例；
- 缺失硬性技能；
- 技能等级不足；
- 证据不足但名称命中；
- 可迁移技能；
- 行业经验不匹配；
- 简历技能过期；
- 完全无相关技能。

## 16. 自动化验收门禁

CI 或提交前执行：

```bash
cd backend
python -m app.evaluation.cli validate-dataset --dataset xh202621-v1
python -m app.evaluation.cli run --dataset xh202621-v1 --split dev
python -m app.evaluation.cli run --dataset xh202621-v1 --split blind_test --frozen
python -m pytest tests -q --cov=app --cov-report=term-missing

cd ../frontend
pnpm lint
pnpm typecheck
pnpm test:unit -- --coverage
pnpm build
```

CI 失败条件：

```text
JD_micro_F1 < 0.90
OR Resume_Skill_micro_F1 < 0.90
OR Match_Accuracy < 0.90
OR Hard_Gate_Miss_Rate > 0.05
OR Evidence_Coverage < 0.95
OR Hallucination_Rate > 0.05
OR Coverage < 0.60
OR 任一高严重度安全/越权测试失败
```

## 17. 推荐实施顺序

### 第 1 步：数据和标注

1. 从治理数据中整理 120 条 JD；
2. 补齐至少 100 条人工 gold；
3. 完成 30 份简历 gold；
4. 完成 100 组匹配专家标注；
5. 锁定标注指南和技能词典版本。

### 第 2 步：离线评测脚本

1. 先实现 `normalize.py`；
2. 再实现集合、实体和版本变化指标；
3. 再实现分层统计和 bootstrap 置信区间；
4. 最后实现 HTML/JSON 报告。

### 第 3 步：接入真实系统

1. 从现有 JD 治理服务读取预测结果；
2. 从简历解析服务读取 profile payload；
3. 从匹配服务读取 `score`、`dimensions`、`assessments`；
4. 对图谱 JSON 执行关系和 evidence 校验；
5. 保存 task_id、request_id、版本和输入哈希。

### 第 4 步：冻结和盲测

1. 在 dev 集调整规则和阈值；
2. 在 validation 集确认没有明显退化；
3. 冻结代码、模型、提示词、词典和阈值；
4. 执行 blind test；
5. 导出不可修改的最终报告和错误案例。

## 18. 答辩时怎么解释指标

建议直接使用下面的表达：

> 我们没有把“准确率”定义为人工挑选几个成功案例，而是建立了 120 条 JD、30 份简历和 100 组人岗匹配的独立金标准。JD 和简历采用实体级 Precision、Recall、F1，人岗匹配采用专家盲标三分类准确率，并按岗位类型、数据来源、文本难度和文件格式分层报告。每条图谱关系必须绑定可回溯证据，同时报告证据覆盖率和幻觉率。所有指标都记录数据集哈希、模型版本、提示词版本和规则版本，可以一键重跑。

最终要交付的不是一张指标截图，而是：

```text
原始输入
→ Gold 标注
→ 系统预测
→ 自动计算
→ 错误案例
→ 版本对比
→ 验收结论
```
