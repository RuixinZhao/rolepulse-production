# 面向岗位知识图谱的 JD 与技术 Evidence 重复/转载/内容复用治理改造规格书

> **用途**：本文件用于指导 Codex 对现有 `jobgraph-kg` 项目进行代码改造。  
> **执行原则**：Codex 必须严格按本文档限定范围修改，只允许改动“数据重复检测、近重复检测、跨源转载/内容复用识别、来源独立性聚类、重复候选召回及其直接测试/数据库索引”相关代码。  
> **严禁事项**：严禁修改数据抓取、爬虫、数据接入协议、岗位知识抽取、技能抽取、图谱构建、岗位演化计算、热度计算、前端、人岗匹配、简历解析等任何与重复/转载检测无直接关系的功能。

---

# 0. Codex 强制执行规则

本节优先级最高。若后文某一实现建议与本节冲突，以本节为准。

## 0.1 允许修改的范围

Codex 只允许修改以下类型的代码：

1. 现有重复检测模块：
   - `backend/app/services/data_governance/duplicate_detection/`
   - 其中当前已知文件包括：
     - `detector.py`
     - `url_company.py`
     - `source_independence.py`
     - `incremental.py`
     - `global_governance.py`
   - 如现有目录内还有直接属于 duplicate detection 的文件，可以按本文档进行调整。

2. 数据治理主流程中**仅用于接入重复检测模块**的最小代码：
   - 仅允许增加/调整重复检测函数调用；
   - 仅允许把 PostgreSQL 候选记录查询 repository 接到已有治理主流程；
   - 不得借此修改清洗、抽取、分类、图谱构建等其他阶段行为。

3. 与重复治理直接相关的数据库代码：
   - 当前已知：
     - `backend/migrations/postgresql/004_duplicate_governance_indexes.sql`
   - 允许：
     - 补充重复检测需要的索引；
     - 新增“仅服务于 duplicate governance”的 migration；
     - 补充重复关系/重复簇内部存储所需字段或表，但必须先检查项目中是否已有可复用结构。
   - 不允许：
     - 修改岗位图谱业务表语义；
     - 修改图谱最终 Schema；
     - 修改与重复检测无关的表。

4. 与上述功能直接相关的测试：
   - unit tests；
   - repository/integration tests；
   - pipeline tests；
   - regression tests。

5. 如重复检测模块已有配置文件，可增加重复检测阈值、开关等配置。
   - 不得修改与重复检测无关的全局配置含义。

---

## 0.2 严禁修改的范围

以下模块无论实现过程中是否“看起来方便”，一律禁止修改：

- 爬虫、抓取脚本、网站 Adapter、Spider；
- InfoQ / StackOverflow / GitHub 的采集逻辑；
- JD 采集逻辑；
- 原始数据下载、解析、反爬、代理、调度；
- 岗位抽取；
- 技能抽取；
- 职责抽取；
- NLP / LLM 抽取 Prompt；
- RAG；
- 图谱构建；
- 图谱节点生成；
- 图谱边生成；
- 岗位演化算法；
- 技术热度算法；
- 新岗位发现算法；
- `KNOWLEDGE_GRAPH_SCHEMA` 的字段、枚举、层级；
- 前端接口；
- 前端页面；
- 简历解析；
- 人岗匹配；
- 学习路径；
- 用户系统；
- 与重复治理无关的 API；
- 与重复治理无关的 Docker / CI / 部署文件。

如果某个目标必须通过修改上述模块才能完成：

> **不要修改该模块。应在 duplicate detection 内通过兼容层、Adapter、内部 metadata、repository 或 wrapper 解决。**

---

## 0.3 最终输出数据契约必须保持不变

当前项目最终岗位知识图谱的输出结构必须保持与 `KNOWLEDGE_GRAPH_SCHEMA(1).md` 完全一致。

特别是 `evidences` 最终仍然只能输出：

```json
{
  "id": "ev_000001",
  "source_type": "jd | report | interview | other",
  "source_ref": "原始来源引用",
  "company": "string | null",
  "observed_at": "YYYY-MM-DD",
  "stance": "support | oppose",
  "excerpt": "不超过 200 字",
  "confidence": 0.0
}
```

Codex **禁止**为了本模块方便而给最终图谱 Evidence 增加：

```text
source_platform
source_kind
duplicate_cluster_id
independence_cluster_id
copy_score
minhash
simhash
embedding
template_signature
```

这些信息如果需要，只能：

1. 存在重复治理模块内部；
2. 存在治理专用数据库表；
3. 存在内部 metadata；
4. 存在日志/审计结果；

不得破坏最终输出协议。

对于 InfoQ、StackOverflow、GitHub 等技术类来源，若进入最终图谱 `evidences`，现有 Schema 下应继续使用：

```text
source_type = "other"
```

本文档不允许修改该枚举。

---

## 0.4 修改前必须先做 Repository Inspection

Codex 在修改任何代码前必须先检查实际仓库：

1. 确认 `duplicate_detection` 当前目录结构；
2. 阅读：
   - `detector.py`
   - `url_company.py`
   - `source_independence.py`
   - `incremental.py`
   - `global_governance.py`
3. 查找：
   - duplicate detection 的调用入口；
   - cleaning status 枚举；
   - discard reason 结构；
   - repository；
   - PostgreSQL model；
   - migration；
   - 测试；
   - options 中 `database_duplicate_candidates` 的使用位置。
4. 确认项目是否已有：
   - embedding 服务；
   - MinHash/SimHash utility；
   - URL normalizer；
   - 内容 hash utility；
   - duplicate relation table；
   - duplicate cluster table。

**禁止未经检查就重复创建已有功能。**

---

## 0.5 最小侵入原则

优先级：

```text
复用现有类/函数
    >
扩展现有 duplicate_detection 模块
    >
在 duplicate_detection 下新增子模块
    >
新增重复治理专用表
    >
修改其他模块
```

最后一项原则上禁止。

---

# 1. 改造目标

本次改造不重做整个数据治理系统，只增强“重复、近重复、转载、内容复用和独立来源识别”。

最终要解决五个问题：

1. **同一条数据是否被重复采集？**
2. **两个 JD 是否实际上是同一个招聘岗位的不同版本/不同来源？**
3. **两个不同主体的 JD 是否只是大量复用了相同正文或模板？**
4. **InfoQ / StackOverflow / GitHub 等 Evidence 是否是重复、转载、镜像、Fork 或派生来源？**
5. **看似很多条 Evidence，实际上有多少个独立来源？**

需要特别区分：

```text
重复数据
≠
近重复岗位
≠
跨平台转载
≠
模板复用
≠
内容高度复用
≠
法律意义上的“抄袭”
```

系统只能输出“内容复用/疑似转载/非独立来源”的算法线索，不应做法律意义上的抄袭结论。

---

# 2. 总体设计：双通路治理 + 共享判定核心

整体结构必须调整为：

```text
                         输入 records
                             │
              ┌──────────────┴──────────────┐
              │                             │
              ▼                             ▼
         JD Duplicate                 Evidence Duplicate
          Governance                    Governance
              │                             │
              │                             │
              ├──────────┐       ┌──────────┤
              │          │       │          │
              ▼          ▼       ▼          ▼
         身份强证据   文本指纹   来源身份   内容指纹
              │          │       │          │
              └──────────┴───┬───┴──────────┘
                             ▼
                    Shared Similarity Core
                             │
              ┌──────────────┼──────────────┐
              ▼              ▼              ▼
          Candidate      Similarity      Independence
          Retrieval        Fusion          Analysis
              │              │              │
              └──────────────┼──────────────┘
                             ▼
                     Duplicate Relations
                             │
               ┌─────────────┼─────────────┐
               ▼             ▼             ▼
            exact          near         reuse/derived
                             │
                             ▼
                 Incremental / Global Governance
```

关键原则：

