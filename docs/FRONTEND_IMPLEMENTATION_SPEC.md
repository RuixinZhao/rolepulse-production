# jobgraph-kg 前端实现规范

> 目标读者：OpenAI Codex、前端开发工程师、测试工程师  
> 文档类型：可直接执行的工程规格  
> 推荐文件名：`docs/FRONTEND_IMPLEMENTATION_SPEC.md`

---

## 0. 执行摘要

jobgraph-kg 不是普通的招聘平台，也不是只展示节点和连线的知识图谱系统。它是一套围绕“岗位变化发现、变化证据验证、人岗差距诊断、职业成长决策”构建的前端工作台。

前端需要完成以下业务闭环：

```text
多源数据接入
→ 数据清洗与去重
→ 新岗位发现
→ 既有岗位能力更新
→ 时序证据图谱
→ 简历解析
→ 人岗匹配
→ 能力差距诊断
→ 学习路径规划
→ 人工审核与持续演化
```

### 0.1 核心卖点

1. **不是生成结论，而是验证结论**：岗位、技能和变化必须绑定原始证据。
2. **不是静态图谱，而是时序图谱**：用户能够查看岗位在不同版本和时间窗口下的能力变化。
3. **不是发现新名称，而是发现真正的新岗位**：通过职责、技能组合、增长率、来源独立性等指标判断。
4. **不是只给匹配分数，而是提供行动路径**：把能力差距转换成阶段化学习路线和匹配度提升模拟。

---

## 1. 用户角色

### 1.1 普通求职者

- 上传 PDF、DOC、DOCX 简历；
- 查看结构化简历和技能证据；
- 选择目标岗位与岗位版本；
- 查看多维匹配度；
- 查看缺失技能、证据不足技能和高风险必备项；
- 生成学习路径；
- 模拟学习某项技能后的匹配度变化；
- 查看相邻岗位和职业迁移方向。

### 1.2 企业 HR

- 上传和分析企业 JD；
- 查看岗位能力画像；
- 查看新岗位趋势和岗位技能变化；
- 执行候选人与岗位匹配；
- 查看候选人排序和差距解释；
- 导出岗位或人才分析报告。

### 1.3 行业专家

- 审核新岗位候选；
- 修改岗位名称、职责和定义；
- 审核技能新增、删除和修改；
- 调整岗位技能权重；
- 查看支持、反对和冲突证据；
- 发布岗位新版本。

### 1.4 管理员 / 数据工程人员

- 配置数据源；
- 查看数据采集与清洗任务；
- 管理 JD 重复检测；
- 管理技能词典、模型和提示词版本；
- 查看评测、日志、接口和任务状态；
- 管理用户与权限。

---

## 2. 前端技术栈

| 分类 | 技术 |
|---|---|
| 框架 | Vue 3 |
| 语言 | TypeScript |
| 构建 | Vite |
| 路由 | Vue Router |
| 状态管理 | Pinia |
| UI | Element Plus |
| 请求 | Axios |
| 图表 | ECharts 5 |
| 图谱 | AntV G6，MVP 可先用 ECharts Graph |
| DAG | AntV X6，MVP 可先用 ECharts/SVG |
| PDF | PDF.js |
| 工具 | VueUse、dayjs、lodash-es |
| 单元测试 | Vitest、Vue Test Utils |
| E2E | Playwright |
| Mock | MSW 或本地 Mock Server |
| 包管理 | pnpm |

---

## 3. 路由与页面

```text
/
├── /login                         公共产品主页 / 角色登录入口
├── /dashboard                     系统总览
├── /data                          数据中心
│   ├── /data/ingestion            数据接入 · 手动导入
│   ├── /data/llm-update           数据接入 · 自动采集
│   ├── /data/tasks                批次与任务
│   └── /data/provenance           历史批次治理（专家管理员）
├── /emerging-roles                新岗位发现雷达
├── /jobs/:jobId                   岗位详情与证据审计
├── /evolution                     岗位能力演化
├── /graph                         全景岗位能力图谱
├── /resumes                       简历解析工作台
├── /matching                      人岗匹配诊断
├── /career-path                   职业成长模拟器
├── /reviews                       人工审核中心
├── /evaluation                    系统评测中心
└── /system                        系统状态与运维
```

`/login` 首屏用于呈现平台定位、知识图谱规模、证据可信度和核心能力，只提供一个明确的登录入口；登录窗口只区分个人账号和机构账号。机构账号的企业 HR 或唯一专家管理员身份由后端账号自动识别，前端不提供角色自选。

匿名主页首次进入时使用与三维星云图谱一致的全视口开屏：岗位、职责、技能与证据节点通过远、中、近三层球面投影形成高密度空间图谱，关系曲线、能量流、轨道和粒子围绕品牌核心运行，再通过青白脉冲过渡到浅色主页。桌面、平板和手机必须采用分级节点与关系预算；鼠标移动只控制景深视差，点击、滚轮、触摸、Enter / Space / Escape 可主动退出，并支持自动退出和 `prefers-reduced-motion`。保留稳定的 `opening-graph-splash`、`opening-graph` 测试标识；`/login?mode=login` 登录深链不播放开屏，`/login?preview=opening` 用于固定视觉预览。

### 3.1 导航结构

```text
业务总览
└── 系统总览

岗位洞察
├── 新岗位雷达
├── 岗位能力演化
└── 全景能力图谱

数据治理
├── 数据中心
│   ├── 数据总览
│   ├── 数据接入
│   └── 批次与任务
└── 图谱治理

人才诊断
├── 简历解析
├── 人岗匹配
└── 成长路径

管理中心
├── 专家审核
├── 评测中心
└── 系统状态
```

---

## 4. 推荐目录结构

