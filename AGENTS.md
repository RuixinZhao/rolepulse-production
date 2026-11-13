# AGENTS.md — jobgraph-kg 前端工程规则

## 0. 知识图谱格式最高优先级

除非用户明确提出修改，仓库内的
`docs/KNOWLEDGE_GRAPH_SCHEMA.md`（源自用户指定的原始文件）是知识图谱
数据格式的唯一最高优先级规范。所有知识图谱生成、校验、存储、API、Mock、
TypeScript 类型和前端投影都必须完整遵守其中的字段、语义、ID、关系、证据
及版本规则；不得用实现便利、历史格式或“保守草稿”等解释替代该规范。

本文件是 Codex 在本仓库内工作的最高优先级项目说明。开始编码前，必须完整阅读：

1. `docs/FRONTEND_IMPLEMENTATION_SPEC.md`
2. `docs/API_CONTRACT.md`
3. `docs/IMPLEMENTATION_PLAN.md`

## 1. 项目目标

实现 jobgraph-kg 前端：一套面向新一代信息技术岗位的“岗位变化发现、证据验证、人岗诊断和职业成长决策”平台。

前端必须形成以下完整闭环：

`数据接入 → 清洗去重 → 新岗位发现 → 岗位能力演化 → 全景图谱 → 证据审计 → 简历解析 → 人岗匹配 → 学习路径 → 人工审核`

重点不是单纯展示知识图谱，而是：

- 每一个新岗位结论都可追溯到证据；
- 每一次岗位能力变化都可通过时间轴解释；
- 每一个能力差距都可转换为可执行的成长路径。

## 2. 固定技术栈

未经明确批准，不得替换以下技术栈：

- Vue 3
- TypeScript
- Vite
- Vue Router
- Pinia
- Element Plus
- Axios
- ECharts 5
- AntV G6（复杂知识图谱，可在第一阶段暂用 ECharts Graph）
- AntV X6（学习路径 DAG，可在第一阶段暂用 ECharts/SVG）
- Vitest
- Vue Test Utils
- Playwright
- pnpm

## 3. 工程约束

- 必须启用 TypeScript 严格模式。
- 禁止在业务代码中使用无解释的 `any`。
- 所有 API 必须通过 `src/api/` 访问，页面组件不得直接调用 Axios。
- 所有跨页面业务状态必须进入 Pinia。
- 页面、组件、Store、API、类型定义必须分层。
- 所有异步区域必须支持 `loading / success / empty / error` 四种状态。
- 所有长任务必须采用“创建任务 → 返回 taskId → SSE/WebSocket/轮询读取进度”的模式。
- 文件上传必须支持类型校验、大小校验、上传进度、失败重试和取消。
- 图谱必须按需加载，禁止默认加载全库节点。
- 所有关键结论必须提供“查看证据”入口。
- 所有关键交互元素必须设置稳定的 `data-testid`。
- 默认中文界面，但文案必须集中管理，预留国际化。
- 不得把后端返回的 HTML 直接通过 `v-html` 注入。
- 不得在前端保存简历原文到 localStorage。
- 不得提交真实密钥、Token、简历或受限数据。

## 4. 实现原则

### 4.1 真实可运行

禁止只写静态页面或伪代码。每个完成的页面必须：

- 可通过路由访问；
- 能使用 Mock API 或真实 API；
- 有完整加载、空状态和错误状态；
- 至少有关键组件测试；
- 不出现控制台错误。

### 4.2 后端未就绪时

使用 MSW 或 `src/mocks/` 构造 Mock 服务，但必须：

- 保持与 `docs/API_CONTRACT.md` 一致；
- 通过 `VITE_USE_MOCK=true/false` 切换；
- 禁止在组件内硬编码假数据；
- 真实 API 接通后无需重写页面。

### 4.3 渐进交付

严格按照 `docs/IMPLEMENTATION_PLAN.md` 的阶段执行。每次只实现一个阶段，不得一次性重写全部项目。

## 5. 视觉规则

当前统一采用 `talent_graph_cockpit` 的“灵枢”浅色企业 AI 驾驶舱风格：

- 背景：`#f4f7fb`，叠加浅灰蓝渐变与低密度网格；
- 卡片：`#ffffff`，边框 `#e6eaf2`，圆角不超过 10px；
- 主色：`#006cff`，辅色：`#00b9ef`；
- 推理强调色：`#7357ff`；
- 成功：`#16b364`，警告：`#f79009`，危险：`#f04438`；
- 正文：`#172b4d`，次级文字：`#667085`。

必须保持清爽、可信、克制：

- 首页和图谱可以有轻度渐变、轨道和发光；
- 表单、表格、审核页面优先保证可读性；
- 禁止大面积强发光、持续闪烁和无意义动画；
- 动画必须支持 `prefers-reduced-motion`。

## 6. 提交前检查

每次提交前执行：

```bash
pnpm lint
pnpm typecheck
pnpm test:unit
pnpm build
```

关键阶段还必须执行：

```bash
pnpm test:e2e
```

提交说明必须包含：

- 完成内容；
- 修改文件；
- 验证方式；
- 尚未完成内容；
- 已知风险。

## 7. Definition of Done

一个任务只有同时满足以下条件才算完成：

- 功能符合规格；
- 类型检查通过；
- 单元测试通过；
- 构建通过；
- 关键交互具有 `data-testid`；
- 完成 Loading、Empty、Error；
- 不产生明显性能回退；
- 不引入隐私或安全风险；
- 文档同步更新。
