import { apiGet, apiPost, mockOrRequest, useMock, wait } from './client'

export interface EvaluationMetric {
  label: string
  value: string
  target?: string
  status?: 'passed' | 'warning' | 'failed'
}

export interface EvaluationTask {
  id: string
  name: string
  dataset: string
  status: 'pending' | 'running' | 'success' | 'failed'
  progress: number
  created_at: string
  sample_count: number
  version: string
}

export interface EvaluationErrorCase {
  id: string
  module: 'JD解析' | '简历解析' | '人岗匹配' | '图谱构建'
  input: string
  expected: string
  actual: string
  impact: '高' | '中' | '低'
  root_cause: string
  owner: string
  status: '待复核' | '修复中' | '已关闭'
}

export interface EvaluationAblation {
  id: string
  experiment: string
  baseline: string
  variant: string
  delta: string
  conclusion: string
}

const mockTasks: EvaluationTask[] = [
  {
    id: 'eval_20260802_001',
    name: '岗位图谱 MVP 回归评测',
    dataset: '100 条 JD + 30 份简历 + 40 条匹配样本',
    status: 'success',
    progress: 100,
    created_at: '2026-08-02 10:40',
    sample_count: 170,
    version: 'eval-suite-2026.08',
  },
]

const mockErrorCases: EvaluationErrorCase[] = [
  {
    id: 'err_001',
    module: 'JD解析',
    input: '熟悉 robot middleware 和 ROS 通信',
    expected: 'ROS2 通信机制',
    actual: '机器人中间件',
    impact: '中',
    root_cause: '英文别名和版本号没有进入同一归一化规则。',
    owner: '数据工程',
    status: '修复中',
  },
  {
    id: 'err_002',
    module: '人岗匹配',
    input: '候选人有课程级 ROS2 项目',
    expected: '证据不足，不应判定为已满足必备技能',
    actual: '部分满足',
    impact: '高',
    root_cause: '项目证据强度权重偏高，未区分课程项目和生产项目。',
    owner: '匹配算法',
    status: '待复核',
  },
  {
    id: 'err_003',
    module: '图谱构建',
    input: 'AI Agent 编排工程师与大模型应用工程师',
    expected: '相邻岗位，保持两类节点',
    actual: '相似度过高，候选合并',
    impact: '中',
    root_cause: '职责差异权重低于技能重合权重。',
    owner: '图谱服务',
    status: '待复核',
  },
]

const mockAblations: EvaluationAblation[] = [
  {
    id: 'abl_001',
    experiment: '关闭证据强度门控',
    baseline: '匹配准确率 90.4%',
    variant: '匹配准确率 84.1%',
    delta: '-6.3%',
    conclusion: '证据门控对避免“会写关键词但无项目证据”的误判最关键。',
  },
  {
    id: 'abl_002',
    experiment: '关闭技能别名归一化',
    baseline: 'JD 解析准确率 92.1%',
    variant: 'JD 解析准确率 86.7%',
    delta: '-5.4%',
    conclusion: '中英文技术栈别名会直接影响岗位能力结构抽取。',
  },
]

export async function getEvaluationMetrics(): Promise<EvaluationMetric[]> {
  return mockOrRequest(async () => {
    await wait()
    return [
      { label: 'JD 解析准确率', value: '92.1%', target: '>= 90%', status: 'passed' },
      { label: '简历解析准确率', value: '91.3%', target: '>= 90%', status: 'passed' },
      { label: '匹配准确率', value: '90.4%', target: '>= 90%', status: 'passed' },
      { label: '图谱覆盖率', value: '64.8%', target: '>= 60%', status: 'passed' },
      { label: '单测覆盖率', value: '68%', target: '>= 65%', status: 'passed' },
      { label: '高风险误判数', value: '2', target: '<= 3', status: 'warning' },
    ]
  }, async () => apiGet<EvaluationMetric[]>('/evaluations/eval_20260802_001/metrics'))
}

export async function listEvaluations(): Promise<EvaluationTask[]> {
  return mockOrRequest(async () => {
    await wait()
    return mockTasks
  }, async () => apiGet<EvaluationTask[]>('/evaluations'))
}

export async function createEvaluation(): Promise<EvaluationTask> {
  return mockOrRequest(async () => {
    await wait(240)
    const task: EvaluationTask = {
      id: `eval_${Date.now()}`,
      name: '完整业务闭环评测',
      dataset: '内置赛题样本集 + 最新图谱样本',
      status: 'running',
      progress: 18,
      created_at: new Date().toLocaleString('zh-CN', { hour12: false }),
      sample_count: 170,
      version: 'eval-suite-2026.08',
    }
    mockTasks.unshift(task)
    return task
  }, async () => apiPost<EvaluationTask>('/evaluations', {
    dataset: 'demo-regression-suite',
    modules: ['jd_parse', 'resume_parse', 'matching', 'knowledge_graph'],
  }))
}

export async function getEvaluationErrors(evaluationId: string): Promise<EvaluationErrorCase[]> {
  return mockOrRequest(async () => {
    await wait()
    return mockErrorCases.map((item) => ({ ...item, id: `${evaluationId}_${item.id}` }))
  }, async () => apiGet<EvaluationErrorCase[]>(`/evaluations/${evaluationId}/errors`))
}

export async function getEvaluationAblations(): Promise<EvaluationAblation[]> {
  if (!useMock) return []
  return mockOrRequest(async () => {
    await wait()
    return mockAblations
  }, async () => apiGet<EvaluationAblation[]>('/evaluations/eval_20260802_001/ablations'))
}

export async function exportEvaluation(evaluationId: string): Promise<{ report_id: string; status: 'ready' }> {
  return mockOrRequest(async () => {
    await wait(160)
    return { report_id: `report_${evaluationId}`, status: 'ready' }
  }, async () => apiPost<{ report_id: string; status: 'ready' }>(`/evaluations/${evaluationId}/export`))
}