```text
frontend/
├── public/
│   ├── favicon.ico
│   └── demo-data/
├── src/
│   ├── api/
│   │   ├── client.ts
│   │   ├── dashboard.ts
│   │   ├── ingestion.ts
│   │   ├── jobs.ts
│   │   ├── emergingRoles.ts
│   │   ├── graph.ts
│   │   ├── evolution.ts
│   │   ├── resumes.ts
│   │   ├── matching.ts
│   │   ├── pathPlans.ts
│   │   ├── reviews.ts
│   │   ├── evaluation.ts
│   │   ├── tasks.ts
│   │   └── system.ts
│   ├── assets/
│   │   ├── icons/
│   │   ├── images/
│   │   └── styles/
│   │       ├── variables.scss
│   │       ├── reset.scss
│   │       ├── global.scss
│   │       └── animations.scss
│   ├── components/
│   │   ├── base/
│   │   ├── charts/
│   │   ├── graph/
│   │   ├── evidence/
│   │   ├── resume/
│   │   ├── matching/
│   │   ├── tasks/
│   │   └── reviews/
│   ├── composables/
│   │   ├── useAsyncTask.ts
│   │   ├── useSSE.ts
│   │   ├── useFileUpload.ts
│   │   ├── usePagination.ts
│   │   └── useGraph.ts
│   ├── layouts/
│   │   ├── MainLayout.vue
│   │   └── FullscreenLayout.vue
│   ├── mocks/
│   ├── router/
│   │   ├── index.ts
│   │   └── guards.ts
│   ├── stores/
│   │   ├── app.ts
│   │   ├── dashboard.ts
│   │   ├── ingestion.ts
│   │   ├── emergingRole.ts
│   │   ├── job.ts
│   │   ├── evolution.ts
│   │   ├── graph.ts
│   │   ├── resume.ts
│   │   ├── matching.ts
│   │   ├── pathPlan.ts
│   │   ├── review.ts
│   │   ├── task.ts
│   │   └── system.ts
│   ├── types/
│   │   ├── api.ts
│   │   ├── job.ts
│   │   ├── graph.ts
│   │   ├── evidence.ts
│   │   ├── resume.ts
│   │   ├── matching.ts
│   │   └── task.ts
│   ├── utils/
│   ├── views/
│   │   ├── dashboard/
│   │   ├── ingestion/
│   │   ├── emerging-roles/
│   │   ├── jobs/
│   │   ├── evolution/
│   │   ├── graph/
│   │   ├── resumes/
│   │   ├── matching/
│   │   ├── career-path/
│   │   ├── reviews/
│   │   ├── evaluation/
│   │   └── system/
│   ├── workers/
│   │   └── graph.worker.ts
│   ├── App.vue
│   └── main.ts
├── tests/
│   ├── unit/
│   └── e2e/
├── .env.development
├── .env.production
├── package.json
├── tsconfig.json
└── vite.config.ts
```

---

## 5. 设计系统

### 5.1 色彩变量

```scss
:root {
  --color-bg: #f4f7fb;
  --color-panel: #ffffff;
  --color-primary: #006cff;
  --color-cyan: #00b9ef;
  --color-accent: #7357ff;
  --color-success: #16b364;
  --color-warning: #f79009;
  --color-danger: #f04438;
  --color-text-primary: #172b4d;
  --color-text-secondary: #667085;
  --color-border: #e6eaf2;
}
```

### 5.2 状态语义

| 状态 | 颜色 | 图形 |
|---|---|---|
| 新增 | 绿色 | `+` |
| 增强 | 青色 | `↑` |
| 弱化 | 橙色 | `↓` |
| 删除 | 红色 | `-` |
| 重命名 | 紫色 | `≈` |
| 已掌握 | 绿色外圈 | 勾选 |
| 缺失 | 橙色 | 空心警告 |
| 必备缺失 | 红色 | 高风险 |
| 低置信度 | 黄色虚线 | 警告盾牌 |

### 5.3 视觉原则

- 图谱和驾驶舱可使用轻度发光和玻璃卡片；
- 表单、表格和审核页以可读性优先；
- 所有文字必须满足浅色背景对比度；
- 动画 150–300ms，禁止持续强闪烁；
- 支持 `prefers-reduced-motion`；
- 1440×900 为主要设计基准，同时适配 1280×720 和 1920×1080。

---

## 6. 公共组件

### 6.1 基础组件

```text
BaseButton
BaseInput
BaseSelect
BaseDialog
BaseDrawer
BaseTable
BaseTag
BaseTooltip
BasePagination
BaseSkeleton
BaseEmpty
BaseError
BaseUploader
```

### 6.2 业务组件

```text
MetricCard
JobCard
EmergingRoleCard
SkillChip
ConfidenceBadge
ReviewStatusTag
EvidenceCard
EvidenceDrawer
SourceBadge
EvolutionDiffTag
CleaningFunnelChart
DuplicateCompareDialog
GraphCanvas
GraphToolbar
GraphNodeDetail
MatchGauge
AbilityRadarChart
ResumeSkillEditor
LearningPathDAG
TaskProgressDrawer
```

### 6.3 异步状态组件

每个异步模块必须支持：

```text
loading
success
empty
error
```

---

## 7. 页面规格

# 7.1 系统总览 `/dashboard`

## 目标

十秒内向用户说明系统规模、趋势、可信度和运行状态。

## 页面布局

```text
顶部：系统名称 / 全局搜索 / 更新时间 / 服务状态 / 用户入口

第一行：
JD 总数 / 有效 JD / 岗位数 / 技能数 / 新岗位数 / 待审核数

第二行：
新岗位涌现趋势 / 热门技能增长趋势

第三行：
最近发现的新岗位 / 最近岗位变化事件

第四行：
数据源分布 / 智能体或任务状态

底部：
解析准确率 / 简历准确率 / 匹配准确率 / 单测覆盖率
```

## 组件

- `MetricCard`
- `TrendLineChart`
- `EmergingRoleList`
- `SkillGrowthRanking`
- `DataSourcePieChart`
- `AgentStatusPanel`
- `RecentEventTimeline`