- JD 与 Evidence **不走完全相同的业务规则**；
- 但共享 Hash / URL / SimHash / MinHash / token similarity / paragraph similarity / embedding 等底层能力；
- 来源独立性分析升级为共享能力；
- 不把 Evidence 治理扩展成热度计算、实体链接或图谱构建；
- 本次只产出“重复关系和独立性信息”，供后续已有业务模块使用。

---

# 3. 内部统一数据模型

Codex 应在不改变外部 Schema 的前提下，给 duplicate detection 定义统一内部模型。

如果当前项目已有 Pydantic / dataclass 类型，应扩展现有类型，不要重复创建等价模型。

建议逻辑结构：

```python
class DuplicateFeatureRecord:
    record_id: str
    entity_kind: str              # "jd" | "evidence"

    raw_text: str
    normalized_text: str
    normalized_hash: str | None
    content_hash: str | None

    source_url: str | None
    normalized_source_url: str | None
    source_domain: str | None
    source_job_key: str | None
    source_object_key: str | None

    normalized_company_name: str | None
    normalized_title: str | None
    normalized_city: str | None

    skills: list[str]
    responsibilities_text: str | None
    requirements_text: str | None

    sentence_tokens: list
    paragraph_signature: list | str | None
    template_signature: str | None

    simhash: int | str | None
    minhash_signature: object | None

    semantic_embedding: list[float] | None

    source_platform: str | None
    source_kind: str | None
    source_metadata: dict

    observed_at: datetime | None
```

注意：

- 这是**内部模型**；
- 不应强迫数据抓取模块产生这些字段；
- duplicate detection 应从现有 record 中“尽力读取”；
- 缺失字段必须允许 `None`；
- 不得因为 InfoQ / GitHub / StackOverflow 原始字段不同而修改爬虫。

---

# 4. 统一关系类型

禁止只使用一个 `similarity_score` 表达所有关系。

内部至少区分以下关系：

```text
EXACT_DUPLICATE
NEAR_DUPLICATE
CROSS_SOURCE_REPOST
CONTENT_REUSE
TEMPLATE_REUSE
DERIVED_SOURCE
INDEPENDENT
```

含义：

## 4.1 EXACT_DUPLICATE

同一条原始对象被重复采集。

例如：

- 规范化全文 hash 相同；
- URL 去追踪参数后相同；
- 同平台岗位 ID 相同；
- StackOverflow question ID 相同；
- GitHub canonical owner/repo 完全相同。

处理：

- 可以在批内或入库前阻止重复记录；
- 保留 primary record；
- 写 discard reason；
- 创建重复关系。

---

## 4.2 NEAR_DUPLICATE

内容不同，但综合判断属于同一实体/同一岗位。

例如：

- 同公司；
- 同岗位；
- 同城市；
- 发布时间接近；
- 职责/要求/技能高度相似；
- 不同平台发布。

处理：

- 不应粗暴物理删除历史；
- 应关联到同一 duplicate/canonical cluster；
- 是否保留当前 record 由现有治理策略决定；
- 不改变外部图谱 Schema。

---

## 4.3 CROSS_SOURCE_REPOST

同主体、同岗位、不同来源域名，高度相似。

它是 `NEAR_DUPLICATE` 的业务子型。

用于表达：

> 一个岗位在多个招聘平台出现，来源不是独立招聘需求。

注意：

- 不等同于“抄袭”；
- 不能增加独立岗位计数；
- 可以进入同一 independence cluster。

---

## 4.4 CONTENT_REUSE

主体不同或实体身份不同，但正文存在大段高度相似。

例如：

- 公司 A 的 JD 与公司 B 的 JD 职责 70% 相同；
- 两篇技术文章存在大段相同内容；
- 一个博客大段转载 InfoQ。

处理：

- **不得因为 CONTENT_REUSE 把记录丢弃成 duplicate**；
- 两条记录都保留；
- 创建内容复用关系；
- 降低来源独立性；
- 仅作为“转载/复用线索”。

---

## 4.5 TEMPLATE_REUSE

多个记录复用同一种通用模板。

例如：

```text
岗位职责：
1. ...
2. ...

任职要求：
1. 本科及以上学历
2. 具有良好沟通能力
```

处理：

- 只归入 template cluster；
- 不能仅凭 template signature 判定 `near_duplicate`；
- template similarity 只能作为弱证据或模板分析结果。

这是对当前实现必须修正的一点：

> 当前 `template_signature` 一致直接判 near duplicate 的逻辑，应改为模板复用关系或弱特征，不得单独作为 near duplicate 的充分条件。

---

## 4.6 DERIVED_SOURCE

用于技术 Evidence：

- GitHub Fork；
- 镜像仓库；
- 文章转载；
- 内容派生；
- 同一原始新闻被多篇文章转述。

处理：

- 保留记录；
- 归入同一 independence cluster；
- 后续统计独立来源时只算一个来源簇。

---

# 5. 文本规范化

所有文本指纹前必须统一规范化。

建议实现为共享函数：

```python
normalize_text(text: str, *, mode: str = "general") -> str
```

最少处理：

1. Unicode NFKC；
2. 英文字母小写化；
3. 全角/半角统一；
4. 连续空白归一；
5. HTML tag 去除；
6. HTML entity 解码；
7. 常见项目符号统一；
8. 连续标点归一；
9. 去首尾空白；
10. URL 中追踪参数不参与文本 hash。

禁止：

- 删除所有数字；
- 删除所有英文；
- 删除技能名称；
- 删除公司名称；
- 使用过度 aggressive 的 stopword 导致职责内容失真。

必须至少保留两份文本：

```text
normalized_text
normalized_text_for_hash
```

`normalized_text_for_hash` 可以更严格地去空白/格式字符。

---

# 6. URL 规范化

继续复用当前 `url_company.py` 的逻辑，并统一成共享 URL normalizer。

当前已有：

- 去掉 `utm_*`
- 去掉 `spm`
- 去掉 `from`
- 去掉 `source`
- 去掉 `channel`
- 去尾部 `/`
- 提取 path/query 中岗位 ID

保留。

补充要求：

1. scheme 统一小写；
2. host 统一小写；
3. 移除默认端口；
4. fragment `#...` 默认移除；
5. query 参数排序；
6. tracking 参数使用 allow/deny list；
7. 不得误删可能是对象 ID 的业务 query 参数。

输出：

```python
normalized_source_url
source_domain
source_object_key
```

其中：

### JD

```text
source_object_key = domain + ":" + job_id
```

### StackOverflow

如果现有输入能够提供 question ID：

```text
source_object_key = "stackoverflow:question:<id>"
```

### GitHub

如果 URL 能规范化为仓库：

```text
source_object_key = "github:<owner>/<repo>"
```

注意：

- 只能从已有 record/URL 提取；
- 不得修改 GitHub 抓取逻辑；
- 不得主动请求 GitHub API 来补字段。

---

# 7. 文本指纹生成

每条 record 最少生成：

```text
normalized_hash
simhash
minhash_signature
sentence_tokens
paragraph_signature
template_signature
```

---

## 7.1 normalized_hash

算法：

```text
SHA-256(normalized_text_for_hash)
```

作用：

- 完全内容重复；
- 批内 O(1) 查重；
- DB 索引查重。

必须建立/复用数据库索引。

---

## 7.2 SimHash

用途：

- 检测整体文本高度相似；
- 对少量插入、删除、格式变化鲁棒。

保持当前 Hamming distance 逻辑。

建议内部统一返回：

```python
simhash_distance(a, b) -> int | None
```

输入缺失时返回 `None`，不要抛出异常中断整个治理流水线。

---

## 7.3 MinHash

用途：

- 局部文本大面积重合；
- 段落搬运；
- 模板复用；
- 转载检测。

MinHash 不能独立承担“同一岗位”身份判断。

统一函数：

