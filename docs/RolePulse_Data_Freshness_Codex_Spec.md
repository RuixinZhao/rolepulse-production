# RolePulse 数据时效性处理（4.1.4）Codex 实施规格书

> **用途**  
> 本文档用于指导 Codex 在现有 RolePulse / JobGraph-KG 项目中实现或完善 **4.1.4 数据时效性处理**。
>
> 本模块采用：
>
> **基于数据来源类型与发布时间的分段式时效权重机制。**
>
> 目标：
>
> - 发布时间越近，权重越高；
> - 过期 JD 自动降权，但不删除；
> - 技术 Evidence 使用更长有效周期；
> - 国家职业标准/项目规范主要按版本有效状态判断；
> - 支持最近 30 天、90 天、半年、一年、自定义时间窗口；
> - 历史数据保留，用于岗位演化和历史分析。
>
> 本模块必须保持简单、确定性、可解释、可测试，不引入复杂时间序列模型。

---

# 0. 最高优先级边界

## 0.1 只允许修改

```text
数据时效性计算
freshness_weight
freshness_status
reference_time
时间窗口
时效性配置
时效结果持久化
治理主流程中的最小接入
时效性测试
```

## 0.2 严禁修改

```text
数据抓取
JD / InfoQ / GitHub / StackOverflow 采集
爬虫
数据清洗主规则
JD 重复检测算法
DuplicateScore
SimHash
MinHash
CROSS_SOURCE_REPOST
CONTENT_REUSE
Cluster
Source Independence
岗位解析
技能抽取
职责抽取
新岗位发现算法
Emerging Role Index
岗位演化算法
技能权重业务公式
图谱构建
Knowledge Graph Schema
RAG
简历
匹配
学习路径
前端
```

如果其它模块没有本模块需要的字段：

> 本模块只能做只读适配或使用 fallback，严禁借机修改其它业务算法。

---

# 1. 模块位置

必须位于：

```text
数据清洗
   ↓
重复 / 转载 / 来源独立性治理
   ↓
数据时效性处理
   ↓
持久化 / 下游分析
```

原因：

```text
同一 JD 多平台转载
```

必须先被识别成一个 duplicate / independence cluster，再计算时效贡献，避免重复证据被近期权重再次放大。

---

# 2. 模块职责

只负责 7 件事：

```text
1. 确定 reference_time
2. 计算 age_days
3. 识别 source_category
4. 计算 freshness_weight
5. 生成 freshness_status
6. 判断所属时间窗口
7. 输出/保存时效结果
```

不负责：

```text
趋势判断
技能上涨/下降
岗位是否新兴
岗位演化版本生成
图谱更新
```

---

# 3. 推荐代码结构

如果当前已有：

```text
backend/app/services/data_governance/
```

推荐新增：

```text
backend/app/services/data_governance/freshness/
│
├── __init__.py
├── config.py
├── models.py
├── source_classifier.py
├── time_resolver.py
├── calculator.py
└── service.py
```

若仓库已有 freshness / timeliness / temporal 模块，则优先扩展已有模块。

---

# 4. 核心输出模型

```python
class FreshnessResult:
    reference_time: datetime | None
    reference_time_source: str
    age_days: int | None

    source_category: str

    freshness_weight: float
    freshness_status: str

    matched_windows: list[str]

    rule_version: str
    warnings: list[str]
```

---

# 5. reference_time 规则

时间字段优先级：

```text
published_at
>
observed_at
>
collected_at
>
created_at
```

即：

```python
reference_time = (
    published_at
    or observed_at
    or collected_at
    or created_at
)
```

同时保存：

```text
reference_time_source
```

可能值：

```text
published_at
observed_at
collected_at
created_at
missing
```

---

# 6. 时间字段含义

## published_at

原始来源发布时间。

优先使用。

## observed_at

系统首次观测时间。

发布时间缺失时使用。

## collected_at

数据采集时间。

## created_at

数据库记录创建时间。

仅作最后 fallback。

---

# 7. 时间全部缺失

禁止：

```text
把当前时间当发布时间
```

默认：

```text
reference_time = null
age_days = null
freshness_weight = 0.50
freshness_status = unknown
warnings = ["missing_reference_time"]
```

`0.50` 必须配置化。

---

# 8. analysis_time

Calculator 必须允许显式注入：

```python
analysis_time
```

禁止核心逻辑全部直接调用：

```python
datetime.now()
```

原因：

```text
测试可重复
历史回测可重复
同一批数据统一时间基准
```

---

# 9. age_days

```text
age_days =
analysis_time - reference_time
```

按天计算。

例如：