## 验收

- 指标卡片支持 Skeleton；
- 趋势图支持时间窗口切换；
- 所有卡片点击后进入对应业务页面；
- 服务异常时顶部显示可见告警；
- 不得因单个接口失败导致整页空白。

---

# 7.2 数据接入与清洗 `/data/ingestion`

## 输入方式

- JSON；
- CSV；
- Excel；
- PDF；
- Word；
- PNG、JPG/JPEG、WEBP、BMP、TIF/TIFF 岗位截图；
- JD 文本粘贴；
- 内置测试数据；
- 采集任务配置。

## 页面区域

1. 数据源选择；
2. 文件上传或文本输入；
3. 导入数据预览；
4. 清洗任务参数；
5. 实时任务进度；
6. 清洗结果报告；
7. 重复 JD 对比。

采集任务配置应将关键词、数据源、数量限制和输出策略等非敏感草稿保存在浏览器；刷新页面后恢复草稿，并通过会话内保存的 `taskId` 重新查询仍在执行或已经完成的 JD/Evidence 任务。不得缓存 API Key、Token、原始采集数据或简历内容。

手动上传 JD 同样提供 `persist_to_db` 输出策略：无论开关状态都保留完整的 `Data/task_xxx/`
治理文件；开启时额外写入 PostgreSQL，关闭时只保留文件。

文件解析采用“原生结构/文本优先，OCR 兜底”：JSON、CSV、Excel 使用字段与表头规则；
PDF、DOCX 优先提取可选择文本，文本不足时调用 RapidOCR（DOCX 识别内嵌图片）；图片
直接 OCR。所有解析结果都进入同一个并行 LLM 字段标准化与后续治理链路。单文件上限
30MB，旧版 DOC 需要后端安装 LibreOffice。

选择图片后上传区展示仅存在于当前页面内存的缩略图；PDF、Word、Excel 和结构化文件
展示带扩展名标识的文件类型图标。手动治理任务除百分比外必须展示当前阶段、已用时、
后端心跳消息和轮询异常提示；轮询请求不得重叠，临时失败后自动退避重试。

## 任务流程

```text
文件上传
→ 格式解析
→ 标准化
→ SimHash/MinHash 去重
→ 模板内容识别
→ 软性描述过滤
→ 技能抽取
→ 技能标准化
→ 新岗位聚类
→ 图谱写入
```

## 清洗报告

必须展示：

- 原始数据量；
- 格式异常量；
- 完全重复量；
- 近重复量；
- 模板化 JD 量；
- 过期 JD 量；
- 软性噪声过滤量；
- 最终有效数据量；
- 独立证据簇数量；
- 各来源有效率。

## 重复对比弹窗

左右展示原文，按句子或段落高亮相同与差异内容，并显示：

- 相似度；
- 重复类型；
- 主记录；
- 从属记录；
- 是否跨平台转载；
- 独立证据权重。

## 验收

- 支持拖拽上传；
- 文件类型和大小校验；
- 上传进度；
- 任务可以取消和重试；
- 页面刷新后可恢复进行中任务；
- Mock 和真实 API 均可运行。

---

## 数据中心 `/data`

侧栏统一进入「数据中心」。专家管理员默认打开「数据总览」，企业 HR 默认打开「数据接入」。
「数据接入」提供「手动导入」与「自动采集」，切换页签保留工作台内的表单和轮询。
总览页签与管理入口位于概览卡片右侧的渐变区，窄屏时排到入库总量下方。数据接入的方式切换与页签共用页头。
「批次与任务」汇总本次在工作台内发起的手动导入、JD 自动采集和外部证据采集的最近进度。
任务详情沿用接入页面，专家管理员也可从此页签查看历史治理批次和入库回执。

专家管理员从「数据治理 → 数据中心」查看全库概览。首屏突出入库 JD 总量，并展示来源公司、岗位图谱及版本数量。
条形图按接入类型展示入库 JD 条数及占比。来源公司环形图展示入库量前 50 家公司，
占比按图内公司入库 JD 合计计算，可在图旁滚动查看公司名及条数。
从「批次与任务」进入 `/data/provenance`，查看自动采集与文件导入的历史 JD 治理批次。
首屏突出有效 JD、未通过清洗和有效率，异常按钮直接筛选默认打开的 JD 清单。
清洗结果和时效风险各有独立统计口径，同一 JD 可同时命中多个风险。清单支持异常原因、
清洗状态、来源、时效、采集日期和数据库核验状态筛选，证据抽屉保留来源、时间、字段对比、
版本链及已留存的重复相似度证据。

全库概览的「管理入库 JD」打开 PostgreSQL 记录清单，支持关键词、时效和入库状态筛选与分页。
专家管理员可勾选本页记录，填写原因并确认下架；切换「已下架」可批量恢复。下架记录从默认列表
和后续基于 PostgreSQL 的岗位分析中排除，并保留历史批次和证据回查。操作有加载、空、失败和重试反馈。
清单每条记录提供「编辑」，表单显示「岗位名称」「公司名称」「城市」，并预填对应的标准化值。保存时填写修改原因。
保存后刷新清单和全库概览。遇到并发修改时提示重新读取，原始 JD 和历史证据仍可通过批次回查。

来源分析、流程与规则、入库核验各有独立工作区。来源环形图列出所有有有效 JD 的来源，
显示有效条数及其占本批有效 JD 的比例。可展开来源明细查看域名、清洗统计并下钻 JD 清单。
流程展示实际数量流转、标准化首次失败条数和历史候选回查异常，系统规则及技术标识折叠。
历史重复可在 JD 清单中单独筛选。汇总 CSV 经确认后下载。
字段完整率等可信度依据使用归档数据。悬停或聚焦「核心字段齐全」可查看字段定义。
数据库核验展示实际回读的匹配有效 JD 数量，
图谱发布与岗位发现、能力演化等模块的实际使用量由各自流程确认。