```python
minhash_similarity(a, b) -> float | None
```

结果范围：

```text
0.0 ~ 1.0
```

---

## 7.4 Sentence token

用于片段级复用。

建议：

```text
按换行、项目符号、中文句号、英文句号、分号切分
```

过滤：

- 长度 < 6 个有效字符的句子；
- 仅标点；
- 纯联系方式；
- 纯“岗位职责/任职要求”等标题。

保留：

```python
[
    {
        "text": "...",
        "normalized": "...",
        "token_set": {...}
    }
]
```

---

## 7.5 Paragraph signature

用于检测：

- 段落顺序；
- 段落重排；
- 同一正文被重新排版。

建议 signature 至少包含：

```text
paragraph_count
paragraph_hashes
paragraph_token_sets
```

不要只保留一个不可解释 hash。

---

# 8. 模板识别修正

当前项目有：

```text
template_score >= 0.6
```

并构造：

```text
normalized_title + skills + paragraph_count
```

作为 `template_signature`。

保留 signature，但修改用途。

## 8.1 新规则

`template_signature` 相同：

```text
=> TEMPLATE_REUSE
```

而不是：

```text
=> NEAR_DUPLICATE
```

除非同时满足其它身份/内容证据。

例如：

```python
if same_template:
    template_evidence = 1.0
else:
    template_evidence = 0.0
```

它只能参与综合评分的弱项：

```text
weight <= 0.05
```

---

## 8.2 通用模板句降权

建立“模板句权重”逻辑。

不要简单维护死列表。

对于批内/历史数据，可以按句子文档频率近似：

```text
sentence_frequency(s)
```

定义：

```text
rare_weight(s) = log((N + 1) / (freq(s) + 1))
```

再归一化到：

```text
0 ~ 1
```

常见句：

```text
具有良好的沟通能力
具备团队合作精神
本科及以上学历
```

权重应低。

专业稀有句：

```text
负责基于多模态模型构建工业异常检测数据合成链路
```

权重应高。

若当前系统没有全局 sentence frequency 表：

- 第一版允许基于当前候选集合/批次统计；
- 不得为了此功能修改抓取或图谱模块。

---

# 9. JD 通路：完整检测顺序

JD 必须严格按以下层级执行。

```text
JD record
   │
   ▼
Feature Build
   │
   ▼
Strong Exact Rules
   │
   ├── exact -> return exact relation
   │
   ▼
Candidate Retrieval
   │
   ▼
Fingerprint Similarity
   │
   ▼
Structured JD Similarity
   │
   ▼
Semantic Similarity
   │
   ▼
Contradiction Guard
   │
   ▼
Evidence Fusion
   │
   ├── near duplicate
   ├── cross-source repost
   ├── content reuse
   ├── template reuse
   └── independent
```

---

# 10. JD 第一层：Strong Exact Rules

按强度依次执行。

## 10.1 normalized_hash 相同

```python
if a.normalized_hash and a.normalized_hash == b.normalized_hash:
    EXACT_DUPLICATE
```

这是最高优先级。

---

## 10.2 normalized_source_url 相同

```python
if normalized_url_equal:
    EXACT_DUPLICATE
```

但需要排除：

- 首页；
- 分类页；
- 搜索页；
- 无具体岗位对象的列表页。

如果无法确认是具体对象 URL：

- 不能直接 exact；
- 只作为候选召回依据。

---

## 10.3 source_job_key 相同

```python
if source_job_key_equal:
    EXACT_DUPLICATE
```

前提：

- key 不是空；
- key 包含 source/domain namespace；
- 避免不同站点相同数字 ID 冲突。

---

## 10.4 极高文本指纹相似

保留当前规则，但增加“身份冲突保护”。

当前规则：

```text
SimHash distance <= 2 AND MinHash >= 0.90
OR
MinHash >= 0.98
```

新规则：

```python
if ultra_high_fingerprint_similarity:
    if not has_strong_identity_conflict(a, b):
        EXACT_DUPLICATE
    else:
        CONTENT_REUSE
```

---

# 11. 身份冲突保护 Contradiction Guard

这是本次必须新增的保护逻辑。

目的：

> 防止“正文复制”被错误判成“同一 JD”。

定义：

```python
def has_strong_identity_conflict(a, b) -> bool:
    ...
```

至少检查：

### 公司冲突

如果两个公司字段都非空：

```text
normalized_company_name 明显不同
```

则视为强冲突。

公司别名应复用项目已有公司标准化能力；若 duplicate_detection 内已有 normalize company 就使用，不得修改上游抽取。

### 岗位冲突

岗位名都存在，且相似度极低：

```text
title_similarity < 0.30
```

可视为冲突。

### 城市冲突

城市不同本身不能作为绝对冲突，因为同一 JD 可能多地招聘。

只能作为辅助冲突。

### source_job_key 冲突

同一平台：

```text
source_job_key 不同
```

不是强冲突，因为平台可能重新发布。

不得仅凭这个否决。

---

# 12. JD Candidate Retrieval

不得对数据库全表做 pairwise similarity。

必须先召回小候选集。

当前 `incremental.py` 已有候选查询思路：

- `normalized_source_url`
- `source_job_key`
- `normalized_hash`
- `content_hash`
- `normalized_company_name + normalized_title + normalized_city`

全部保留。

---

## 12.1 候选召回优先级

建议：

### Priority A：强键

```text
normalized_source_url
source_job_key
normalized_hash
content_hash
```

### Priority B：业务身份

```text
company + title + city
company + title
title + city
```

### Priority C：指纹候选

如果已有可用索引/LSH：

```text
MinHash bucket
SimHash bucket
```

若项目当前没有数据库级 LSH：

- 不要求为了本次改造引入复杂外部服务；
- 可以保持 batch 内指纹召回；
- DB 增量主要依赖强键和业务字段；
- 不允许全库扫描。

---

## 12.2 候选数量上限

必须设置：

```text
max_candidates
```

建议默认：

```text
100
```

可配置范围：

```text
20 ~ 500
```

超过时优先保留：

1. 强键命中；
2. 同公司同岗位；
3. 时间更接近；
4. 指纹更接近。

---

# 13. 把 PostgreSQL Candidate Repository 真正接入主流程

这是当前项目已知缺口，属于本次必须完成项。

当前状态：

```text
有 options.database_duplicate_candidates -> 使用注入候选
否则 -> 当前进程历史 records
```

同时 repository 已存在 SQL，但未完全自动接入。

目标：

```text
incoming record
   │
   ▼
batch/local candidates
   │
   +
   ▼
database candidate repository
   │
   ▼
deduplicated candidate union
   │
   ▼
detector
```

Codex 应实现：

```python
async def collect_duplicate_candidates(record, options, repository):
    ...
```

或在现有同步风格下保持同步，不强制改 async 架构。

规则：

1. `options.database_duplicate_candidates` 若明确传入：
   - 保持兼容；
   - 仍优先使用注入候选，便于测试。

2. 若未注入且 DB repository 可用：
   - 自动查询数据库候选。

3. 若 DB 不可用：
   - fallback 到当前内存历史 records；
   - 不得让整个数据治理流程崩溃。

4. DB 查询异常：
   - 记录 warning；
   - 不吞掉业务 record；
   - 不误判 duplicate。

---

# 14. JD 结构化相似度

当前 `jd_similarity()` 已包含：

```text
岗位名相似度              0.12
公司一致性                0.08
职责文本相似度            0.15
要求文本相似度            0.15
技能集合 Jaccard          0.10
全文 token 近似           0.18
职责模块 token 相似度      0.10
要求模块 token 相似度      0.07
段落顺序相似度            0.05
段落重排 bonus            0.05
```

本次不应粗暴删除这个函数，而应把它拆成“可解释证据”。

建议返回：

