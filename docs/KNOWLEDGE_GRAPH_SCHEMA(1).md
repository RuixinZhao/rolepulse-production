# 岗位知识图谱数据格式规范

## 1. 范围

一份岗位知识图谱描述一个标准岗位的完整画像：

- 岗位是什么：定义、核心职责、任职条件（经验、学历、行业）；
- 岗位要求哪些技能、每项技能要求达到什么等级；
- 技能之间存在哪些前置关系；
- 职责与技能如何对应；
- 每个关键结论由哪些证据支撑；
- 本版本相对上一版本发生了什么变化；
- 与哪些岗位相似或可迁移；
- （可选）新岗位发现指标。

本规范不包含：简历画像、学习路径计划、JD 原文全文。JD 与访谈等原始材料由数据接入模块存储，图谱内的证据通过 `source_ref` 回溯原文。

## 2. 格式约定

顶层结构如下：

```json
{
  "schema_version": "2.0",
  "graph_id": "backend_engineer_v1",
  "version_meta": {},
  "role": {},
  "responsibilities": [],
  "skills": [],
  "requirements": [],
  "prerequisites": [],
  "responsibility_skills": [],
  "related_roles": [],
  "evidences": [],
  "emerging_metrics": null
}
```

| 字段 | 类型 | 必填 | 含义 |
|---|---|---|---|
| `schema_version` | 字符串 | 是 | 本文件格式版本，不是岗位内容版本；当前固定为 `"2.0"` |
| `graph_id` | 字符串 | 是 | 本份图谱的唯一编号 |
| `version_meta` | 对象 | 是 | 岗位内容版本信息与变化摘要 |
| `role` | 对象 | 是 | 岗位节点；v2 仍仅允许单个岗位对象 |
| `responsibilities` | 数组 | 是 | 岗位职责节点列表 |
| `skills` | 数组 | 是 | 标准技能节点列表 |
| `requirements` | 数组 | 是 | 岗位要求技能的关系列表 |
| `prerequisites` | 数组 | 是 | 技能前置关系列表 |
| `responsibility_skills` | 数组 | 是 | 职责与技能的对应关系列表 |
| `related_roles` | 数组 | 是 | 相邻岗位关系列表 |
| `evidences` | 数组 | 是 | 摘要证据列表，被其他对象通过 `evidence_ids` 引用 |
| `emerging_metrics` | 对象或 `null` | 是 | 新岗位发现指标；成熟岗位填 `null` |

说明：

- `schema_version` 表示格式版本。字段发生不兼容变化时，必须提升格式版本。`1.0` 到 `2.0` 为不兼容升级。
- `graph_id` 中的 `_v{n}` 表示岗位内容版本，与 `schema_version` 无关。
- 节点通过各自对象上的 `type` 声明类型；边没有 `type` 字段，边类型由所在数组决定。
- v2 将 `role` 固定为单个对象。若未来支持多岗位，将改为数组并提升 `schema_version`，不保证向后兼容。
- 空的可选内容一律用空数组或 `null` 表示，不允许省略字段。

## 3. ID 命名规则

所有 ID 必须：

- 使用小写英文字母、数字和下划线；
- 在所属类型内保持唯一；
- 创建后保持稳定，不能因为显示名称变化而修改；
- 使用类型前缀，避免不同实体之间发生冲突。

| 实体 | 格式 | 示例 |
|---|---|---|
| 图谱 | `{role_name}_v{version}` | `backend_engineer_v1` |
| 岗位 | `role_{name}` | `role_backend_engineer` |
| 职责 | `resp_{name}` | `resp_api_development` |
| 技能 | `skill_{name}` | `skill_python` |
| 岗位要求 | `req_{role}_{skill}` | `req_backend_engineer_python` |
| 前置关系 | `pre_{from}_{to}` | `pre_python_fastapi` |
| 职责-技能 | `rs_{resp}_{skill}` | `rs_api_development_python` |
| 相邻岗位 | `rel_{from}_{to}` | `rel_backend_engineer_platform_engineer` |
| 证据 | `ev_{seq}` | `ev_000001` |

业务模块必须通过 ID 建立关联，不能通过中文名或显示名称建立关联。

## 4. 版本信息 `version_meta`