```text
analysis_time = 2026-08-11
reference_time = 2026-07-01

age_days = 41
```

---

# 10. 未来时间异常

配置：

```text
future_tolerance_days = 1
```

如果：

```text
age_days = -1
```

当作时钟偏差：

```text
age_days = 0
```

如果：

```text
age_days < -1
```

则：

```text
freshness_weight = 0.0
freshness_status = invalid_time
warnings += ["reference_time_in_future"]
```

不得修改原始时间字段。

---

# 11. 数据来源分类

第一版只分三类：

```text
jd
technical_evidence
standard_policy
```

---

# 12. JD

包括：

```text
招聘平台 JD
企业官网招聘
企业上传 JD
其它招聘需求
```

特点：

```text
时效敏感
更新快
```

---

# 13. Technical Evidence

包括：

```text
InfoQ
StackOverflow
GitHub
技术文章
技术博客
行业技术报告
其它技术生态 Evidence
```

特点：

```text
有效周期比 JD 长
```

---

# 14. Standard / Policy

包括：

```text
国家职业分类
国家职业标准
职业技能标准
项目内部正式 Schema
正式业务规则
```

特点：

```text
主要看版本/有效状态
而不是简单看发布时间
```

---

# 15. 来源分类实现

定义：

```python
class FreshnessSourceClassifier:
    def classify(self, record) -> str:
        ...
```

优先读取已有：

```text
source_type
document_type
knowledge_type
```

例如：

```text
source_type = jd
→ jd
```

平台 fallback：

```text
github
stackoverflow
infoq
→ technical_evidence
```

无法识别时：

```text
source_category = technical_evidence
warnings += ["source_category_inferred"]
```

该默认策略配置化。

---

# 16. JD 时效权重

第一版使用分段规则：

| age_days | freshness_weight | freshness_status |
|---|---:|---|
| 0~30 | 1.00 | `fresh` |
| 31~90 | 0.85 | `fresh` |
| 91~180 | 0.65 | `aging` |
| 181~365 | 0.40 | `stale` |
| >365 | 0.15 | `expired` |

伪代码：

```python
def jd_freshness(age_days):
    if age_days <= 30:
        return 1.00, "fresh"
    if age_days <= 90:
        return 0.85, "fresh"
    if age_days <= 180:
        return 0.65, "aging"
    if age_days <= 365:
        return 0.40, "stale"
    return 0.15, "expired"
```

---

# 17. 过期 JD 不删除

必须保持：

```text
expired
≠
delete
```

过期 JD：

```text
当前市场分析中低权重
历史演化中仍可使用
```

禁止：

```text
DELETE old JD
覆盖旧记录
```

---

# 18. Technical Evidence 时效权重

推荐：

| age_days | freshness_weight | freshness_status |
|---|---:|---|
| 0~90 | 1.00 | `fresh` |
| 91~180 | 0.85 | `fresh` |
| 181~365 | 0.65 | `aging` |
| 366~730 | 0.40 | `stale` |
| >730 | 0.20 | `expired` |

伪代码：

```python
def technical_evidence_freshness(age_days):
    if age_days <= 90:
        return 1.00, "fresh"
    if age_days <= 180:
        return 0.85, "fresh"
    if age_days <= 365:
        return 0.65, "aging"
    if age_days <= 730:
        return 0.40, "stale"
    return 0.20, "expired"
```

---

# 19. Standard / Policy 不用普通时间衰减

优先判断：

```text
document_status
effective_from
effective_to
version
```

推荐状态：

| 状态 | weight | freshness_status |
|---|---:|---|
| active / effective | 1.00 | `active` |
| superseded | 0.30 | `superseded` |
| abolished / inactive | 0.10 | `inactive` |
| draft | 0.30 | `draft` |
| unknown | 0.50 | `unknown` |

---

# 20. effective_from / effective_to

如果有：

```text
effective_from
effective_to
```

优先：

```text
analysis_time < effective_from
→ future_effective

effective_from <= analysis_time < effective_to
→ active

analysis_time >= effective_to
→ superseded / inactive
```

如果：

```text
effective_to = null
```

表示当前没有已知截止时间。

---

# 21. active 标准不按年龄大幅降权

例如：

```text
2022 年发布
2026 年仍有效
```

结果：

```text
freshness_weight = 1.0
freshness_status = active
```

不能因为发布时间旧就变成：

```text
0.15
```

---

# 22. 所有阈值集中配置

建议：

