# 岗位动态演化实现说明

## 1. 目标

动态演化模块不是单纯展示岗位版本，而是把“岗位变化发现 - 证据验证 - 版本固化 - 人岗影响”串成闭环。

核心问题有五个：

1. 岗位何时发生变化；
2. 变化了什么；
3. 变化是否持续稳定；
4. 变化由哪些证据支持；
5. 变化会如何影响匹配结果和职业路径。

## 2. 实现范围

### 第一阶段

- 岗位演化时间轴；
- 任意两个版本的 DNA Diff；
- 技能权重趋势；
- 加分项、必备项、退出项的状态迁移；
- 变化事件证据抽屉；
- 新旧版本匹配度重算。

### 第二阶段

- 技能迁移桑基图；
- 岗位谱系图；
- 行业 / 地区切片对比；
- 外部事件关联；
- 自动演化报告。

## 3. 后端数据逻辑

后端采用内存样例数据驱动，避免先引入数据库迁移成本，但接口结构与正式服务一致。

### 3.1 核心数据对象

- `role_version`：岗位版本状态；
- `role_change_event`：变化事件；
- `change_event_evidence`：变化证据；
- `role_lineage_edge`：岗位谱系关系；
- `technology_event`：外部事件；
- `change_cause_relation`：变化原因关联。

### 3.2 关键接口

- `GET /api/v1/roles/{roleId}`：演化概览；
- `GET /api/v1/roles/{roleId}/timeline`：时间轴；
- `GET /api/v1/roles/{roleId}/diff`：版本差分；
- `GET /api/v1/roles/{roleId}/change-events`：变化事件；
- `GET /api/v1/roles/{roleId}/change-events/{eventId}/evidence`：证据；
- `GET /api/v1/roles/{roleId}/change-events/{eventId}/causes`：原因；
- `GET /api/v1/roles/{roleId}/skill-migrations`：技能迁移；
- `GET /api/v1/roles/{roleId}/lineage`：谱系关系；
- `GET /api/v1/roles/{roleId}/segment-comparison`：行业切片；
- `POST /api/v1/roles/{roleId}/evolution-reports`：生成报告；
- `POST /api/v1/matching/version-comparison`：新旧版本匹配对比。

## 4. 前端逻辑

前端使用 Vue 3 + TypeScript + Element Plus。

### 页面结构

- 顶部：岗位选择、版本选择、技能选择、指标选择；
- 第一层：版本、证据、变化、必备升级等概览卡；
- 第二层：岗位时间轴与新旧版本匹配影响；
- 第三层：技能趋势图；
- 第四层：DNA Diff、状态迁移、变化事件、谱系、切片对比；
- 第五层：技能迁移与演化报告；
- 右侧抽屉：证据、冲突、原因。

### 交互逻辑

1. 用户先选择岗位与版本；
2. 页面并行加载概览、Diff、趋势、事件、谱系、报告；
3. 点击版本切换当前对比版本；
4. 点击变化事件打开证据抽屉；
5. 生成报告后回填本地报告列表；
6. 新旧版本匹配对比同步展示总分差异与影响项。

## 5. 状态与证据原则

- 所有变化必须能回到证据；
- 变化结论与变化原因分开计算；
- 低置信度结论必须显式标记；
- 不使用确定性因果措辞描述未确认关联；
- 所有关键结论都保留 `data-testid` 入口，便于测试与回归。

## 6. 当前实现边界

当前版本使用的是样例数据和内存态服务，适合：

- 本地演示；
- 前后端联调；
- 接口合同验证；
- UI/测试回归。

后续如果接入数据库和任务调度，只需要保持接口返回结构不变，页面无需重写。