```python
SimilarityBreakdown(
    title_score,
    company_score,
    city_score,
    responsibility_score,
    requirement_score,
    skill_score,
    full_text_score,
    responsibility_token_score,
    requirement_token_score,
    paragraph_order_score,
    paragraph_reorder_bonus,
    semantic_score,
    simhash_score,
    minhash_score,
)
```

最终总分必须可追溯。

---

# 15. Semantic Similarity 的具体实现

Semantic Similarity 只用于：

- 候选集精排；
- 改写后的同义 JD；
- 技术文章改写后的转载检测。

不用于全库召回。

---

## 15.1 接口

定义：

```python
class SemanticEncoder(Protocol):
    def encode(self, text: str) -> Sequence[float]:
        ...
```

必须支持：

```text
encoder unavailable
```

的情况。

---

## 15.2 依赖策略

Codex 先检查项目是否已有 embedding 服务。

### 如果已有

直接复用。

禁止新增第二套 embedding 基础设施。

### 如果没有

在 duplicate detection 内实现可选 adapter：

```text
semantic_enabled = false/true
```

默认行为应兼容当前项目。

测试中禁止依赖真实远程模型。

必须用 fake/stub encoder。

不允许因为本模块导致：

- 项目启动必须下载模型；
- 测试必须联网；
- 没有 GPU 就无法运行。

---

## 15.3 文本输入

JD embedding 不直接使用所有原始内容。

建议拼接：

```text
title
responsibilities
requirements
skills
```

例如：

```text
[岗位] Java后端工程师
[职责] ...
[要求] ...
[技能] Java, Spring Boot, MySQL
```

避免把：

- 公司介绍；
- 福利；
- 联系方式；

作为语义主内容。

---

# 16. JD 综合评分

强 exact rule 之外，近重复使用分组评分。

建议：

```text
S_fingerprint
S_semantic
S_structured
S_structure
S_identity
```

定义：

```text
S_fingerprint =
    0.45 * minhash_similarity
  + 0.35 * simhash_similarity
  + 0.20 * full_token_similarity
```

SimHash distance 映射为：

```python
simhash_similarity = max(0.0, 1.0 - distance / 16.0)
```

上限截断到 `[0, 1]`。

---

## 16.1 Structured Score

```text
S_structured =
    0.20 * title
  + 0.15 * company
  + 0.10 * city
  + 0.20 * responsibilities
  + 0.15 * requirements
  + 0.20 * skills
```

---

## 16.2 Final Duplicate Score

```text
DuplicateScore =
    0.25 * S_fingerprint
  + 0.20 * S_semantic
  + 0.35 * S_structured
  + 0.10 * S_structure
  + 0.10 * S_identity
```

注意：

- `S_identity` 不是 URL/job id 强证据；
- 强证据已在前面直接判 exact；
- 这里表示“公司/岗位/城市/时间整体身份一致性”。

---

## 16.3 缺失值处理

禁止把缺失字段当 0 分直接拉低总分。

必须使用“有效权重重新归一化”。

例如 semantic disabled：

原权重：

```text
fingerprint 0.25
semantic    0.20
structured  0.35
structure   0.10
identity    0.10
```

semantic 缺失后：

```text
effective_sum = 0.80
```

其它权重除以 `0.80` 重新归一。

---

# 17. JD 判定矩阵

建议默认阈值：

```text
exact_fingerprint:
  simhash_distance <= 2 and minhash >= 0.90
  OR minhash >= 0.98

near_duplicate_score >= 0.88

possible_near_score >= 0.78

cross_source_token_jaccard >= 0.82
```

但阈值必须放配置，不得散落硬编码。

---

## 17.1 Exact

```text
Strong Exact Rule
OR
Ultra-high fingerprint + no identity conflict
```

输出：

```text
EXACT_DUPLICATE
```

---

## 17.2 Cross-source repost

满足：

```text
same company
same/similar title
same/suitable city
different source domain
token Jaccard >= 0.82
```

或者：

```text
DuplicateScore >= 0.88
AND same company
AND different source domain
```

输出内部关系：

```text
CROSS_SOURCE_REPOST
```

外部 cleaning status 若当前只支持 `near_duplicate`：

```text
cleaning_status = near_duplicate
reason = cross_source_repost...
```

不得为了 subtype 修改外部通用枚举。

---

## 17.3 Near Duplicate

```text
DuplicateScore >= 0.88
AND no strong identity conflict
```

---

## 17.4 Content Reuse

满足任一：

```text
strong identity conflict
AND
high textual overlap
```

例如：

```text
different company
AND
MinHash >= 0.82
```

或者：

```text
different company
AND
copied_sentence_ratio >= 0.60
```

输出：

```text
CONTENT_REUSE
```

关键：

> 不能把 CONTENT_REUSE 记录 discard 成 duplicate。

---

# 18. 片段级内容复用检测

这是“抄袭/转载线索”检测核心。

不要只看全文。

---

## 18.1 Sentence Matching

对两条文本：

```text
A sentences = a1, a2, ..., an
B sentences = b1, b2, ..., bm
```

每个有效句子计算：

1. token Jaccard；
2. 可选 semantic similarity；
3. 长度比。

定义句子匹配：

```text
token_jaccard >= 0.85
OR
semantic_similarity >= 0.92
```

同时要求：

```text
min(normalized_length) >= 12
```

避免短模板句造成误报。

---

## 18.2 Copied Sentence Ratio

不要按“句子数”简单平均。

按有效字符数加权：

```text
copied_char_count
-----------------
total_non_template_char_count
```

分别计算：

```text
A_to_B_copy_ratio
B_to_A_copy_ratio
```

因为转载可能只复制 A 的一部分。

---

## 18.3 Rare Sentence Weight

匹配句子使用：

```text
rare_weight
```

最终：

```text
weighted_copy_ratio =
Σ(matched_sentence_length * rare_weight)
/
Σ(sentence_length * rare_weight)
```

---

## 18.4 JD 分区权重

若 record 已有：

```text
responsibilities
requirements
```

分别计算。

建议：

```text
ReuseScore =
    0.55 * responsibility_copy_ratio
  + 0.30 * requirement_copy_ratio
  + 0.15 * rare_sentence_overlap
```

如果职责/要求无法拆分：

- 使用全文非模板句；
- 重新归一有效权重。

---

# 19. `copy_chain` 修正

当前 `source_independence.py` 会记录：

```text
sourceA -> sourceB
```

但仅凭相似度无法可靠判断传播方向。

因此：

## 19.1 有明确时间时

如果：

```text
observed_at(A) < observed_at(B)
```

且差异明显：

```text
A -> B
```

只能标记：

```text
probable_direction
```

不能标记为法律事实。

---

## 19.2 时间相同或缺失

使用：

```text
A <-> B
```

或：

```text
undetermined
```

禁止硬造单向 copy chain。

---

# 20. Evidence 通路的边界

Evidence 通路只处理：

```text
重复
近重复
转载
内容复用
Fork/派生
来源独立性
```

本次严禁加入：

```text
技术热度计算
趋势融合
技能热度评分
Evidence relevance
Evidence confidence
实体链接
岗位-技能映射
图谱 Evidence 生成
```

这些属于其他业务模块。

---

# 21. Evidence 输入兼容层

由于严禁修改抓取模块，duplicate detection 必须接受现有 Evidence records。

定义内部 adapter：

```python
EvidenceDuplicateAdapter.from_record(record)
```

只读取现有可用字段。

可能读取：

```text
id
url
source_url
domain
source
source_type
title
content
text
body
published_at
observed_at
metadata
```

实际字段由 Codex 根据项目现状映射。

禁止要求上游新增字段。

---

# 22. Evidence 类型判定

内部：

```text
source_platform
source_kind
```

只用于 duplicate detection。

通过现有 URL/domain/metadata 推断。

例如：

```text
github.com
=> source_platform = github

stackoverflow.com
=> stackoverflow

infoq.cn / infoq.com
=> infoq
```