```python
class FreshnessConfig:
    rule_version = "freshness_v1"

    jd_buckets = [
        (30, 1.00, "fresh"),
        (90, 0.85, "fresh"),
        (180, 0.65, "aging"),
        (365, 0.40, "stale"),
        (None, 0.15, "expired"),
    ]

    technical_evidence_buckets = [
        (90, 1.00, "fresh"),
        (180, 0.85, "fresh"),
        (365, 0.65, "aging"),
        (730, 0.40, "stale"),
        (None, 0.20, "expired"),
    ]

    unknown_time_weight = 0.50
    future_tolerance_days = 1
```

禁止 magic number 散落。

---

# 23. freshness_status

允许：

```text
fresh
aging
stale
expired

active
superseded
inactive
draft

unknown
invalid_time
future_effective
```

---

# 24. 时间窗口

必须支持：

```text
30d
90d
180d
365d
custom
```

例如：

```text
age_days = 20
```

属于：

```text
30d
90d
180d
365d
```

例如：

```text
age_days = 100
```

属于：

```text
180d
365d
```

---

# 25. 时间窗口纯函数

```python
def matched_windows(age_days):
    windows = []

    if age_days <= 30:
        windows.append("30d")
    if age_days <= 90:
        windows.append("90d")
    if age_days <= 180:
        windows.append("180d")
    if age_days <= 365:
        windows.append("365d")

    return windows
```

自定义：

```python
def in_custom_range(
    reference_time,
    start_time,
    end_time,
):
    return start_time <= reference_time < end_time
```

---

# 26. 时间窗口建议不持久化

不推荐把：

```text
is_30d
is_90d
is_180d
is_365d
```

长期写进数据库。

因为每天都会变化。

查询时动态计算即可。

---

# 27. age_days 建议动态计算

`age_days` 本身也会随时间变化。

最重要的事实字段是：

```text
reference_time
```

建议持久化：

```text
reference_time
reference_time_source
source_category
freshness_weight
freshness_status
freshness_calculated_at
freshness_rule_version
```

其中：

```text
freshness_weight
freshness_status
```

属于缓存结果。

---

# 28. 定期刷新

不需要实时任务。

推荐：

```text
每天一次
```

或者：

```text
趋势/演化分析任务开始前刷新
```

禁止为此引入分钟级任务。

---

# 29. 持久化原则

Codex 必须先检查现有治理结果表。

优先级：

```text
已有 governance metadata
>
已有可扩展治理结果结构
>
新增 freshness 专用表
>
修改业务主表
```

最后一项应尽量避免。

---

# 30. 如果现有治理 metadata 可用

建议保存：

```json
{
  "freshness": {
    "reference_time": "2026-07-01T00:00:00Z",
    "reference_time_source": "published_at",
    "source_category": "jd",
    "weight": 0.85,
    "status": "fresh",
    "calculated_at": "2026-08-11T00:00:00Z",
    "rule_version": "freshness_v1"
  }
}
```

---

# 31. 如果不适合修改现有表

允许新增：

```text
data_freshness_result
```

示例：

```text
record_id
record_type

reference_time
reference_time_source
source_category

freshness_weight
freshness_status

freshness_calculated_at
freshness_rule_version
```

禁止：

```text
复制整条 JD / Evidence
```

---

# 32. 不能修改最终 Knowledge Graph Schema

以下都是内部治理字段：

```text
freshness_weight
freshness_status
age_days
reference_time_source
```

不得直接增加到最终图谱 Schema。

---

# 33. 主流程接入

推荐：

```python
cleaned = cleaning_service.process(record)

duplicate_result = duplicate_service.process(cleaned)

if duplicate_result.should_discard:
    return duplicate_result

freshness_result = freshness_service.process(
    duplicate_result.primary_or_current_record,
    analysis_time=analysis_time,
)

save_freshness(
    duplicate_result.record_id,
    freshness_result,
)
```

---

# 34. 不得改 DuplicateDetector

时效模块只读取：

```text
cleaning_status
primary flag
duplicate cluster
```

禁止：

```text
重新计算 DuplicateScore
重新判 CROSS_SOURCE_REPOST
重新选 primary
修改 cluster
```

---

# 35. Primary / Secondary 处理

对于：

```text
EXACT_DUPLICATE
CROSS_SOURCE_REPOST
```

如果现有业务只让 primary 参与统计：

```text
primary
→ freshness 参与下游

secondary
→ 保留审计信息
→ 不作为独立市场需求计数
```

freshness 模块本身不负责改 duplicate 状态。

---

# 36. freshness_weight 下游怎么用

本模块只提供：

```text
freshness_weight
```

下游可使用：

```text
Weighted Count =
Σ freshness_weight
```

例如：

```text
JD A = 1.00
JD B = 0.65
JD C = 0.15

weighted_count = 1.80
```

---

# 37. 不得修改下游业务公式