手动导入与自动采集的 JD 任务区显示入库回执摘要。专家管理员可展开回读样本、复制脱敏诊断、
重新核验，或通过 `/data/provenance?batch={task_id}` 定位历史批次。企业 HR 在任务区查看本批摘要。
缺失数据显示「未记录」或「待确认」。数据库查询成功且本批返回 0 条时显示「本批未查到入库记录」，并说明需先补写归档。

---

# 7.3 新岗位发现雷达 `/emerging-roles`

## 核心问题

页面必须回答：

- 为什么它是新岗位；
- 与已有岗位有什么不同；
- 是否只是名称变化；
- 哪些技能组合具有新颖性；
- 首次出现时间；
- 增长速度；
- 独立企业和来源数量；
- 当前发展阶段；
- 证据是否充分。

## 岗位雏形池

雷达在真实 JD 新岗位列表之外展示一个独立的“岗位雏形池”，用于承接 Evidence
采集与治理中的技术社区弱信号。论坛讨论不能作为企业招聘证据，也不能直接污染旧岗位
RAG：

- 每项潜在职责、能力必须显示逐字原文、来源 URL 和 Evidence 文档 ID；
- 至少两条独立原文支持同一工作分工；
- 模型建议名称必须明确标注“待人工命名”；
- 必须完成名称、职责、能力三维旧岗位 RAG 对比；
- 改名、高度相似、单维变化和 RAG 知识库缺口都不得自动展示为岗位雏形；
- 通过门槛的结果仍为 `pending`，不能视为已经形成企业招聘岗位。
- 企业 HR 可查看岗位雏形池，只有专家管理员可以启动 Evidence 扫描和模型发现任务。

## 筛选项

- 关键词；
- 时间范围；
- 技术领域；
- 行业；
- 城市；
- 发展阶段；
- 最低置信度；
- 最低独立企业数；
- 数据来源。

## 主图

气泡散点图：

- 横轴：增长速度；
- 纵轴：岗位新颖度；
- 气泡大小：有效 JD 或独立企业数；
- 颜色：发展阶段。

## 岗位卡片

必须展示：

- 岗位名称；
- 涌现指数；
- 发展阶段；
- 置信度；
- 首次出现时间；
- 独立企业数；
- 独立来源数；
- 有效 JD；
- 增长率；
- 核心技能；
- 最相似岗位；
- 审核状态。

## 操作

- 查看详情；
- 查看证据；
- 相似岗位对比；
- 加入观察；
- 人工审核。

---

# 7.4 岗位详情 `/jobs/:jobId`

## 顶部摘要

- 岗位名称；
- 状态；
- 发展阶段；
- 置信度；
- 首次出现；
- 最近更新；
- 独立企业；
- 有效 JD；
- 当前版本；
- 审核状态。

## Tabs

### 岗位画像

- 岗位定义；
- 核心职责；
- 必备技能；
- 加分技能；
- 应用行业；
- 相似岗位。

### 技能结构

每个技能显示：

- 名称；
- 分类；
- 重要度；
- 是否必备；
- 出现频率；
- 增长率；
- 首次与最近出现时间；
- 对齐状态；
- 证据数量；
- 置信度。

### 证据审计

展示：

- 支持证据；
- 反对证据；
- 冲突证据；
- 重复证据；
- 原始片段；
- 来源、时间、企业；
- 独立性；
- 模型判断；
- 规则判断；
- 人工判断。

### 岗位版本

- 版本时间轴；
- 版本摘要；
- 版本间差异；
- 发布与审核记录。

---

# 7.5 岗位能力演化 `/evolution`

## 筛选

- 岗位；
- 行业；
- 地区；
- 旧版本；
- 新版本；
- 时间窗口。

## 核心展示

1. 版本时间轴；
2. 岗位能力差分；
3. 技能权重趋势；
4. 技能变化桑基图；
5. 变化原因解释；
6. 证据列表。

## 差分类型

```text
+ 新增能力
↑ 重要性增强
↓ 重要性下降
- 逐渐退出
≈ 名称变化
⇄ 技能迁移
```

## 变化原因说明

必须标识为：

- 已证实事实；
- 系统推断；
- 专家补充。

任何系统推断都必须有证据入口。

---

# 7.6 全景岗位能力图谱 `/graph`

## 节点类型

- Domain；
- Industry；
- JobFamily；
- Job；
- JobVersion；
- Responsibility；
- Skill；
- Tool；
- Framework；
- Certificate；
- Course；
- Project；
- Company；
- Evidence；
- TechEvent。

## 关系类型

- `BELONGS_TO`
- `APPLIED_IN`
- `HAS_RESPONSIBILITY`
- `REQUIRES`
- `PREFERS`
- `DEPENDS_ON`
- `USES`
- `PROVED_BY`
- `SIMILAR_TO`
- `EVOLVED_FROM`
- `IMPACTS`
- `SUPPORTS`

## 视图模式

- 沉浸星云视图（Three.js/WebGL 真实 x/y/z 空间；一次装载全部可视岗位与专业技能；默认只显示球形节点，选中后才显示两级真实关系线和高亮节点名称；不替换全图、不打开单独岗位页；提供暗黑星云与白昼星云两套科幻配色，用户选择持久化在本地）；
- 经典专业视图（保留白底 G6 布局与本地布局缓存）；
- 岗位视图；
- 技能视图；
- 技术栈视图；
- 行业视图；
- 层级视图；
- 时间演化视图；
- 职业迁移视图；
- 学习路径视图；
- 证据关系视图。

## 交互