如果无法识别：

```text
source_platform = generic_web
```

不得报错。

---

# 23. InfoQ / 技术文章重复治理

适用于：

```text
InfoQ
技术博客
媒体文章
普通网页 Evidence
```

检测顺序：

```text
canonical URL
   ↓
normalized hash
   ↓
MinHash / SimHash
   ↓
sentence reuse
   ↓
cross-domain source independence
```

---

## 23.1 同 URL

```text
EXACT_DUPLICATE
```

---

## 23.2 同内容 hash

即使不同 URL：

```text
EXACT_DUPLICATE
```

同时：

```text
same independence cluster
```

---

## 23.3 跨域高重合

例如：

```text
InfoQ article
vs
other blog
```

如果：

```text
MinHash >= 0.90
OR
weighted_copy_ratio >= 0.70
```

输出：

```text
CONTENT_REUSE
or
DERIVED_SOURCE
```

如果时间顺序清晰：

```text
probable repost
```

---

# 24. StackOverflow Evidence 重复治理

禁止调用 StackOverflow API 补数据。

只能使用已抓取 record。

---

## 24.1 Question ID

如果 URL 可解析：

```text
/questions/<id>/...
```

则：

```text
source_object_key = stackoverflow:question:<id>
```

相同：

```text
EXACT_DUPLICATE
```

---

## 24.2 相似问题

两个 question ID 不同：

即使正文相似，也不能直接 exact。

应：

```text
NEAR_DUPLICATE or CONTENT_REUSE
```

具体：

- 如果当前 metadata 明确有 duplicate relation，可 `DERIVED_SOURCE`；
- 若无，只根据内容，不能伪造 StackOverflow 官方 duplicate 关系。

---

# 25. GitHub Evidence 重复治理

禁止调用 GitHub API 补数据。

只处理已有 URL/metadata。

---

## 25.1 Canonical Repository

把仓库 URL 规范化：

```text
https://github.com/Owner/Repo/
https://github.com/owner/repo.git
```

统一为：

```text
github:owner/repo
```

注意 GitHub owner/repo 大小写规范可以做 lower-case identity。

同 canonical repo：

```text
EXACT_DUPLICATE
```

---

## 25.2 Repo 子页面

例如：

```text
/issues
/releases
/tree/main
blob/...
```

如果当前 Evidence 的业务对象是“仓库级热度证据”：

- 应归一到 repository key；
- 但不要擅自丢弃 issue/release 级内容。

必须根据现有 record `source_kind` / metadata 判断。

若无法判断：

- 不要强行 exact；
- 只作为同 source cluster。

---

## 25.3 Fork / Mirror

如果现有 metadata 能明确提供：

```text
fork
parent
upstream
mirror
```

输出：

```text
DERIVED_SOURCE
```

并归入同 independence cluster。

如果 metadata 没有：

- 可以通过 README/content 高重合产生 `CONTENT_REUSE`；
- 不能声称“这是 Fork”。

---

# 26. Shared Source Independence

把当前 `source_independence.py` 从“JD 特例”升级成共享分析能力，但保留现有对外调用兼容。

建议内部接口：

```python
class SourceIndependenceAnalyzer:
    def analyze(
        self,
        a: DuplicateFeatureRecord,
        b: DuplicateFeatureRecord,
        relation: DuplicateRelation
    ) -> IndependenceResult:
        ...
```

---

# 27. Independence Cluster

内部维护：

```text
independence_cluster_id
```

含义：

> 一个簇中的记录不能被后续统计逻辑当成多个完全独立来源。

但本次 duplicate detection 只负责生成这个簇。

不负责：

```text
independent_source_count
```

最终怎么算。

---

## 27.1 聚类规则

以下关系默认同 independence cluster：

```text
EXACT_DUPLICATE
CROSS_SOURCE_REPOST
DERIVED_SOURCE
high-confidence CONTENT_REUSE
```

`NEAR_DUPLICATE`：

- 如果确认同一 JD，不独立；
- 如果只是相似岗位，不能强行合并。

`TEMPLATE_REUSE`：

- 默认仍然独立；
- 因为“用同一模板”不代表来源不独立。

---

# 28. Relation 数据结构

建议：

```python
class DuplicateRelation:
    record_id: str
    matched_record_id: str

    entity_kind: str

    relation_type: str

    final_score: float | None

    evidence: dict

    primary_record_id: str | None

    independence_cluster_id: str | None

    probable_direction: str | None

    detector_version: str
```

`evidence` 示例：

```json
{
  "normalized_hash_equal": false,
  "normalized_url_equal": false,
  "source_object_key_equal": false,
  "simhash_distance": 4,
  "minhash_similarity": 0.91,
  "title_similarity": 0.96,
  "company_similarity": 1.0,
  "city_similarity": 1.0,
  "responsibility_similarity": 0.90,
  "requirement_similarity": 0.86,
  "skill_jaccard": 0.83,
  "semantic_similarity": 0.92,
  "weighted_copy_ratio": 0.68
}
```

目标：

> 每个判定必须可解释。

禁止只存：

```json
{"score": 0.91}
```

---

# 29. Primary Record 选择

Exact duplicate / near duplicate cluster 需要 primary。

不要默认“先来的就是 primary”。

建议排序：

```text
1. source completeness
2. source identity reliability
3. text completeness
4. observed_at 更早
5. record_id 稳定排序
```

但禁止引入复杂来源质量模型。

可以实现简单 deterministic comparator：

```python
primary_rank = (
    has_source_job_key,
    has_canonical_url,
    text_length,
    -observed_timestamp,
    record_id
)
```

必须稳定、可测试。

---

# 30. Batch 去重

批次内必须首先建立 map：

```text
normalized_hash -> primary record
normalized_url -> primary record
source_job_key -> primary record
source_object_key -> primary record
```

避免 O(n²) 先做所有强证据比较。

然后只对剩余候选执行相似度。

---

# 31. Incremental Governance

`incremental.py` 的职责应明确：

```text
输入一个新 record
    ↓
构建 feature
    ↓
从 DB + batch 召回 candidate
    ↓
执行 detector
    ↓
写 relation / status
    ↓
返回治理结果
```

禁止：

- 扫全库；
- 在增量流程中做全局重新聚类；
- 在这里计算岗位热度。

---

# 32. Global Governance

`global_governance.py` 只做重复治理相关全局修复：

允许：

- 重算 duplicate cluster；
- 修复 primary；
- 合并重叠 independence cluster；
- 发现历史近重复；
- 修复过期 detector version；
- 重新运行新阈值。

禁止：

- 重抓网页；
- 重建知识图谱；
- 重算岗位热度；
- 重跑全部 NLP 抽取。

---

# 33. 数据库索引

必须检查并复用当前 migration。

至少确保以下字段有索引：

```text
normalized_hash
content_hash
normalized_source_url
source_job_key
normalized_company_name
normalized_title
normalized_city
```

组合索引建议：

```text
(normalized_company_name, normalized_title, normalized_city)
(normalized_company_name, normalized_title)
```

Evidence 若有统一表且字段存在，可增加：

```text
source_object_key
source_domain
```

但禁止为了索引修改抓取字段。

---

# 34. SQL 候选查询要求

SQL 必须：

- 只返回必要字段；
- 限制候选数；
- 使用 index-friendly 条件；
- 禁止 `%keyword%` 全表 LIKE 作为主要召回；
- 禁止对全文在 SQL 中逐条算 Levenshtein；
- 禁止全表 Cross Join。

伪 SQL：

```sql
SELECT ...
FROM records
WHERE normalized_hash = :normalized_hash
   OR normalized_source_url = :normalized_source_url
   OR source_job_key = :source_job_key
   OR (
       normalized_company_name = :company
       AND normalized_title = :title
       AND normalized_city = :city
   )
ORDER BY observed_at DESC
LIMIT :max_candidates;
```