描述本份图谱的内容版本、状态和相对上一版本的变化。

```json
{
  "content_version": 2,
  "based_on": "backend_engineer_v1",
  "status": "published",
  "created_at": "2026-07-24",
  "effective_from": "2026-08-01",
  "change_summary": [
    {
      "change_type": "added",
      "target_skill_id": "skill_fastapi",
      "note": "近半年 JD 中 FastAPI 出现频率显著上升",
      "evidence_ids": ["ev_000001"]
    }
  ]
}
```

| 字段 | 类型 | 必填 | 约束 |
|---|---|---|---|
| `content_version` | 整数 | 是 | 岗位内容版本号，从 1 开始，与 `graph_id` 后缀一致 |
| `based_on` | 字符串或 `null` | 是 | 上一版本的 `graph_id`；首个版本填 `null` |
| `status` | 字符串 | 是 | 只能是 `draft` 或 `published` |
| `created_at` | 字符串 | 是 | ISO 日期，本版本创建时间 |
| `effective_from` | 字符串或 `null` | 是 | ISO 日期，本版本生效时间；未定填 `null` |
| `change_summary` | 数组 | 是 | 相对上一版本的变化列表；首个版本为空数组 |

`change_summary` 每条记录：

| 字段 | 类型 | 必填 | 约束 |
|---|---|---|---|
| `change_type` | 字符串 | 是 | 见下方枚举 |
| `target_skill_id` | 字符串 | 是 | 发生变化的技能 ID |
| `note` | 字符串 | 是 | 变化说明，不能为空 |
| `evidence_ids` | 字符串数组 | 是 | 支撑该变化判断的证据；可为空数组 |

`change_type` 枚举（与岗位能力演化页面的差分类型对应）：

| 取值 | 含义 |
|---|---|
| `added` | 新增能力 |
| `strengthened` | 重要性增强（等级或权重上调） |
| `weakened` | 重要性下降（等级或权重下调） |
| `removed` | 逐渐退出 |
| `renamed` | 名称变化，实质未变 |
| `migrated` | 技能迁移（被另一技能替代） |

## 5. 岗位节点 `role`

岗位节点表示一个标准岗位及其画像。

```json
{
  "id": "role_backend_engineer",
  "type": "role",
  "name": "后端工程师",
  "definition": "负责服务端应用与 API 的设计、开发和维护，保障系统的功能正确性、性能和稳定性。",
  "experience_years_min": 1,
  "experience_years_max": 3,
  "education_min": "bachelor",
  "industries": ["互联网", "金融科技"]
}
```

| 字段 | 类型 | 必填 | 约束 |
|---|---|---|---|
| `id` | 字符串 | 是 | 必须以 `role_` 开头 |
| `type` | 字符串 | 是 | 固定为 `role` |
| `name` | 字符串 | 是 | 用于展示的标准岗位名称，不能为空 |
| `definition` | 字符串 | 是 | 一段话岗位定义，不能为空 |
| `experience_years_min` | 整数或 `null` | 是 | 最低经验年限；不限填 `null` |
| `experience_years_max` | 整数或 `null` | 是 | 最高经验年限；不限填 `null`；不得小于最低年限 |
| `education_min` | 字符串或 `null` | 是 | 最低学历要求；不限填 `null` |
| `industries` | 字符串数组 | 是 | 主要应用行业；可为空数组 |

`education_min` 枚举：`none`、`associate`（大专）、`bachelor`（本科）、`master`（硕士）、`phd`（博士）。

一份图谱只允许存在一个岗位节点。

## 6. 职责 `responsibilities` 与职责-技能关联 `responsibility_skills`

职责节点表示岗位的一项核心工作内容。职责回答「这个岗位做什么」，技能回答「做这些事需要会什么」，两者通过 `responsibility_skills` 关联。

职责节点：

```json
{
  "id": "resp_api_development",
  "type": "responsibility",
  "name": "设计与实现后端 API",
  "description": "负责接口设计、开发、联调和文档维护，保证接口的正确性和可维护性。",
  "evidence_ids": ["ev_000001"]
}
```