- 搜索定位并高亮两级真实关系；
- 星云模式支持拖拽旋转、自动旋转、滚轮缩放和悬停提示；
- 星云节点位置固定，不提供单节点拖拽；
- 只有专家管理员可以在节点详情中编辑岗位、职责和技能节点，并删除职责或技能节点；岗位节点在正式退役流程接通岗位库前不可直接删除；企业 HR 仅查看；每次操作生成新的 v2.0 草稿，不能覆盖历史版本；
- 图谱 Agent 的构建入口、进度与后台构建任务仅对专家管理员开放。默认检查新增或变化的构建输入，缺少历史比对记录的岗位在首次核对时调用模型。专家可确认全量重算，进行中的任务结束后可以再次发起。企业 HR 可搜索岗位、职责、技能并查看对应证据。
- 岗位详情的“技术与审计信息”提供不可变版本时间线，并可选择历史版本创建一个新的回退草稿；
- 展开一阶或二阶关系；
- 节点详情；
- 技术栈筛选；
- 级别筛选；
- 行业筛选；
- 时间切片；
- 置信度阈值；
- 隐藏低权重边；
- 简历匹配图层；
- 全屏；
- PNG/JSON 导出。

## 性能约束

- 星云模式展示本地索引中的全部可视节点，经典模式使用精选子图和按需两级展开；
- 星云模式使用 WebGL 粒子与批量线段。切换到经典模式时，页面先用 SVG 绘出当前数据中的节点和关系，G6 Canvas 完成绘制后接管缩放和拖动。交互画布加载失败时，保留关系图并显示恢复操作。
- 数据转换可放入 Web Worker；
- 切换筛选时取消旧请求；
- 图谱销毁时移除事件监听和实例；
- 禁止在每次鼠标移动时触发 Vue 深层响应式更新。

---

# 7.7 简历解析 `/resumes`

## 流程

```text
上传简历
→ 安全检查
→ 文本解析
→ 版面结构识别
→ 信息抽取
→ 技能标准化
→ 用户确认
→ 人才画像
```


## 解析进度与反馈

- 简历字段、项目、技能、熟练度和证据强度均由文本解析与规则生成。默认不调用 LLM；
  仅在显式开启 `BACKEND_RESUME_LAYOUT_NORMALIZE` 时，模型可把原文行重新分组到
  受控章节，禁止改写、增删任何一行文字，且必须通过“行号全排列 + 章节白名单”守卫，
  否则回退原始顺序。模型输出不参与任何字段抽取。
- 进度必须反映后端真实阶段：
  `20 文本提取 →（30 版式归一，可选）→ 35 结构识别 → 50 字段与项目提取 → 68 技能标准化 → 82 规则证据分析 → 88 证据锚定 → 94 画像保存 → 100 完成`；前端同步显示当前阶段文案。
- 简历解析与其他后台任务统一由应用级 Store 轮询；正常间隔 1.6 秒，网络失败指数退避到最多 30 秒。页面切换不中断跟踪，刷新后按账号和任务编号恢复。
- 取消只终止当前解析任务，不依赖外部模型请求。

## 页面布局

页面采用「单列审核任务流 + 证据抽屉」布局：顶部质量头、中间分段画像、底部审核栏、
需要时从右侧滑出原文证据。

顶部质量头：

- 显示文件名、质量分、证据锚点覆盖率、逐项确认进度和待处理摘要；
- 提供“刷新解析结果”“换一份”。

中间分段画像（单列，按 ①基本信息 → ②项目经历 → ③教育经历 → ④技能证据 排列）：

- 基本信息、教育经历、项目经历、技能、工具、证书、行业经验、成果证据；
- 每个字段/条目展示状态（已提取、待确认、证据不足、缺失）与“证据”入口；
- 项目与教育支持逐项“确认 / 取消确认”，确认结果立即保存；
- 技能采用两层目录与证据弹窗（见 7.7 技能审核交互）；
- 末尾以任务卡提示未归类原文数量，点击打开证据抽屉。

证据抽屉：

- 从右侧滑出（宽屏 560px），按章节分组渲染 `blocks`，显示行号、页码与低置信度标记；
- 顶部展示 `diagnostics`（低置信度、缺失章节、未归类等）；
- 点击块高亮对应字段；点击字段“证据”打开抽屉并滚动到对应块；
- 底部“未归类原文”区域允许把块归入项目/教育/技能/其他，或忽略；归入与忽略
  随画像保存写入 `basic_info._manual_entries` 与 `_dismissed_unclassified`。

底部审核栏（吸底）：

- 显示 `已确认 X/Y 项 · N 项证据不足 · 未归类 M 段 · 锚点覆盖率`；
- 证据不足项在匹配中降权，界面必须明示；
- 提供“确认画像”“进入人岗匹配”“上传另一份”。

基本信息固定展示姓名、应聘岗位、电话、邮箱、性别和最高学历；教育经历作为独立区域，按时间倒序逐条展示起止时间、学校、专业和学历/学位。学校必须与同一条教育经历中的学历/学位绑定，不得跨记录拼接；院校标签（如 985、211、双一流）仅在简历原文明确出现时展示。任一字段未从简历中提取到时，前端统一显示“无”或对应的待确认状态。

项目经历按原文顺序展示。每张项目卡展示时间、项目名称、角色、技术栈、完整项目描述、逐条主要工作、规则置信度和原文行定位；未提取到项目时展示空状态。项目字段只显示解析到的原文内容，不得由前端补写。

后端项目规则支持日期与名称同一行、编号名称与后续角色/时间分行、显式“项目名称”标签；
缺失日期保持空值，不推算。编号工作条目不作为新的项目；校园与开源实践等章节结束项目范围。
字段、主要工作和原文证据分别保存，保留原始行号。

## 技能字段

简历技能的掌握程度固定为三级：了解、熟悉、精通。识别到的技能最低为了解；
有明确项目使用证据时为熟悉；证据中出现主导、架构、优化、技术选型、复杂问题解决
或指导他人时为精通。该三级制只用于简历画像，不改变岗位图谱的要求等级。