实际表名按项目现状使用。

---

# 35. Cleaning Status 兼容策略

Codex 必须先检查当前枚举。

如果已有：

```text
exact_duplicate
near_duplicate
...
```

继续使用。

内部新增 subtype 时：

```text
relation_type
reason
metadata
```

不要为了本模块破坏外部状态机。

推荐映射：

```text
EXACT_DUPLICATE
-> cleaning_status = exact_duplicate

NEAR_DUPLICATE
-> cleaning_status = near_duplicate

CROSS_SOURCE_REPOST
-> cleaning_status = near_duplicate

CONTENT_REUSE
-> 不得自动 discard
-> 保持现有“有效/清洗后”状态
-> 仅写 relation/reason/metadata

TEMPLATE_REUSE
-> 不得自动 discard

DERIVED_SOURCE
-> Evidence 原始记录保留
-> 仅降低独立性
```

---

# 36. discard_reason 规范

继续兼容当前：

```text
batch_duplicate_of:<primary_id>
```

建议统一 reason code：

```text
batch_duplicate_of:<id>
db_duplicate_of:<id>
same_normalized_url:<id>
same_source_object_key:<id>
ultra_high_fingerprint:<id>
cross_source_repost_of:<id>
```

Content reuse 不写 discard reason。

改为：

```text
reuse_relation_with:<id>
```

如果当前结构只有 `discard_reason` 没有普通 reason：

- 不允许错误填 discard_reason；
- 在 duplicate detection 内部 audit metadata 记录。

---

# 37. 配置集中化

所有阈值集中到一个 duplicate config。

例如：

```python
class DuplicateDetectionConfig:
    exact_simhash_distance: int = 2
    exact_minhash_similarity: float = 0.90
    exact_minhash_only_similarity: float = 0.98

    near_simhash_distance: int = 8
    near_minhash_similarity: float = 0.82

    candidate_minhash_floor: float = 0.35

    duplicate_score_threshold: float = 0.88
    possible_duplicate_threshold: float = 0.78

    cross_source_jaccard_threshold: float = 0.82

    sentence_jaccard_threshold: float = 0.85
    sentence_semantic_threshold: float = 0.92

    content_reuse_ratio_threshold: float = 0.60
    derived_content_ratio_threshold: float = 0.70

    max_candidates: int = 100

    semantic_enabled: bool = False
```

禁止 detector.py 各处散落 magic number。

---

# 38. detector.py 目标职责

当前 `detector.py` 不应继续无限增长。

建议最终只负责 orchestration：

```python
class DuplicateDetector:
    def detect(record, candidates, context):
        features = feature_builder.build(record)

        exact = exact_detector.detect(...)
        if exact:
            return exact

        scored = similarity_engine.compare(...)

        relation = classifier.classify(scored)

        independence = independence_analyzer.analyze(...)

        return result
```

具体工具逻辑放入子模块。

但：

> 如果当前项目规模较小，不需要为了“漂亮目录”大规模搬文件。

Codex 应优先进行**最小必要重构**。

---

# 39. 推荐目录结构

如果当前 duplicate_detection 已经较复杂，可逐步调整到：

```text
duplicate_detection/
│
├── detector.py
├── config.py
├── models.py
│
├── shared/
│   ├── normalization.py
│   ├── fingerprints.py
│   ├── similarity.py
│   ├── sentence_reuse.py
│   └── semantic.py
│
├── jd/
│   ├── exact.py
│   ├── structured_similarity.py
│   └── classifier.py
│
├── evidence/
│   ├── adapter.py
│   ├── article.py
│   ├── stackoverflow.py
│   ├── github.py
│   └── classifier.py
│
├── source_independence.py
├── incremental.py
├── global_governance.py
└── repository.py
```

如果已有等价文件：

- 不要强制重命名；
- 不要为了匹配本文档而制造大规模 import diff；
- 按职责落实即可。

---

# 40. Evidence Governance 不得反向污染 JD 逻辑

例如 GitHub：

```text
Fork
```

是 Evidence 特有关系。

JD classifier 不应知道：

```text
fork
upstream
repo
```

同理：

```text
company + title + city
```

是 JD 特征。

Generic article detector 不应依赖它。

共享的只能是：

```text
normalization
URL
hash
SimHash
MinHash
sentence matching
semantic similarity
relation model
independence cluster
```

---

# 41. 不修改 Knowledge Graph Builder

duplicate detection 最终只需要提供：

```text
有效 record
duplicate relation
independence metadata
```

后续图谱构建是否使用：

```text
independence_cluster_id
```

由现有代码决定。

如果当前图谱模块完全不知道这个字段：

> 本次不要去改图谱模块。

只保证 duplicate governance 能持久化/返回该信息，为后续联调预留。

---

# 42. 不修改 Evidence 最终 Schema

现有最终 Evidence：

```text
id
source_type
source_ref
company
observed_at
stance
excerpt
confidence
```

本模块不能：

- 修改字段；
- 修改 source_type 枚举；
- 修改 excerpt 限制；
- 修改 evidence_ids 机制；
- 修改图谱中 evidence 引用逻辑。

---

# 43. 日志和可观测性

每次重复判定至少记录：

```text
record_id
candidate_id
relation_type
detector_stage
final_score
reason_code
```

Debug 级别可记录 breakdown。

禁止日志写：

- 完整 JD 原文；
- 完整文章；
- 大段用户数据。

只写 ID 和指标。

---

# 44. Detector Version

建议内部结果记录：

```text
detector_version = "duplicate_v2"
```

目的：

- Global Governance 可以识别旧判定；
- 调整阈值后可重跑。

这只是治理内部 metadata。

不得写进最终知识图谱 Schema。

---

# 45. 测试要求：JD Exact

必须新增/保留：

### Test 1

同文本，格式不同但规范化后相同：

```text
=> EXACT_DUPLICATE
```

### Test 2

URL：

```text
/job/123?utm_source=x
/job/123?from=y
```

=> same normalized URL。

### Test 3

同 source_job_key：

```text
=> EXACT_DUPLICATE
```

### Test 4

极高 MinHash，但公司明确不同：

```text
=> CONTENT_REUSE
!= EXACT_DUPLICATE
```

这是本次关键回归测试。

---

# 46. 测试要求：JD Near

### Test 5

同公司、同岗位、同城市，不同平台，正文 85% 相似：

```text
=> CROSS_SOURCE_REPOST
```

### Test 6

同公司、岗位名轻微变化、职责/技能高度相似：

```text
=> NEAR_DUPLICATE
```

### Test 7

同模板签名但公司、职责实际不同：

```text
=> TEMPLATE_REUSE
!= NEAR_DUPLICATE
```

---

# 47. 测试要求：内容复用

### Test 8

公司不同：

A：

```text
负责工业视觉平台设计
构建异常检测算法
优化模型推理性能
```

B：

```text
负责网站维护
构建异常检测算法
优化模型推理性能
```

预期：

```text
CONTENT_REUSE
```

并且：

```text
record B 不被 discard
```

---

# 48. 测试要求：InfoQ / Article Evidence

### Test 9

相同 article URL：

```text
=> EXACT_DUPLICATE
```

### Test 10

不同域名，正文 90% 一致：

```text
=> CONTENT_REUSE or DERIVED_SOURCE
```

并进入相同 independence cluster。

---

# 49. 测试要求：StackOverflow

### Test 11

同 question ID，不同 URL slug：

```text
/questions/123/foo
/questions/123/bar
```

预期：

```text
EXACT_DUPLICATE
```

### Test 12

不同 question ID，正文高度相似：

```text
!= EXACT_DUPLICATE
```

如果没有官方 duplicate metadata：

```text
CONTENT_REUSE / NEAR_DUPLICATE
```

---

# 50. 测试要求：GitHub

### Test 13

```text
github.com/Owner/Repo
github.com/owner/repo.git
```