| 字段 | 类型 | 必填 | 约束 |
|---|---|---|---|
| `id` | 字符串 | 是 | 必须以 `resp_` 开头，并且唯一 |
| `type` | 字符串 | 是 | 固定为 `responsibility` |
| `name` | 字符串 | 是 | 职责短句，不能为空 |
| `description` | 字符串 | 是 | 职责说明，不能为空 |
| `evidence_ids` | 字符串数组 | 是 | 支撑证据；可为空数组 |

职责-技能关联：

```json
{
  "id": "rs_api_development_python",
  "responsibility_id": "resp_api_development",
  "skill_id": "skill_python"
}
```

| 字段 | 类型 | 必填 | 约束 |
|---|---|---|---|
| `id` | 字符串 | 是 | 必须以 `rs_` 开头，并且唯一 |
| `responsibility_id` | 字符串 | 是 | 必须引用 `responsibilities` 中已存在的职责 |
| `skill_id` | 字符串 | 是 | 必须引用 `skills` 中已存在的技能 |

同一个职责和技能的组合只能出现一次。

## 7. 技能节点 `skills`

技能节点表示经过标准化的能力、知识、框架或工具。

```json
{
  "id": "skill_python",
  "type": "skill",
  "name": "Python",
  "aliases": ["Python3", "Python 开发"],
  "category": "programming_language"
}
```

| 字段 | 类型 | 必填 | 约束 |
|---|---|---|---|
| `id` | 字符串 | 是 | 必须以 `skill_` 开头，并且在图谱中唯一 |
| `type` | 字符串 | 是 | 固定为 `skill` |
| `name` | 字符串 | 是 | 标准技能名称，不能为空 |
| `aliases` | 字符串数组 | 是 | 技能在 JD 或简历中的常见别名；没有别名时使用空数组 `[]` |
| `category` | 字符串 | 是 | 必须是下方枚举之一 |

`category` 允许取值：

| 取值 | 含义 |
|---|---|
| `programming_language` | 编程语言 |
| `framework` | 框架或库 |
| `tool` | 工程工具、平台或中间件 |
| `foundation` | 基础理论或通用协议知识 |
| `domain` | 业务或领域能力 |
| `soft_skill` | 软技能或协作能力 |

技能出现规则：

- 允许存在「孤儿技能」：技能出现在 `skills` 中，但不出现在任何 `requirements` 中。这类技能通常只作为前置链中的中间节点，供学习路径使用。
- 被 `requirements`、`prerequisites` 或 `responsibility_skills` 引用的技能，必须已存在于 `skills` 中。
- 不建议保留既不被要求、也不参与任何关系的完全孤立技能；校验器可对此发出警告。

## 8. 岗位要求关系 `requirements`

岗位要求关系表示「某个岗位要求某项技能」。岗位要求本身不是技能节点的属性，因为同一技能在不同岗位中可能具有不同等级和重要性。

```json
{
  "id": "req_backend_engineer_python",
  "role_id": "role_backend_engineer",
  "skill_id": "skill_python",
  "required_level": 3,
  "requirement_type": "required",
  "weight": 1.0,
  "evidence_ids": ["ev_000001"]
}
```

| 字段 | 类型 | 必填 | 约束 |
|---|---|---|---|
| `id` | 字符串 | 是 | 必须以 `req_` 开头，并且唯一 |
| `role_id` | 字符串 | 是 | 必须引用顶层 `role.id` |
| `skill_id` | 字符串 | 是 | 必须引用 `skills` 中已存在的技能 |
| `required_level` | 整数 | 是 | 取值范围为 1 至 4 |
| `requirement_type` | 字符串 | 是 | 只能是 `required` 或 `optional` |
| `weight` | 小数 | 是 | 取值范围为 0 至 1，含边界 |
| `evidence_ids` | 字符串数组 | 是 | 支撑证据；可为空数组，但 `required` 类型为空时校验器应发出警告 |

同一个岗位和技能的组合只能出现一次。

### 8.1 技能等级

| 等级 | 名称 | 判断标准 |
|---:|---|---|
| 0 | 未发现 | 没有发现候选人掌握该技能的可靠证据；只用于简历画像，不用于岗位要求 |
| 1 | 了解 | 使用过，能够完成简单任务 |
| 2 | 独立应用 | 能够在项目中独立完成常规任务 |
| 3 | 熟练 | 能够处理复杂问题，并解释主要技术选择 |
| 4 | 专家 | 能够设计和优化系统，并指导他人 |