每个技能包含：

- 标准技能 ID；
- 名称；
- 熟练程度；
- 使用年限；
- 最近使用时间；
- 所属项目；
- 项目复杂度；
- 个人贡献；
- 成果证据；
- 置信度；
- 对齐状态。

## 人工修正

- 修改；
- 删除；
- 添加；
- 合并别名；
- 重新对齐；
- 新增技能时填写掌握程度；
- 补充项目证据；
- 查看原文定位；
- 确认最终画像。

## 技能审核交互

- 解析阶段通过规则词典生成候选技能集；候选技能在用户确认前不得视为已确认能力。
- 明确的技能自述与第一人称项目使用声明可补充词典外候选；未知技能保留原文名称、证据与空标准 ID，等待审核对齐。显式声明的不同版本不互相覆盖，否定表达、软技能和仅在项目依赖列表出现的技术不得自动成为已声明技能。
- 简历技能审核采用两层目录：一级为通用计算机技能分类，二级为标准技能名称；不得展示项目场景、业务领域或软技能分类。
- 列表不内嵌证据。每个二级技能提供稳定的“查看证据”入口，弹窗中固定分为“简历证据”和“项目佐证”；未关联项目时必须明确显示“暂无项目佐证”。
- 每个技能独立支持：确认、标为证据不足、暂不判断、排除误提、编辑分类/水平/年限、查看证据和定位原文。
- 支持用户补充遗漏技能；新增项默认为 `needs_evidence`，在补充证据前不得被视为高可信能力。
- 禁止“全部确认”式批量盲审；“确认画像”与“逐项技能审核”是两个层次的操作。
- 允许用户在存在 `pending` / `needs_evidence` 技能时确认整体画像，但后续匹配必须降低这些技能的证据权重；`rejected` 技能不得参与匹配和学习路径。
- 页面需要保留全局的 `loading / success / empty / error` 状态，分类、展开、筛选、逐项确认、补充技能和保存审核结果均需提供稳定 `data-testid`。

---

# 7.8 人岗匹配 `/matching`

## 输入

- 人才画像；
- 目标岗位；
- 岗位版本；
- 目标级别；
- 行业；
- 地区和工作方式偏好。

## 岗位选择方式

- 系统对数据库内有效岗位计算综合匹配度并展示前 6 名；
- 推荐结果展示后，用户仍可按岗位名称和发展阶段检索已有岗位；
- 用户可选择一个非推荐岗位，使用与推荐排行相同的评分口径生成完整诊断；
- 重复出现在推荐前 6 名中的岗位必须明确标记；
- 自主选择的岗位在生成完整匹配结果后方可进入成长路径。

## 输出

- 综合匹配度；
- 必备技能匹配；
- 加分技能匹配；
- 项目经验匹配；
- 行业经验匹配；
- 技能新鲜度；
- 发展潜力；
- 硬性条件结果；
- 风险项。

## 能力分类

- 已满足；
- 部分满足；
- 缺失；
- 证据不足；
- 高优先级短板；
- 可迁移；
- 不相关。

## 图表

- 总分仪表盘；
- 多维雷达图；
- 必备技能覆盖；
- 技能差距矩阵；
- 图谱匹配叠加层。

## 匹配解释

每个分数必须能展开查看：

- 岗位要求；
- 简历证据；
- 评分规则；
- 扣分原因；
- 改进建议。

---

# 7.9 职业成长模拟器 `/career-path`

## 输入

- 当前人才画像；
- 目标岗位；
- 计划周期；
- 每周时间；
- 学习难度偏好；
- 课程类型偏好；
- 行业偏好；
- 成本偏好；
- 是否接受项目实践。

## 输出

- 当前匹配度；
- 4 周预计匹配度；
- 8 周预计匹配度；
- 12 周预计匹配度；
- 学习路径 DAG；
- 周计划；
- 技能投资回报率；
- 可覆盖相邻岗位；
- 风险和前置条件。

## 反事实模拟

支持：

- 学会技能 A 后的匹配度；
- 学习 A 或 B 的收益比较；
- 只有 4/8/12 周时的优先方案；
- 从当前岗位转向相邻岗位的最短路径；
- 拖拽技能后实时重新计算。

## DAG 节点字段

- 技能；
- 阶段；
- 预计时间；
- 难度；
- 匹配收益；
- 前置技能；
- 建议项目；
- 可覆盖岗位。

---

# 7.10 人工审核 `/reviews`

## 审核对象

- 新岗位候选；
- 新技能候选；
- 新增岗位技能关系；
- 删除关系；
- 权重变化；
- 低置信度关系；
- 冲突证据；
- 简历技能对齐。

## 操作

- 通过；
- 驳回；
- 修改后通过；
- 合并；
- 拆分；
- 标记别名；
- 要求补证；
- 暂缓；
- 发布新版本。

## 审核详情

必须同时展示：

- 系统候选结果；
- 原始证据；
- 模型判断；
- 规则校验；
- 历史修改；
- 审核意见。

---

# 7.11 评测中心 `/evaluation`

## 指标

### JD 解析

- 岗位名称准确率；
- 职责抽取 Precision / Recall / F1；
- 技能抽取 Precision / Recall / F1；
- 必备/加分分类准确率；
- 行业场景准确率；
- 重复检测准确率。

### 简历解析

- 基本信息；
- 教育经历；
- 工作经历；
- 项目经历；
- 技能；
- 时间；
- 熟练度；
- 项目证据。

### 人岗匹配

- 与专家一致率；
- Top-k；
- 排序相关系数；
- 必备技能漏检率；
- 专家满意度。

### 创新指标

- 新岗位发现准确率；
- 新岗位误报率；
- 发现提前量；
- 岗位变化识别 F1；
- 独立证据覆盖率；
- 无证据关系比例；
- 图谱错误率；
- 置信度校准误差；
- 幻觉拦截率。

