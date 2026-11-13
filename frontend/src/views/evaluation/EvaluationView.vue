<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import DataState from '@/components/DataState.vue'
import MetricCard from '@/components/MetricCard.vue'
import {
  createEvaluation,
  exportEvaluation,
  getEvaluationAblations,
  getEvaluationErrors,
  getEvaluationMetrics,
  listEvaluations,
  type EvaluationAblation,
  type EvaluationErrorCase,
  type EvaluationMetric,
  type EvaluationTask,
} from '@/api/evaluation'
import { downloadMarkdownReport } from '@/utils/reportExport'
import type { AsyncStatus } from '@/types/api'

const tasks = ref<EvaluationTask[]>([])
const metrics = ref<EvaluationMetric[]>([])
const errors = ref<EvaluationErrorCase[]>([])
const ablations = ref<EvaluationAblation[]>([])
const selectedTaskId = ref('')
const status = ref<AsyncStatus>('loading')
const errorText = ref('')
const creating = ref(false)
const exporting = ref(false)

const selectedTask = computed(() => tasks.value.find((task) => task.id === selectedTaskId.value) ?? tasks.value[0])

function metricTone(metric: EvaluationMetric) {
  if (metric.status === 'failed') return 'danger'
  if (metric.status === 'warning') return 'warning'
  return 'success'
}

function buildEvaluationReportMarkdown(reportId: string) {
  const task = selectedTask.value
  const metricRows = metrics.value.map((item) => (
    `- ${item.label}：${item.value}${item.target ? `，目标 ${item.target}` : ''}，状态 ${item.status ?? 'passed'}`
  )).join('\n') || '- 暂无指标'
  const errorRows = errors.value.map((item) => [
    `### ${item.id} · ${item.module}`,
    `- 输入：${item.input}`,
    `- 期望：${item.expected}`,
    `- 实际：${item.actual}`,
    `- 影响：${item.impact}`,
    `- 根因：${item.root_cause}`,
    `- 负责人：${item.owner}`,
    `- 状态：${item.status}`,
  ].join('\n')).join('\n\n') || '暂无错误案例。'
  const ablationRows = ablations.value.map((item) => [
    `### ${item.experiment}`,
    `- 基线：${item.baseline}`,
    `- 变体：${item.variant}`,
    `- 变化：${item.delta}`,
    `- 结论：${item.conclusion}`,
  ].join('\n')).join('\n\n') || '暂无消融实验。'

  return [
    '# 系统评测报告',
    '',
    `报告编号：${reportId}`,
    `生成时间：${new Date().toLocaleString('zh-CN', { hour12: false })}`,
    `评测任务：${task?.name ?? '未选择'}`,
    `数据集：${task?.dataset ?? '暂无'}`,
    `评测版本：${task?.version ?? '暂无'}`,
    `样本数：${task?.sample_count ?? 0}`,
    '',
    '## 1. 核心指标',
    '',
    metricRows,
    '',
    '## 2. 错误案例分析',
    '',
    errorRows,
    '',
    '## 3. 消融实验',
    '',
    ablationRows,
    '',
    '## 4. 修复建议',
    '',
    '- 优先处理高影响误判，尤其是证据强度、硬性必备技能和岗位合并误判。',
    '- 每次岗位版本发布前跑同一套回归集，避免新岗位雷达、图谱和匹配结果互相漂移。',
    '- 对错误案例补充可复现输入、期望输出和人工标注依据，再进入算法或规则修复。',
    '',
  ].join('\n')
}

async function loadEvaluation() {
  status.value = 'loading'
  errorText.value = ''
  try {
    const [taskList, metricList, ablationList] = await Promise.all([
      listEvaluations(),
      getEvaluationMetrics(),
      getEvaluationAblations(),
    ])
    tasks.value = taskList
    metrics.value = metricList
    ablations.value = ablationList
    selectedTaskId.value = taskList[0]?.id ?? ''
    errors.value = selectedTaskId.value ? await getEvaluationErrors(selectedTaskId.value) : []
    status.value = taskList.length || metricList.length ? 'success' : 'empty'
  } catch (error) {
    status.value = 'error'
    errorText.value = error instanceof Error ? error.message : '评测中心加载失败'
  }
}

async function createEvaluationTask() {
  creating.value = true
  try {
    const task = await createEvaluation()
    tasks.value = [task, ...tasks.value.filter((item) => item.id !== task.id)]
    selectedTaskId.value = task.id
    errors.value = await getEvaluationErrors(task.id)
    window.setTimeout(() => {
      tasks.value = tasks.value.map((item) => item.id === task.id ? { ...item, progress: 100, status: 'success' } : item)
    }, 900)
    ElMessage.success('评测任务已创建，正在跑完整闭环回归')
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '创建评测任务失败')
  } finally {
    creating.value = false
  }
}