即使岗位演化服务未来使用：

```text
最近时间权重
```

本模块也只能提供：

```text
freshness_weight
```

禁止直接修改：

```text
skill_weight
Emerging Role Index
growth_rate
岗位阶段
```

---

# 38. freshness 不等于 confidence

必须严格区分：

```text
freshness_weight
≠
confidence
```

例：

```text
昨天的普通博客
```

时间很新：

```text
freshness 高
```

但来源未必可信：

```text
confidence / trust 不一定高
```

---

# 39. freshness 不等于 trend

```text
证据很新
```

不等于：

```text
趋势正在上涨
```

趋势必须由下游比较：

```text
30d
90d
180d
365d
```

数据分布后判断。

---

# 40. 历史回测

Calculator 必须支持：

```text
analysis_time
```

例如同一条 2024 JD：

在：

```text
analysis_time = 2024-12-01
```

可能：

```text
weight = 1.0
```

在：

```text
analysis_time = 2026-08-11
```

可能：

```text
weight = 0.15
```

说明：

```text
freshness 是相对分析时间的派生属性
```

---

# 41. Rule Version

每次结果保存：

```text
freshness_rule_version = freshness_v1
```

未来如果阈值调整：

```text
freshness_v2
```

允许重新计算。

---

# 42. Batch / Incremental / Global

## Batch

一批数据：

```text
统一 analysis_time
```

计算。

## Incremental

新数据：

```text
duplicate governance
↓
freshness
↓
save
```

## Global Refresh

每天或分析前：

```text
批量重新计算 freshness
```

禁止重新：

```text
抓取
清洗
去重
```

---

# 43. 不引入复杂模型

本模块禁止新增：

```text
LSTM
Transformer
ARIMA
Prophet
Survival Analysis
Neural Decay
复杂学习型时间模型
```

第一版不使用：

```text
exp(-λt)
```

因为当前需求更适合：

```text
30 / 90 / 180 / 365
```

分段规则。

---

# 44. 核心伪代码

```python
def process_freshness(
    record,
    analysis_time,
    config,
):

    source_category = source_classifier.classify(record)

    time_info = time_resolver.resolve(record)

    if time_info.reference_time is None:
        return FreshnessResult(
            reference_time=None,
            reference_time_source="missing",
            age_days=None,
            source_category=source_category,
            freshness_weight=config.unknown_time_weight,
            freshness_status="unknown",
            matched_windows=[],
            rule_version=config.rule_version,
            warnings=time_info.warnings,
        )

    age_days = (
        analysis_time.date()
        - time_info.reference_time.date()
    ).days

    if age_days < -config.future_tolerance_days:
        return FreshnessResult(
            reference_time=time_info.reference_time,
            reference_time_source=time_info.source,
            age_days=age_days,
            source_category=source_category,
            freshness_weight=0.0,
            freshness_status="invalid_time",
            matched_windows=[],
            rule_version=config.rule_version,
            warnings=time_info.warnings + [
                "reference_time_in_future"
            ],
        )

    age_days = max(age_days, 0)

    if source_category == "jd":
        weight, status = calculate_from_buckets(
            age_days,
            config.jd_buckets,
        )

    elif source_category == "technical_evidence":
        weight, status = calculate_from_buckets(
            age_days,
            config.technical_evidence_buckets,
        )

    elif source_category == "standard_policy":
        weight, status = calculate_standard_policy(
            record,
            analysis_time,
            config,
        )

    else:
        weight = config.unknown_time_weight
        status = "unknown"

    return FreshnessResult(
        reference_time=time_info.reference_time,
        reference_time_source=time_info.source,
        age_days=age_days,
        source_category=source_category,
        freshness_weight=weight,
        freshness_status=status,
        matched_windows=matched_windows(age_days),
        rule_version=config.rule_version,
        warnings=time_info.warnings,
    )
```

---

# 45. 测试要求

## JD

| age_days | weight | status |
|---:|---:|---|
| 10 | 1.00 | fresh |
| 60 | 0.85 | fresh |
| 150 | 0.65 | aging |
| 250 | 0.40 | stale |
| 500 | 0.15 | expired |

---

## Technical Evidence

| age_days | weight | status |
|---:|---:|---|
| 60 | 1.00 | fresh |
| 150 | 0.85 | fresh |
| 300 | 0.65 | aging |
| 500 | 0.40 | stale |
| 900 | 0.20 | expired |

---

## Standard / Policy

### active old standard

```text
published_at = 2022
analysis_time = 2026
status = active

=> 1.0 / active
```

### superseded

```text
=> 0.30 / superseded
```

### draft