### 8.2 必需性

- `required`：缺少该技能会显著妨碍岗位核心工作的开展。
- `optional`：具备该技能可以提高工作效果，但不是进入岗位的硬性条件。

### 8.3 权重

`weight` 表示技能对岗位的重要程度，不表示掌握深度。

例如：

- Python 要求 L3、权重 1.0：要求掌握较深，并且对岗位非常重要。
- Docker 要求 L1、权重 0.45：只要求基本了解，对岗位的重要程度较低。

合法范围是 `[0, 1]`。`weight < 0.40` 合法，表示次要或加分项能力。

建议标注区间（供人工标注参考，不是硬校验）：

| 区间 | 含义 |
|---|---|
| `0.80` 至 `1.00` | 核心能力 |
| `0.60` 至小于 `0.80` | 重要能力 |
| `0.40` 至小于 `0.60` | 辅助能力 |
| `0` 至小于 `0.40` | 次要 / 加分项 |

## 9. 技能前置关系 `prerequisites`

技能前置关系表示「掌握目标技能前，应先具备某项基础技能」。

```json
{
  "id": "pre_python_fastapi",
  "from_skill_id": "skill_python",
  "to_skill_id": "skill_fastapi",
  "evidence_ids": []
}
```

它表达：

```text
Python 是 FastAPI 的前置技能
Python -> FastAPI
```

| 字段 | 类型 | 必填 | 约束 |
|---|---|---|---|
| `id` | 字符串 | 是 | 必须以 `pre_` 开头，并且唯一 |
| `from_skill_id` | 字符串 | 是 | 前置技能，必须引用已存在的技能 |
| `to_skill_id` | 字符串 | 是 | 目标技能，必须引用已存在的技能 |
| `evidence_ids` | 字符串数组 | 是 | 支撑证据；前置关系多为专家知识，允许为空数组 |

前置关系必须满足：

- 起点和终点不能是同一个技能；
- 相同方向的关系不能重复；
- 不允许形成环，例如 `A -> B -> A`；
- 关系方向固定为「基础技能指向目标技能」。

## 10. 相邻岗位关系 `related_roles`

相邻岗位关系描述本岗位与其他岗位的相似或迁移关系，用于相似岗位对比和职业迁移建议。

```json
{
  "id": "rel_backend_engineer_platform_engineer",
  "from_role_id": "role_backend_engineer",
  "to_role_id": "role_platform_engineer",
  "relation_type": "similar_to",
  "similarity": 0.72,
  "note": "技能栈高度重叠，可作为职业迁移方向。",
  "evidence_ids": []
}
```

| 字段 | 类型 | 必填 | 约束 |
|---|---|---|---|
| `id` | 字符串 | 是 | 必须以 `rel_` 开头，并且唯一 |
| `from_role_id` | 字符串 | 是 | 必须等于顶层 `role.id` |
| `to_role_id` | 字符串 | 是 | 目标岗位的全局 ID；允许引用本文件之外的岗位 |
| `relation_type` | 字符串 | 是 | 见下方枚举 |
| `similarity` | 小数或 `null` | 是 | 相似度，取值 0 至 1；不适用时填 `null` |
| `note` | 字符串 | 是 | 关系说明；可为空字符串 |
| `evidence_ids` | 字符串数组 | 是 | 支撑证据；可为空数组 |

`relation_type` 枚举：

| 取值 | 含义 | 方向语义 |
|---|---|---|
| `similar_to` | 相似岗位 | 无方向偏好，但仍按 from/to 记录 |
| `transition_to` | 可迁移方向 | 本岗位从业者可迁移到目标岗位 |
| `evolved_from` | 演化来源 | 本岗位由目标岗位演化而来 |

同一组 `from_role_id`、`to_role_id`、`relation_type` 只能出现一次。`to_role_id` 是唯一允许指向文件外部的引用，校验器不要求其存在于本文件，但必须符合 `role_` 前缀规则。

## 11. 证据 `evidences`

证据采用摘要形式：只保存来源定位信息和短摘录，不保存 JD 或访谈原文。原文由数据接入模块存储，通过 `source_ref` 回溯。

