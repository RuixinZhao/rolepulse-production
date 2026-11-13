# JobGraph-KG RAG 数据库设计

本文档说明新增的统一 RAG 知识库持久化设计，对应
[backend/migrations/postgresql/005_init_rag_schema.sql](../backend/migrations/postgresql/005_init_rag_schema.sql)。

## 1. 设计边界

本次只设计 RAG 存储层，不修改现有功能模块。

- 物理库：继续使用现有 `jobgraph_kg` PostgreSQL 数据库。
- 逻辑分区：新增独立 `rag` schema。
- 业务表：不修改 `core.*`、`ops.*` 表、字段、约束和语义。
- 外键边界：`rag.*` 不对业务表建立数据库外键，只通过 `source_ref`、`source_locator` 做逻辑回溯。
- 可重建性：RAG 是派生检索层，可单独删除和重建，不影响业务源数据。

## 2. 当前数据库能力

只读检查结果：

- PostgreSQL：`16.14`
- Docker PostgreSQL 服务：`jobgraph-postgres`
- Docker 镜像：`postgres:16`
- `pgvector`：当前不可用，`pg_available_extensions` 中未发现 `vector`

因此本设计采用同库 `rag` schema，并在第一版用
`DOUBLE PRECISION[]` 保存 embedding。这样满足“同一物理库、逻辑分区”的要求，同时避免替换现有 PostgreSQL 镜像。后续如切换到支持 pgvector 的镜像，可新增只影响 `rag.*` 的升级迁移，把 embedding 列迁移为 `vector(n)` 或新增向量列。

## 3. RAG Schema

新增对象全部位于：

```text
rag
```

第一版表：

```text
rag.settings
rag.documents
rag.chunks
rag.source_state
rag.index_jobs
rag.query_audit
```

第一版视图：

```text
rag.v_retrieval_catalog
rag.v_health_summary
```

## 4. 知识来源分类

`rag.documents.knowledge_type` 第一版固定为：

```text
authoritative_standard
internal_policy
jd
technical_evidence
reference
```

可信等级 `trust_level` 固定为：

```text
authoritative
governed
reference
unverified
```

默认 Grounding 不允许使用 `unverified`。如果文档不应参与检索，可以保留 provenance，同时设置：

```text
retrieval_eligible = false
```

## 5. 核心表

### 5.1 rag.documents

表示一份完整 RAG 来源文档，例如一条治理后的 JD、一条业务 Evidence、一份内部 Schema 文档或一份官方标准。

关键字段：

| 字段 | 说明 |
| --- | --- |
| `id` | RAG 文档 UUID |
| `source_ref` | 回溯业务源的稳定逻辑 ID，如 JD ID、Evidence ID、文件逻辑 ID |
| `source_locator` | 可选定位信息，如文件路径、章节、业务对象位置 |
| `knowledge_type` | 知识来源类型 |
| `trust_level` | 可信等级 |
| `document_status` | active、superseded、inactive、draft、parse_failed |
| `retrieval_eligible` | 是否允许进入默认检索 |
| `source_version` | 来源版本 |
| `published_at` / `observed_at` | 发布时间与系统观测时间，二者不混用 |
| `effective_from` / `effective_to` | 规范类知识有效期 |
| `duplicate_cluster_id` | 重复簇 ID，用于检索折叠 |
| `independence_cluster_id` | 独立来源簇 ID，用于来源独立性折叠 |
| `metadata` | 来源特有的少量结构化信息 |

`rag.documents` 不复制完整业务对象 JSON。原始事实仍以业务库为准。

### 5.2 rag.chunks

表示真正参与检索的最小语义块。

关键字段：

| 字段 | 说明 |
| --- | --- |
| `document_id` | 指向 `rag.documents` |
| `chunk_index` | 文档内稳定序号 |
| `section_type` | source-aware chunk 类型，如 title、responsibility、requirement、policy_rule |
| `content` | 返回给 LLM 的治理后原文片段 |
| `retrieval_text` | 用于 embedding/关键字检索的上下文增强文本 |
| `content_hash` | chunk 内容 hash，支持幂等索引 |
| `keywords` | 轻量关键词，支撑技术名、缩写和精确词召回 |
| `embedding` | 第一版用 `DOUBLE PRECISION[]` 保存 |
| `embedding_dim` | embedding 维度，写入时校验数组长度 |
| `embedding_model` / `embedding_version` | embedding 空间版本，检索时不能混用 |
| `embedding_status` | pending、ready、failed、skipped |