```text
=> 0.30 / draft
```

---

# 46. Fallback 测试

### published_at 缺失

```text
observed_at 存在
```

预期：

```text
reference_time_source = observed_at
```

### published_at 非法

```text
observed_at 合法
```

预期：

```text
fallback observed_at
warning = invalid_published_at
```

### 所有时间缺失

预期：

```text
status = unknown
weight = configured unknown weight
```

---

# 47. 未来时间测试

### +1 day

允许：

```text
age_days = 0
```

### +30 days

预期：

```text
status = invalid_time
weight = 0
```

---

# 48. 时间窗口测试

### age = 20

```text
30d = true
90d = true
180d = true
365d = true
```

### age = 100

```text
30d = false
90d = false
180d = true
365d = true
```

---

# 49. 历史保留测试

```text
JD age = 1000
```

预期：

```text
expired
```

但：

```text
record 不被删除
```

---

# 50. Duplicate 边界测试

输入：

```text
JD1 primary
JD2 CROSS_SOURCE_REPOST secondary
```

时效模块：

```text
不得修改 duplicate relation
不得重选 primary
不得修改 cluster
```

---

# 51. Git Diff 审计

Codex 完成后必须检查：

```bash
git diff --stat
git diff
```

确认没有修改：

```text
crawler
duplicate detection algorithm
knowledge graph
role evolution
emerging role
RAG
frontend
resume
matching
```

若出现：

```text
回滚无关改动
```

---

# 52. 推荐最终输出

```json
{
  "record_id": "jd_001",

  "source_category": "jd",

  "reference_time": "2026-07-01T00:00:00Z",
  "reference_time_source": "published_at",

  "age_days": 41,

  "freshness_weight": 0.85,
  "freshness_status": "fresh",

  "matched_windows": [
    "90d",
    "180d",
    "365d"
  ],

  "freshness_rule_version": "freshness_v1",

  "warnings": []
}
```

---

# 53. 入库最小字段

至少保存：

```text
record_id
reference_time
reference_time_source
source_category
freshness_weight
freshness_status
freshness_calculated_at
freshness_rule_version
```

推荐：

```text
age_days
matched_windows
```

动态计算，不长期持久化。

---

# 54. 最终验收清单

- [ ] 模块位于 Duplicate Governance 之后；
- [ ] published_at 优先；
- [ ] observed_at / collected_at / created_at fallback；
- [ ] JD 使用短周期分段衰减；
- [ ] Technical Evidence 使用较长周期；
- [ ] active Standard 不按年龄大幅降权；
- [ ] 支持 30d / 90d / 180d / 365d / custom；
- [ ] expired 不删除；
- [ ] 支持历史 analysis_time；
- [ ] 所有阈值配置化；
- [ ] freshness 与 confidence 分离；
- [ ] freshness 与 trend 分离；
- [ ] 不修改 DuplicateDetector；
- [ ] 不修改岗位演化；
- [ ] 不修改新岗位发现；
- [ ] 不修改 Knowledge Graph Schema；
- [ ] 不修改 RAG；
- [ ] 不修改采集模块；
- [ ] 全部测试通过。

---

# 55. Codex 最终交付说明

完成后必须输出：

```text
1. 修改文件列表
2. 新增文件列表
3. Freshness 模块目录
4. 时间字段 fallback 映射
5. JD 权重规则
6. Technical Evidence 权重规则
7. Standard / Policy 规则
8. 时间窗口实现
9. 时效结果持久化位置
10. 是否新增 migration
11. 测试列表
12. 原测试结果
13. git diff 范围
14. 确认没有修改 duplicate / crawler / graph / evolution / RAG
```

---

# 56. 最终架构

```text
                治理后的有效数据
                        │
                        ▼
                Resolve Reference Time
                        │
                        ▼
                   age_days
                        │
                        ▼
               Source Classification
                        │
          ┌─────────────┼─────────────┐
          ▼             ▼             ▼
         JD      Technical Evidence  Standard/Policy
          │             │             │
     短周期衰减      长周期衰减      状态/版本判断
          │             │             │
          └─────────────┼─────────────┘
                        ▼
               freshness_weight
               freshness_status
                        │
                        ▼
                 时间窗口判断
                        │
                        ▼
                   保存结果
                        │
                        ▼
           新岗位 / 演化 / 趋势等下游读取
```

本模块最终只回答：

> **“这条数据在当前分析时间下有多新，以及它在当前分析中应该贡献多大的时间权重？”**

它不负责回答：

> **“这个岗位是不是新岗位、这个技能是不是在增长、这个技能权重应该是多少？”**

后者全部由现有下游业务模块继续负责。