## 功能

- 上传标注集；
- 创建评测任务；
- 查看任务进度；
- 模型版本对比；
- 错误案例分析；
- 消融实验；
- 导出报告。

---

# 7.12 系统状态 `/system`

- API 健康状态；
- 数据采集任务；
- 模型调用次数；
- Token 与成本；
- 图谱更新任务；
- 错误日志；
- 慢接口；
- 数据库状态；
- 模型版本；
- 提示词版本；
- 审计日志。

---

## 8. TypeScript 核心模型

```ts
export type JobStatus = 'draft' | 'candidate' | 'active' | 'deprecated';

export type EmergenceStage =
  | 'weak_signal'
  | 'emerging'
  | 'growing'
  | 'standardizing'
  | 'mature'
  | 'declining';

export interface Job {
  id: string;
  name: string;
  aliases: string[];
  description: string;
  status: JobStatus;
  stage?: EmergenceStage;
  confidence: number;
  firstSeenAt?: string;
  lastSeenAt?: string;
  currentVersion?: string;
  createdAt: string;
  updatedAt: string;
}

export interface Skill {
  id: string;
  name: string;
  aliases: string[];
  category: string;
  type?: string;
  level?: string;
  difficulty?: number;
  confidence: number;
  alignmentStatus: 'matched' | 'candidate' | 'unmatched';
}

export interface JobSkillRelation {
  id: string;
  jobVersionId: string;
  jobId: string;
  skillId: string;
  requirementType: 'required' | 'preferred';
  importance: number;
  proficiencyLevel?: string;
  trend: 'new' | 'up' | 'down' | 'removed' | 'renamed' | 'stable';
  firstSeenAt: string;
  lastSeenAt: string;
  evidenceCount: number;
  confidence: number;
  auditStatus: 'pending' | 'approved' | 'rejected';
}

export interface Evidence {
  id: string;
  sourceDocumentId: string;
  sourceUrl?: string;
  sourceType: string;
  sourceName: string;
  companyName?: string;
  publishedAt?: string;
  textSnippet: string;
  duplicateClusterId?: string;
  independenceWeight: number;
  supportType: 'support' | 'oppose' | 'conflict';
  supportScore: number;
  status: string;
}

export interface ResumeSkill {
  id: string;
  skillId: string;
  name: string;
  proficiency?: string;
  years?: number;
  lastUsed?: string;
  evidenceStrength: number;
  confidence: number;
  alignmentStatus: 'matched' | 'candidate' | 'unmatched';
  evidence: Array<{
    project?: string;
    description: string;
    sourceSection?: string;
  }>;
}

export interface ResumeProfile {
  id: string;
  basicInfo: Record<string, unknown>;
  education: unknown[];
  experience: unknown[];
  projects: ResumeProject[];
  skills: ResumeSkill[];
  confirmed: boolean;
}

export interface ResumeProject {
  id: string;
  name: string;
  role: string;
  start_date?: string;
  end_date?: string;
  technologies: string[];
  description?: string;
  responsibilities: string[];
  confidence: number;
  evidence: string;
  source_location: { line: number; end_line?: number };
}

export interface MatchDimension {
  key: string;
  name: string;
  score: number;
  weight: number;
  explanation?: string;
}

export interface MatchResult {
  id: string;
  score: number;
  dimensions: MatchDimension[];
  matchedSkills: unknown[];
  partialSkills: unknown[];
  missingSkills: unknown[];
  insufficientEvidenceSkills: unknown[];
  criticalGaps: unknown[];
  transferableSkills: unknown[];
  risks: unknown[];
  recommendations: unknown[];
}

export interface GraphNode {
  id: string;
  type: string;
  name: string;
  status?: string;
  confidence?: number;
  importance?: number;
  properties?: Record<string, unknown>;
}

export interface GraphEdge {
  id: string;
  source: string;
  target: string;
  type: string;
  confidence?: number;
  importance?: number;
  properties?: Record<string, unknown>;
}

export interface GraphData {
  nodes: GraphNode[];
  edges: GraphEdge[];
}

export type TaskStatus =
  | 'pending'
  | 'running'
  | 'success'
  | 'failed'
  | 'cancelled';

export interface AsyncTask {
  id: string;
  type: string;
  status: TaskStatus;
  stage?: string;
  progress: number;
  message?: string;
  createdAt: string;
  updatedAt: string;
  error?: string;
}
```

---

## 9. 状态管理

建议 Store：

```text
useAppStore
useDashboardStore
useIngestionStore
useEmergingRoleStore
useJobStore
useEvolutionStore
useGraphStore
useResumeStore
useMatchingStore
usePathPlanStore
useReviewStore
useEvaluationStore
useTaskStore
useSystemStore
```

原则：

- 页面本地 UI 状态留在组件；
- 跨页筛选、选中岗位、任务、简历、匹配结果进入 Store；
- 大体积图谱数据避免长期持久化；
- 不持久化简历原文；
- 只持久化必要偏好和筛选；
- Store action 负责调用 API，组件负责展示与交互。

---

## 10. 请求层

统一客户端：

```ts
import axios from 'axios';

export const http = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL,
  timeout: 30_000
});

http.interceptors.request.use((config) => {
  const token = sessionStorage.getItem('access_token');

  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }

  return config;
});

http.interceptors.response.use(
  (response) => response.data,
  (error) => {
    const message =
      error.response?.data?.message ??
      error.message ??
      '网络请求失败';

    return Promise.reject(new Error(message));
  }
);
```

统一响应：

```json
{
  "code": 0,
  "message": "success",
  "data": {},
  "request_id": "req_001",
  "timestamp": "2026-07-14T20:30:00+08:00"
}
```

---

## 11. 长任务与 SSE

适用任务：

- 批量上传与清洗；
- JD 解析；
- 聚类；
- 图谱写入；
- 演化报告生成；
- 简历解析；
- 大规模匹配；
- 评测任务。