当前没有 pgvector，因此没有创建向量索引；第一版可做小规模 exact scan 或只落库等待服务层接入。关键词和全文检索使用 `keywords` GIN 与 `search_vector` GIN。

### 5.3 rag.source_state

记录 RAG 索引同步进度，避免给业务表添加 `rag_indexed` 字段。

建议 source name：

```text
business_jd
business_technical_evidence
internal_policy_files
authoritative_standard_files
```

### 5.4 rag.index_jobs

记录 RAG 索引任务审计信息，包括初次索引、增量索引、重建和失效处理。

### 5.5 rag.query_audit

记录检索审计，不保存原始 Query 和大段原文。

关键字段包括：

```text
query_hash
query_profile
requested_filters
retrieved_document_ids
retrieved_chunk_ids
used_source_refs
retrieval_scores
independent_source_count
answerability_status
validation_status
warnings
```

## 6. Query Profile

第一版支持：

```text
schema_policy
official_definition
market_demand
technical_trend
evidence_lookup
general_grounding
```

语义：

| Profile | 优先来源 |
| --- | --- |
| `schema_policy` | `internal_policy` + `authoritative` |
| `official_definition` | `authoritative_standard`，其次 `internal_policy` |
| `market_demand` | `jd`，可辅以 `technical_evidence` |
| `technical_trend` | `technical_evidence`，可辅以 `jd` |
| `evidence_lookup` | 按 filter 指定的 JD / Evidence / 标准 |
| `general_grounding` | `authoritative` + `governed`，排除 `unverified` |

## 7. 检索折叠与可回答性

服务层应按以下顺序处理：

```text
profile routing
metadata/time filter
keyword/vector candidates
hybrid fusion
trust filter
version filter
duplicate_cluster_id collapse
independence_cluster_id collapse
answerability gate
query audit
```

若独立来源不足、只命中低可信来源或证据过期，返回 `partial` 或 `insufficient`，不输出强结论。

## 8. 读取现有业务数据的映射

RAG 只读业务结果：

| RAG 来源 | 建议只读业务对象 |
| --- | --- |
| `jd` | `core.normalized_jds` 中 `cleaning_status='valid'` 且治理后的 JD |
| `technical_evidence` | `core.evidence_items` 或后续治理后的技术证据 |
| `internal_policy` | `docs/KNOWLEDGE_GRAPH_SCHEMA.md`、API/治理规范等项目内权威文档 |
| `authoritative_standard` | 后续放入受控 `resources/rag_sources/` 的官方标准文件 |
| `reference` | 未来一般参考资料，默认不参与 Grounding |

RAG 不写回：

```text
core.normalized_jds
core.evidence_items
core.duplicate_clusters
core.evidence_clusters
core.knowledge_graph_snapshots
```

## 9. 后续实现建议

本次只交付数据库设计。后续接服务时建议新增：

```text
backend/app/services/rag/
```

并按以下边界实现：

- `RagRepository`：只读写 `rag.*`
- `RagSourceRepository`：只读业务表
- `EmbeddingProvider`：先提供 Fake provider，真实 provider 通过配置切换
- `Indexer`：支持 content hash 幂等、增量、重建、失效
- `RetrievalService`：统一入口，不允许 Agent 直接生成 SQL 查询 RAG 表

## 10. 验收边界

- 新增 RAG schema 独立存在。
- 没有业务表 FK 指向 RAG，也没有 RAG FK 指向业务表。
- 删除 `rag` schema 不影响 `core`/`ops`。
- 不修改现有 Docker PostgreSQL 服务、volume、端口和镜像。
- 不修改现有前端、采集、去重、图谱、岗位演化、匹配、学习路径功能。