```json
{
  "id": "ev_000001",
  "source_type": "jd",
  "source_ref": "jd_2026_001873",
  "company": "某云服务企业",
  "observed_at": "2026-06-30",
  "stance": "support",
  "excerpt": "熟练掌握 Python，具备 FastAPI 或 Flask 项目经验，能独立完成后端接口开发。",
  "confidence": 0.9
}
```

| 字段 | 类型 | 必填 | 约束 |
|---|---|---|---|
| `id` | 字符串 | 是 | 必须以 `ev_` 开头，并且唯一 |
| `source_type` | 字符串 | 是 | 只能是 `jd`、`report`、`interview`、`other` |
| `source_ref` | 字符串 | 是 | 外部来源 ID 或 URL，用于回溯原文，不能为空 |
| `company` | 字符串或 `null` | 是 | 来源企业；无法归属时填 `null`；用于独立性统计 |
| `observed_at` | 字符串 | 是 | ISO 日期，证据的发布或采集时间 |
| `stance` | 字符串 | 是 | 只能是 `support`（支持）或 `oppose`（反对） |
| `excerpt` | 字符串 | 是 | 原文短摘录，不超过 200 字，不能为空 |
| `confidence` | 小数 | 是 | 证据可信度，取值 0 至 1 |

约束：

- `excerpt` 只允许与结论直接相关的片段，禁止整段复制 JD 原文，禁止包含候选人或个人隐私信息；
- 证据本身不声明支撑对象；由 `requirements`、`responsibilities` 等对象通过 `evidence_ids` 反向引用；
- 同一条证据可以被多个对象引用；
- 未被任何对象引用的证据，校验器应发出警告。

## 12. 新岗位发现指标 `emerging_metrics`

仅对处于涌现或成长阶段的岗位填写；成熟岗位填 `null`。字段与新岗位发现雷达页面的岗位卡片对应。

```json
{
  "first_seen_at": "2025-11-01",
  "growth_rate": 0.42,
  "independent_company_count": 12,
  "independent_source_count": 5,
  "valid_jd_count": 87,
  "novelty": 0.66,
  "stage": "emerging",
  "confidence": 0.81
}
```

| 字段 | 类型 | 必填 | 约束 |
|---|---|---|---|
| `first_seen_at` | 字符串 | 是 | ISO 日期，岗位首次被观测到的时间 |
| `growth_rate` | 小数 | 是 | 观测窗口内的增长速度，允许为负 |
| `independent_company_count` | 整数 | 是 | 独立企业数，大于等于 0 |
| `independent_source_count` | 整数 | 是 | 独立数据来源数，大于等于 0 |
| `valid_jd_count` | 整数 | 是 | 有效 JD 数量，大于等于 0 |
| `novelty` | 小数 | 是 | 岗位新颖度，取值 0 至 1 |
| `stage` | 字符串 | 是 | 只能是 `emerging`、`growing`、`mature`、`declining` |
| `confidence` | 小数 | 是 | 「这是一个真实新岗位」的置信度，取值 0 至 1 |

## 13. 校验规则汇总

硬性错误（校验失败）：

- 所有 ID 符合对应前缀规则，且在所属类型内唯一；
- `requirements.role_id`、`related_roles.from_role_id` 必须等于顶层 `role.id`；
- 所有 `skill_id`、`from_skill_id`、`to_skill_id`、`responsibility_id` 必须引用本文件内已存在的对象；
- 所有 `evidence_ids` 中的 ID 必须存在于 `evidences`；
- `prerequisites` 不允许自环、重复边和环路；
- 岗位+技能、职责+技能、from+to+relation_type 组合各自唯一；
- 枚举字段取值必须在本规范定义的枚举范围内；
- 数值字段必须落在规定区间内。

警告（校验通过但应人工复核）：

- `requirement_type` 为 `required` 的要求没有任何证据；
- 存在完全孤立技能（不被任何要求、前置或职责引用）；
- 存在未被引用的证据；
- 职责没有关联任何技能；
- `emerging_metrics.stage` 为 `emerging` 或 `growing` 但 `version_meta.status` 已是 `published`。

## 14. 完整示例

以下示例只展示少量节点，用于说明完整结构。正式图谱可以包含更多内容，但必须遵守相同格式。