async function selectTask(taskId: string) {
  selectedTaskId.value = taskId
  errors.value = await getEvaluationErrors(taskId)
}

async function exportReport() {
  const task = selectedTask.value
  if (!task) {
    ElMessage.warning('请先选择评测任务')
    return
  }
  exporting.value = true
  try {
    const result = await exportEvaluation(task.id)
    const fileName = downloadMarkdownReport(`evaluation-report-${task.id}`, buildEvaluationReportMarkdown(result.report_id))
    ElMessage.success(`评测报告已导出：${fileName}`)
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '导出评测报告失败')
  } finally {
    exporting.value = false
  }
}

onMounted(loadEvaluation)
</script>

<template>
  <DataState :status="status" :error-text="errorText" retryable @retry="loadEvaluation">
    <div class="page-grid evaluation-page">
      <section class="panel toolbar-panel">
        <div>
          <h2 class="panel-title">系统评测中心</h2>
          <p class="page-lead">覆盖 JD 解析、简历解析、人岗匹配、图谱构建、错误案例复核和回归报告导出。</p>
        </div>
        <el-button type="primary" :loading="creating" data-testid="create-evaluation-task" @click="createEvaluationTask">
          创建评测任务
        </el-button>
        <el-button :loading="exporting" data-testid="export-evaluation-report" @click="exportReport">
          导出评测报告
        </el-button>
      </section>

      <div class="page-grid grid-4">
        <MetricCard
          v-for="metric in metrics"
          :key="metric.label"
          :metric="{ label: metric.label, value: metric.value, trend: metric.target, tone: metricTone(metric) }"
        />
      </div>

      <div class="page-grid grid-2">
        <section class="panel">
          <div class="panel-header">
            <h2 class="panel-title">评测任务</h2>
            <el-select
              v-model="selectedTaskId"
              style="width: 260px"
              data-testid="evaluation-task-select"
              @change="selectTask"
            >
              <el-option v-for="task in tasks" :key="task.id" :label="task.name" :value="task.id" />
            </el-select>
          </div>
          <el-table :data="tasks" data-testid="evaluation-task-table">
            <el-table-column prop="name" label="任务" />
            <el-table-column prop="dataset" label="样本集" />
            <el-table-column prop="version" label="版本" width="150" />
            <el-table-column label="进度" width="180">
              <template #default="{ row }: { row: EvaluationTask }">
                <el-progress :percentage="row.progress" :status="row.status === 'failed' ? 'exception' : row.status === 'success' ? 'success' : undefined" />
              </template>
            </el-table-column>
          </el-table>
        </section>

        <section class="panel">
          <h2 class="panel-title">消融实验</h2>
          <div class="ablation-list">
            <article v-for="item in ablations" :key="item.id" class="ablation-card">
              <strong>{{ item.experiment }}</strong>
              <p class="muted">{{ item.baseline }} → {{ item.variant }}</p>
              <el-tag :type="item.delta.startsWith('-') ? 'warning' : 'success'">{{ item.delta }}</el-tag>
              <p>{{ item.conclusion }}</p>
            </article>
          </div>
        </section>
      </div>

      <section class="panel">
        <h2 class="panel-title">错误案例与修复闭环</h2>
        <el-table :data="errors" table-layout="fixed" data-testid="evaluation-error-table">
          <el-table-column prop="id" label="ID" width="170" />
          <el-table-column prop="module" label="模块" width="110" />
          <el-table-column prop="input" label="输入" />
          <el-table-column prop="expected" label="期望" />
          <el-table-column prop="actual" label="实际" />
          <el-table-column prop="root_cause" label="根因" />
          <el-table-column label="影响" width="90">
            <template #default="{ row }: { row: EvaluationErrorCase }">
              <el-tag :type="row.impact === '高' ? 'danger' : row.impact === '中' ? 'warning' : 'success'">
                {{ row.impact }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="状态" width="100">
            <template #default="{ row }: { row: EvaluationErrorCase }">
              <el-tag type="info">{{ row.status }}</el-tag>
            </template>
          </el-table-column>
        </el-table>
      </section>
    </div>
  </DataState>
</template>

<style scoped>
.evaluation-page {
  gap: 16px;
}

.toolbar-panel {
  display: grid;
  grid-template-columns: minmax(260px, 1fr) auto auto;
  align-items: center;
  gap: 12px;
}

.ablation-list {
  display: grid;
  gap: 12px;
}

.ablation-card {
  border: 1px solid var(--color-border);
  border-radius: 8px;
  padding: 14px;
  background: #f8fafc;
}

.ablation-card p {
  margin: 8px 0 0;
}

@media (max-width: 960px) {
  .toolbar-panel {
    grid-template-columns: 1fr;
  }
}
</style>