流程：

```text
POST 创建任务
→ 返回 taskId
→ GET /tasks/{taskId}/events 建立 SSE
→ 更新进度
→ 完成后拉取结果
```

SSE 示例：

```text
event: progress
data: {
  "task_id": "task_001",
  "stage": "deduplication",
  "progress": 68,
  "processed": 680,
  "total": 1000,
  "message": "正在执行近重复检测"
}
```

客户端要求：

- 自动重连；
- 页面刷新后恢复；
- 任务完成后断开；
- 页面卸载只释放展示订阅；任务轮询由应用级 Pinia Store 管理，持续到任务终态或账号退出；
- 同一 taskId 不得创建重复连接；
- 后端不支持 SSE 时退化为指数退避轮询。

---

## 12. 性能要求

- 首屏主要内容 3 秒内可见；
- 大图谱按需加载；
- 路由级代码分割；
- 大表格虚拟滚动；
- 搜索输入 300ms 防抖；
- 取消过期请求；
- ECharts/G6 实例按生命周期销毁；
- 上传大文件时不阻塞主线程；
- 图谱转换可使用 Web Worker；
- 页面切换时不保留无用大对象；
- 图谱动画默认克制，节点超过阈值时自动关闭。

---

## 13. 安全与隐私

- 简历上传前校验扩展名和 MIME；
- 禁止把简历原文写入 localStorage；
- 敏感字段展示时脱敏；
- 下载、删除、导出操作需要二次确认；
- 禁止任意 HTML 注入；
- 外部链接必须验证协议；
- 错误提示不得泄漏堆栈、SQL、密钥；
- 文件上传失败后清理临时状态；
- 前端必须区分 AI 生成内容、系统推断和人工确认内容。

---

## 14. 测试要求

### 单元测试

覆盖：

- API 参数构造；
- Store action；
- 文件类型校验；
- 任务状态转换；
- 图谱数据转换；
- 匹配结果分组；
- 演化差分标识；
- 证据状态映射；
- 核心业务组件。

### E2E 场景

至少包括：

1. 进入 Dashboard；
2. 导入示例 JD；
3. 观察清洗任务进度；
4. 查看清洗报告；
5. 打开新岗位详情；
6. 查看证据；
7. 对比岗位版本；
8. 上传简历；
9. 修正技能；
10. 执行匹配；
11. 查看缺失技能；
12. 生成学习路径；
13. 模拟学习技能；
14. 审核新岗位；
15. 查看系统评测。

### data-testid

命名示例：

```text
dashboard-metric-jd-total
ingestion-file-input
ingestion-submit-button
task-progress-deduplication
emerging-role-card-{id}
evidence-open-button
resume-upload-input
matching-submit-button
career-simulate-button
review-approve-button
```

---

## 15. 验收标准

### 功能

- 所有一级页面可访问；
- 页面之间跳转正确；
- Mock/真实 API 可切换；
- 长任务状态可恢复；
- 关键结论可查看证据；
- 人工审核形成闭环。

### 质量

- `pnpm lint` 通过；
- `pnpm typecheck` 通过；
- `pnpm test:unit` 通过；
- `pnpm build` 通过；
- 关键 E2E 通过；
- 无明显控制台错误；
- 无未处理 Promise 错误；
- 不提交敏感数据。

### 体验

- Loading、Empty、Error 齐全；
- 图谱可缩放、筛选和展开；
- 低置信度内容有明显标记；
- 匹配结果可解释；
- 学习路径可视化；
- 审核操作有确认和反馈。

---

## 16. Codex 工作协议

Codex 每次执行任务时应采用以下流程：

1. 阅读 `AGENTS.md`；
2. 阅读相关规格；
3. 检查现有代码，不重复造轮子；
4. 输出简短实施计划；
5. 小步修改；
6. 运行 lint、typecheck、test、build；
7. 汇报：
   - 修改内容；
   - 修改文件；
   - 验证结果；
   - 未完成项；
   - 风险。

不得：

- 在没有确认需求的情况下替换技术栈；
- 一次性重写完整项目；
- 在组件中硬编码大量 Mock 数据；
- 省略错误状态；
- 伪造测试通过结果；
- 把大模型输出直接当作审核通过结果；
- 把后端不存在的接口描述成已经可用。

### 2026-11-12：后台任务与加载性能

- `useBackgroundTaskStore` 统一跟踪手动治理、JD 自动采集、外部证据采集、岗位雏形发现、图谱同步、简历解析。每个任务只有一个串行轮询，不随页面销毁；任务完成停止轮询，临时网络失败自动退避重试。
- 顶栏「后台任务」跨页面展示进度、异常和结果入口；完成后保留最近 30 项，运行任务不被历史裁剪。详情链接携带任务编号，可以查看指定任务。
- 浏览器 sessionStorage 按已认证用户 ID 隔离，只存任务类型、编号及必要资源 ID。刷新重新读取服务器状态；退出账号清理内存和定时器，旧响应不得写入新账号。未标识账号的旧版任务缓存不自动导入。
- 404/权限失效暂停状态同步并提供重试，不把未知状态伪装为完成。服务端重启恢复能力以对应后端任务服务为准，前端不会自动重新创建任务。
- 手动治理进度每轮只请求任务状态，不再同时下载事件和日志；图谱的 Three.js 与 G6 组件按当前展示模式加载，避免首屏同时加载两套绘图库；全景数据只转换一次。
- 总览计数读取岗位目录，不再为统计数量逐岗位执行演化与证据计算。同步数据库接口使用 FastAPI 工作线程，避免阻塞其他异步请求。
- 验证：`pnpm test:unit`、`pnpm test:e2e`、`pnpm exec playwright test --config playwright.background.config.ts`，后者使用受控 HTTP 任务验证离开工作区、刷新与完成后返回，不执行真实采集。