```json
{
  "schema_version": "2.0",
  "graph_id": "backend_engineer_v1",
  "version_meta": {
    "content_version": 1,
    "based_on": null,
    "status": "published",
    "created_at": "2026-07-24",
    "effective_from": "2026-07-24",
    "change_summary": []
  },
  "role": {
    "id": "role_backend_engineer",
    "type": "role",
    "name": "后端工程师",
    "definition": "负责服务端应用与 API 的设计、开发和维护，保障系统的功能正确性、性能和稳定性。",
    "experience_years_min": 1,
    "experience_years_max": 3,
    "education_min": "bachelor",
    "industries": ["互联网", "金融科技"]
  },
  "responsibilities": [
    {
      "id": "resp_api_development",
      "type": "responsibility",
      "name": "设计与实现后端 API",
      "description": "负责接口设计、开发、联调和文档维护，保证接口的正确性和可维护性。",
      "evidence_ids": ["ev_000001"]
    },
    {
      "id": "resp_service_maintenance",
      "type": "responsibility",
      "name": "保障线上服务稳定运行",
      "description": "负责服务监控、问题定位和性能优化，处理线上故障。",
      "evidence_ids": ["ev_000002"]
    }
  ],
  "skills": [
    {
      "id": "skill_python",
      "type": "skill",
      "name": "Python",
      "aliases": ["Python3", "Python 开发"],
      "category": "programming_language"
    },
    {
      "id": "skill_http",
      "type": "skill",
      "name": "HTTP 基础",
      "aliases": ["HTTP", "Web 协议"],
      "category": "foundation"
    },
    {
      "id": "skill_fastapi",
      "type": "skill",
      "name": "FastAPI",
      "aliases": [],
      "category": "framework"
    }
  ],
  "requirements": [
    {
      "id": "req_backend_engineer_python",
      "role_id": "role_backend_engineer",
      "skill_id": "skill_python",
      "required_level": 3,
      "requirement_type": "required",
      "weight": 1.0,
      "evidence_ids": ["ev_000001"]
    },
    {
      "id": "req_backend_engineer_http",
      "role_id": "role_backend_engineer",
      "skill_id": "skill_http",
      "required_level": 2,
      "requirement_type": "required",
      "weight": 0.8,
      "evidence_ids": ["ev_000002"]
    },
    {
      "id": "req_backend_engineer_fastapi",
      "role_id": "role_backend_engineer",
      "skill_id": "skill_fastapi",
      "required_level": 2,
      "requirement_type": "required",
      "weight": 0.85,
      "evidence_ids": ["ev_000001"]
    }
  ],
  "prerequisites": [
    {
      "id": "pre_python_fastapi",
      "from_skill_id": "skill_python",
      "to_skill_id": "skill_fastapi",
      "evidence_ids": []
    },
    {
      "id": "pre_http_fastapi",
      "from_skill_id": "skill_http",
      "to_skill_id": "skill_fastapi",
      "evidence_ids": []
    }
  ],
  "responsibility_skills": [
    {
      "id": "rs_api_development_python",
      "responsibility_id": "resp_api_development",
      "skill_id": "skill_python"
    },
    {
      "id": "rs_api_development_fastapi",
      "responsibility_id": "resp_api_development",
      "skill_id": "skill_fastapi"
    },
    {
      "id": "rs_service_maintenance_http",
      "responsibility_id": "resp_service_maintenance",
      "skill_id": "skill_http"
    }
  ],
  "related_roles": [
    {
      "id": "rel_backend_engineer_platform_engineer",
      "from_role_id": "role_backend_engineer",
      "to_role_id": "role_platform_engineer",
      "relation_type": "similar_to",
      "similarity": 0.72,
      "note": "技能栈高度重叠，可作为职业迁移方向。",
      "evidence_ids": []
    }
  ],
  "evidences": [
    {
      "id": "ev_000001",
      "source_type": "jd",
      "source_ref": "jd_2026_001873",
      "company": "某云服务企业",
      "observed_at": "2026-06-30",
      "stance": "support",
      "excerpt": "熟练掌握 Python，具备 FastAPI 或 Flask 项目经验，能独立完成后端接口开发。",
      "confidence": 0.9
    },
    {
      "id": "ev_000002",
      "source_type": "jd",
      "source_ref": "jd_2026_002041",
      "company": "某电商平台",
      "observed_at": "2026-07-05",
      "stance": "support",
      "excerpt": "理解 HTTP 协议与 RESTful 规范，能够定位接口性能问题。",
      "confidence": 0.85
    }
  ],
  "emerging_metrics": null
}
```