=> same repo identity。

### Test 14

已有 metadata：

```text
fork = true
parent = owner/original
```

预期：

```text
DERIVED_SOURCE
same independence cluster
```

不得标为：

```text
EXACT_DUPLICATE
```

除非本身 canonical repo 完全相同。

---

# 51. 测试要求：DB Incremental

### Test 15

无 `options.database_duplicate_candidates`：

- repository 正常；
- 自动查询 DB；
- candidate 被 detector 使用。

### Test 16

有显式 `options.database_duplicate_candidates`：

- 保持测试注入兼容。

### Test 17

DB 查询异常：

- pipeline 不崩；
- fallback；
- warning。

### Test 18

验证 SQL 不执行全表 pairwise 扫描。

---

# 52. 测试要求：输出兼容性

必须加 regression test：

输入治理前后：

- 最终知识图谱 Schema 不新增字段；
- `EvidenceSourceType` 不新增枚举；
- `source_type` 仍只允许：
  - `jd`
  - `report`
  - `interview`
  - `other`

如果 duplicate 模块当前不直接生成图谱，则至少测试：

> duplicate result 中新增 metadata 不会污染已有外部 DTO。

---

# 53. 测试要求：禁止修改范围

Codex 完成后必须做 Git diff audit。

确认 diff 不包含：

```text
crawler
scraper
spider
ingestion source adapters
knowledge_graph builder
graph construction
trend
emerging
resume
matching
learning path
frontend
```

如果出现：

> 回滚这些无关改动。

---

# 54. 性能要求

目标不是理论最优，而是避免明显不可扩展。

必须保证：

### Batch 强证据

接近：

```text
O(n)
```

通过 HashMap。

### 新记录 DB 增量

```text
O(index lookup + K comparisons)
```

其中：

```text
K <= max_candidates
```

### 禁止

```text
每来一条新数据扫描整个 PostgreSQL 表
```

### Global

允许离线较重，但仍应先分桶/召回，避免无条件：

```text
O(N²)
```

---

# 55. 容错要求

任何可选特征失败：

```text
embedding
MinHash
SimHash
paragraph parse
```

不能导致整个治理失败。

原则：

```text
强证据可用 -> 继续
部分弱证据缺失 -> 有效权重重归一
所有相似度特征都不可用 -> 返回 UNKNOWN/INDEPENDENT，绝不能误删
```

---

# 56. 不能使用“失败即重复”的策略

以下情况一律不得判 duplicate：

```text
字段解析失败
公司缺失
岗位缺失
URL 缺失
embedding 失败
DB 候选查询失败
```

宁可漏检，也不能误删。

---

# 57. 推荐实现顺序

Codex 应按以下顺序修改。

## Phase 1：Baseline

1. 跑现有 duplicate tests；
2. 记录当前行为；
3. 找到主调用链；
4. 找到 repository；
5. 找到 cleaning status。

---

## Phase 2：模型与配置

1. 增加统一 relation type；
2. 增加 SimilarityBreakdown；
3. 集中阈值 config；
4. 保持现有 API 向后兼容。

---

## Phase 3：Shared Core

整理：

```text
normalization
URL normalization
Hash
SimHash
MinHash
sentence matching
paragraph similarity
```

不要一次性重写所有代码。

---

## Phase 4：JD 修正

优先完成：

1. identity conflict guard；
2. template reuse 不再直接 near duplicate；
3. content reuse 不 discard；
4. source repost subtype；
5. score breakdown。

---

## Phase 5：DB Incremental

把 repository 真正接到主治理流程。

这是必须完成项。

---

## Phase 6：Evidence Duplicate

增加：

```text
generic article
StackOverflow
GitHub
```

的 duplicate policy。

不改抓取模块。

---

## Phase 7：Source Independence

把现有逻辑升级成共享 independence analysis。

---

## Phase 8：Semantic Optional

如果项目已有 embedding：

- 接入。

如果没有：

- 实现可插拔接口；
- 默认关闭；
- 用 fake encoder 测试；
- 不强行增加运行时重依赖。

---

## Phase 9：Tests

完成本文档全部 regression cases。

---

## Phase 10：Safety Audit

检查：

```text
git diff
```

确保没改不相干功能。

---

# 58. 完成后的主流程伪代码

```python
def govern_duplicate(record, context):
    # 1. determine entity kind inside duplicate detection only
    kind = detect_duplicate_entity_kind(record)

    # 2. build internal features
    features = feature_builder.build(record, kind=kind)

    # 3. batch strong duplicate index
    strong_batch_match = batch_index.find(features)

    if strong_batch_match:
        return exact_duplicate_result(
            record,
            strong_batch_match,
            reason="batch_strong_identity",
        )

    # 4. collect candidates
    candidates = candidate_collector.collect(
        features,
        injected=context.options.database_duplicate_candidates,
        repository=context.duplicate_repository,
        in_memory=context.history_records,
    )

    # 5. compare
    relations = []

    for candidate in candidates:
        candidate_features = feature_builder.build(candidate, kind=kind)

        # 5.1 exact
        exact = exact_detector.detect(features, candidate_features)
        if exact:
            relations.append(exact)
            continue

        # 5.2 similarity evidence
        breakdown = similarity_engine.compare(
            features,
            candidate_features,
        )

        # 5.3 subtype-specific policy
        if kind == "jd":
            relation = jd_classifier.classify(
                features,
                candidate_features,
                breakdown,
            )
        else:
            relation = evidence_classifier.classify(
                features,
                candidate_features,
                breakdown,
            )

        if relation:
            # 5.4 independence
            relation.independence = source_independence.analyze(
                features,
                candidate_features,
                relation,
            )
            relations.append(relation)

    # 6. choose strongest relation
    result = relation_resolver.resolve(relations)

    # 7. apply compatibility mapping
    return compatibility_mapper.to_existing_governance_result(result)
```

---

# 59. JD Classifier 伪代码

```python
def classify_jd(a, b, s):
    if has_strong_identity_conflict(a, b):
        if s.weighted_copy_ratio >= cfg.content_reuse_ratio_threshold:
            return CONTENT_REUSE

        if s.minhash_similarity >= cfg.near_minhash_similarity:
            return CONTENT_REUSE

        return None

    if (
        same_company(a, b)
        and similar_title(a, b)
        and different_domain(a, b)
        and s.full_token_jaccard >= cfg.cross_source_jaccard_threshold
    ):
        return CROSS_SOURCE_REPOST

    if s.duplicate_score >= cfg.duplicate_score_threshold:
        return NEAR_DUPLICATE

    if s.template_equal:
        return TEMPLATE_REUSE

    if s.weighted_copy_ratio >= cfg.content_reuse_ratio_threshold:
        return CONTENT_REUSE

    return None
```

---

# 60. Evidence Classifier 伪代码

```python
def classify_evidence(a, b, s):
    # exact object identity
    if same_source_object(a, b):
        return EXACT_DUPLICATE

    # known GitHub derived relationship from existing metadata
    if github_known_fork_or_mirror(a, b):
        return DERIVED_SOURCE

    # exact content under different source
    if same_normalized_hash(a, b):
        return EXACT_DUPLICATE

    # high content reuse across sources
    if (
        different_domain(a, b)
        and s.weighted_copy_ratio >= cfg.derived_content_ratio_threshold
    ):
        return DERIVED_SOURCE

    if s.weighted_copy_ratio >= cfg.content_reuse_ratio_threshold:
        return CONTENT_REUSE

    if s.duplicate_score >= cfg.duplicate_score_threshold:
        return NEAR_DUPLICATE

    return None
```

---

# 61. 关系优先级

同一 candidate 同时命中多个规则时：

```text
EXACT_DUPLICATE
>
CROSS_SOURCE_REPOST / DERIVED_SOURCE
>
NEAR_DUPLICATE
>
CONTENT_REUSE
>
TEMPLATE_REUSE
>
INDEPENDENT
```