## 15. TypeScript 类型（参考）

以下类型与本文档 `schema_version: "2.0"` 对齐，可供前后端共享或生成校验逻辑。

```ts
export type SchemaVersion = "2.0";

export type SkillCategory =
  | "programming_language"
  | "framework"
  | "tool"
  | "foundation"
  | "domain"
  | "soft_skill";

export type RequirementType = "required" | "optional";

/** 岗位要求等级：1–4；0 仅用于简历画像，不得出现在 requirements 中 */
export type SkillLevel = 1 | 2 | 3 | 4;

export type EducationLevel = "none" | "associate" | "bachelor" | "master" | "phd";

export type GraphStatus = "draft" | "published";

export type ChangeType =
  | "added"
  | "strengthened"
  | "weakened"
  | "removed"
  | "renamed"
  | "migrated";

export type RoleRelationType = "similar_to" | "transition_to" | "evolved_from";

export type EvidenceSourceType = "jd" | "report" | "interview" | "other";

export type EvidenceStance = "support" | "oppose";

export type RoleStage = "emerging" | "growing" | "mature" | "declining";

export interface ChangeRecord {
  change_type: ChangeType;
  target_skill_id: string;
  note: string;
  evidence_ids: string[];
}

export interface VersionMeta {
  content_version: number;
  based_on: string | null;
  status: GraphStatus;
  created_at: string;
  effective_from: string | null;
  change_summary: ChangeRecord[];
}

export interface RoleNode {
  id: string; // role_*
  type: "role";
  name: string;
  definition: string;
  experience_years_min: number | null;
  experience_years_max: number | null;
  education_min: EducationLevel | null;
  industries: string[];
}

export interface ResponsibilityNode {
  id: string; // resp_*
  type: "responsibility";
  name: string;
  description: string;
  evidence_ids: string[];
}

export interface SkillNode {
  id: string; // skill_*
  type: "skill";
  name: string;
  aliases: string[];
  category: SkillCategory;
}

export interface RequirementEdge {
  id: string; // req_*
  role_id: string;
  skill_id: string;
  required_level: SkillLevel;
  requirement_type: RequirementType;
  weight: number; // 0..1
  evidence_ids: string[];
}

export interface PrerequisiteEdge {
  id: string; // pre_*
  from_skill_id: string;
  to_skill_id: string;
  evidence_ids: string[];
}

export interface ResponsibilitySkillEdge {
  id: string; // rs_*
  responsibility_id: string;
  skill_id: string;
}

export interface RelatedRoleEdge {
  id: string; // rel_*
  from_role_id: string;
  to_role_id: string; // 允许引用本文件之外的岗位
  relation_type: RoleRelationType;
  similarity: number | null; // 0..1
  note: string;
  evidence_ids: string[];
}

export interface EvidenceRecord {
  id: string; // ev_*
  source_type: EvidenceSourceType;
  source_ref: string;
  company: string | null;
  observed_at: string;
  stance: EvidenceStance;
  excerpt: string; // ≤200 字
  confidence: number; // 0..1
}

export interface EmergingMetrics {
  first_seen_at: string;
  growth_rate: number;
  independent_company_count: number;
  independent_source_count: number;
  valid_jd_count: number;
  novelty: number; // 0..1
  stage: RoleStage;
  confidence: number; // 0..1
}

export interface JobKnowledgeGraph {
  schema_version: SchemaVersion;
  graph_id: string;
  version_meta: VersionMeta;
  role: RoleNode;
  responsibilities: ResponsibilityNode[];
  skills: SkillNode[];
  requirements: RequirementEdge[];
  prerequisites: PrerequisiteEdge[];
  responsibility_skills: ResponsibilitySkillEdge[];
  related_roles: RelatedRoleEdge[];
  evidences: EvidenceRecord[];
  emerging_metrics: EmergingMetrics | null;
}
```