但注意：

存在 identity conflict 时：

```text
EXACT_DUPLICATE
```

只能来自真正强身份：

```text
same normalized hash
same canonical object
```

不能来自普通高语义相似。

---

# 62. 最终结果选择

一个 record 可能匹配多个 candidate。

例如：

```text
JD3 exact duplicate JD2
JD2 near duplicate JD1
```

则：

```text
primary cluster = JD1
```

应支持关系传递到 cluster。

但不要简单把所有相似关系做无条件传递。

例如：

```text
A CONTENT_REUSE B
B CONTENT_REUSE C
```

不能推出：

```text
A CONTENT_REUSE C
```

---

# 63. Cluster 类型必须分开

至少逻辑上区分：

```text
duplicate_cluster
independence_cluster
template_cluster
```

不能用一个 cluster_id 表达所有关系。

含义：

### duplicate_cluster

同一个业务实体/岗位。

### independence_cluster

来源不独立。

### template_cluster

相同模板。

它们可能重合，也可能不同。

---

# 64. 数据持久化策略

Codex 必须先检查现有表。

优先：

```text
已有 duplicate relation / governance audit
```

如果存在：

- 扩展已有结构；
- 允许 JSON metadata 存 breakdown。

如果完全不存在，才允许新增重复治理专用结构，例如：

```sql
duplicate_relation
duplicate_cluster
```

但不得修改知识图谱表。

---

# 65. 数据库新表的最小建议（仅在现有结构缺失时）

```text
duplicate_relations
-------------------
id
record_id
matched_record_id
entity_kind
relation_type
final_score
reason_code
evidence_json
detector_version
created_at
```

以及：

```text
duplicate_clusters
------------------
cluster_id
cluster_type
primary_record_id
created_at
updated_at
```

成员关系：

```text
duplicate_cluster_members
-------------------------
cluster_id
record_id
relation_type
```

这只是 fallback 方案。

若项目已有等价表：

> 禁止重复建表。

---

# 66. 不改变原始数据原则

duplicate governance 不应该覆写原始正文。

可以：

```text
标记
建立 relation
设置 cleaning status
设置 discard reason
```

不能：

```text
修改原始 JD 文本
修改原始 Evidence 文本
删除抓取原始数据
```

---

# 67. “删除”语义

如果现有 `exact_duplicate` 会在后续被过滤：

保持兼容。

但数据库中最好仍有可追溯 raw record。

本次不要另行修改 retention policy。

---

# 68. 与最终 Schema 的一致性

最终岗位知识图谱明确：

```text
evidences
```

只是摘要证据，并通过 `source_ref` 回溯原始材料。

因此本模块的职责仅限于：

```text
确保进入后续业务的来源记录没有被重复统计
确保转载/派生来源可以被识别
```

不得把 duplicate relation 塞入：

```text
evidences
```

数组。

---

# 69. 为什么本方案不修改技术热度逻辑

GitHub / StackOverflow / InfoQ 的 Evidence 去重后：

后续模块可能计算：

```text
独立来源数
趋势
热度
confidence
```

但这属于其它功能。

本次只输出：

```text
duplicate relation
independence cluster
```

由后续现有代码决定是否使用。

这样可以满足用户要求：

> 只修改重复/抄袭检测功能。

---

# 70. 验收标准

只有全部满足，才算完成。

## A. JD

- [ ] Hash exact 可用；
- [ ] URL exact 可用；
- [ ] source_job_key exact 可用；
- [ ] SimHash / MinHash 保留；
- [ ] 身份冲突保护存在；
- [ ] 不同公司高文本相似不会误判 exact；
- [ ] template signature 不再单独判 near duplicate；
- [ ] cross-source repost 可解释；
- [ ] content reuse 有片段级证据；
- [ ] `copy_chain` 不再无条件伪造方向。

## B. DB

- [ ] incremental 自动从 PostgreSQL 拉候选；
- [ ] `database_duplicate_candidates` 注入仍兼容；
- [ ] DB 异常不会打断治理；
- [ ] 不扫描全库；
- [ ] 索引存在。

## C. Evidence

- [ ] Generic article 可查重；
- [ ] InfoQ 可走 article policy；
- [ ] StackOverflow question ID 可 exact；
- [ ] GitHub repo URL 可 canonicalize；
- [ ] 已有 fork metadata 可识别 DERIVED_SOURCE；
- [ ] 不调用外部 API 补数据；
- [ ] 不修改抓取模块。

## D. Independence

- [ ] exact / repost / derived source 可进入同 independence cluster；
- [ ] template reuse 默认不降低独立性；
- [ ] independence 与 duplicate cluster 分开。

## E. Compatibility

- [ ] cleaning status 外部契约兼容；
- [ ] final graph schema 无变化；
- [ ] EvidenceSourceType 无变化；
- [ ] 前端/API 无不相关变化。

## F. Tests

- [ ] 本文档测试全部通过；
- [ ] 原有测试不回归；
- [ ] 测试不依赖外网；
- [ ] 测试不要求真实 embedding 模型。

---

# 71. 最终禁止清单

Codex 完成实现前最后再次确认：

**绝对不要：**

```text
修改爬虫
修改网站抓取逻辑
修改 InfoQ 爬取
修改 StackOverflow 采集
修改 GitHub API 调用
修改 JD 抓取
修改技能抽取
修改岗位抽取
修改图谱构建
修改 KNOWLEDGE_GRAPH_SCHEMA
修改 Evidence source_type 枚举
修改岗位热度算法
修改 emerging_metrics 逻辑
修改前端
修改简历
修改匹配
修改学习路径
```

---

# 72. 最终设计结论

本次改造的最终形态应是：

> **面向岗位知识图谱数据治理的双通路重复与跨源内容复用检测机制。**

其中：

```text
JD 通路
=
强身份去重
+
近重复岗位判定
+
跨平台转载识别
+
模板复用识别
+
片段级内容复用检测

Evidence 通路
=
来源对象去重
+
技术文章转载识别
+
StackOverflow 对象去重
+
GitHub 仓库/Fork 派生识别
+
跨来源内容复用检测

共享层
=
Normalization
+
URL Identity
+
Hash
+
SimHash
+
MinHash
+
Sentence Reuse
+
Optional Semantic Similarity
+
Candidate Retrieval
+
Source Independence
+
Duplicate / Independence / Template Clustering
```

最终只向项目其它模块暴露兼容的治理结果，不改变抓取、不改变图谱构建、不改变最终 Schema。

这次修改的核心不是“换一个更复杂的相似度算法”，而是把当前零散规则重构为：

```text
强证据优先
→
候选召回
→
多证据相似度
→
身份冲突保护
→
关系分类
→
来源独立性
→
增量治理 + 周期全局修复
```

同时严格区分：

```text
同一数据
同一岗位
跨平台转载
内容复用
模板复用
来源派生
```

从而既提高查重准确率，又避免把不同公司、不同岗位之间的模板/正文复用误删成重复数据。

---

# 73. Codex 最终交付要求

完成代码后，Codex 必须输出一份修改摘要，格式至少包括：

```text
1. 修改了哪些 duplicate detection 文件
2. 新增了哪些 duplicate detection 文件
3. 是否新增 DB migration
4. PostgreSQL candidate repository 如何接入主流程
5. JD exact / near / repost / reuse 的判定规则
6. Evidence article / StackOverflow / GitHub 的判定规则
7. Source Independence 如何聚类
8. 新增/修改的阈值配置
9. 新增测试列表
10. 原有测试结果
11. 确认未修改的禁止模块
12. git diff 范围检查结果
```

如果 Codex 发现实现本文档某项功能必须修改禁止模块：

```text
停止该项修改；
保留 duplicate detection 内部兼容实现；
在最终摘要中说明受限项；
严禁越界修改。
```
