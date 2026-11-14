import { createPinia } from 'pinia'
import { defineComponent, h } from 'vue'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import * as evolutionApi from '@/api/evolution'
import * as matchingApi from '@/api/matching'
import { versionComparisonResult } from '@/mocks/mockData'
import AdminWorkspaceView from '@/views/admin/AdminWorkspaceView.vue'
import DashboardView from '@/views/dashboard/DashboardView.vue'
import EmergingRolesView from '@/views/emerging-roles/EmergingRolesView.vue'
import EnterpriseWorkspaceView from '@/views/enterprise/EnterpriseWorkspaceView.vue'
import EvaluationView from '@/views/evaluation/EvaluationView.vue'
import EvolutionView from '@/views/evolution/EvolutionView.vue'
import CareerPathView from '@/views/career-path/CareerPathView.vue'
import GraphView from '@/views/graph/GraphView.vue'
import JobDetailView from '@/views/jobs/JobDetailView.vue'
import ChartPanel from '@/components/ChartPanel.vue'
import ResumesView from '@/views/resumes/ResumesView.vue'
import ReviewsView from '@/views/reviews/ReviewsView.vue'

const routerPush = vi.hoisted(() => vi.fn())

vi.mock('vue-router', () => ({
  useRoute: () => ({ params: { jobId: 'role_001' }, query: {} }),
  useRouter: () => ({ push: routerPush, replace: vi.fn() }),
}))

vi.mock('@/api/client', async () => {
  const actual = await vi.importActual<typeof import('@/api/client')>('@/api/client')
  return {
    ...actual,
    wait: vi.fn(async () => undefined),
  }
})

const SlotStub = defineComponent({
  inheritAttrs: false,
  setup(_props, { attrs, slots }) {
    return () => h('div', attrs, [slots.default?.(), slots.header?.(), slots.footer?.()])
  },
})

const ButtonStub = defineComponent({
  inheritAttrs: false,
  emits: ['click'],
  setup(_props, { attrs, emit, slots }) {
    return () => h('button', {
      ...attrs,
      type: 'button',
      onClick: () => emit('click'),
    }, slots.default?.())
  },
})

const EmptyStub = defineComponent({
  inheritAttrs: false,
  setup(_props, { attrs }) {
    return () => h('div', attrs)
  },
})

function mountView(component: Parameters<typeof mount>[0]): VueWrapper {
  const elementStubs = Object.fromEntries([
    'el-alert',
    'el-button-group',
    'el-check-tag',
    'el-checkbox-button',
    'el-checkbox-group',
    'el-collapse',
    'el-collapse-item',
    'el-descriptions',
    'el-descriptions-item',
    'el-dialog',
    'el-divider',
    'el-drawer',
    'el-empty',
    'el-icon',
    'el-input',
    'el-input-number',
    'el-option',
    'el-option-group',
    'el-pagination',
    'el-popover',
    'el-popconfirm',
    'el-progress',
    'el-result',
    'el-select',
    'el-skeleton',
    'el-slider',
    'el-step',
    'el-steps',
    'el-switch',
    'el-tab-pane',
    'el-table',
    'el-table-column',
    'el-tabs',
    'el-tag',
    'el-timeline',
    'el-timeline-item',
    'el-tooltip',
    'el-upload',
    'el-form',
    'el-form-item',
  ].map((name) => [name, SlotStub]))

  return mount(component, {
    global: {
      plugins: [createPinia()],
      directives: {
        loading: {},
      },
      stubs: {
        ...elementStubs,
        'el-button': ButtonStub,
        'el-table-column': EmptyStub,
        RouterLink: SlotStub,
        ChartPanel: SlotStub,
        DataState: SlotStub,
        EvidenceDrawer: SlotStub,
        Nebula3DGraph: SlotStub,
        UnifiedG6Graph: SlotStub,
        MetricCard: SlotStub,
        ResumeSkillAudit: SlotStub,
        ArrowDown: SlotStub,
        DocumentAdd: SlotStub,
        Download: SlotStub,
        Loading: SlotStub,
        MagicStick: SlotStub,
        Refresh: SlotStub,
        View: SlotStub,
        Checked: SlotStub,
        ArrowRight: SlotStub,
        CircleCheck: SlotStub,
        Connection: SlotStub,
        Cpu: SlotStub,
        DocumentChecked: SlotStub,
        EditPen: SlotStub,
        Files: SlotStub,
        Histogram: SlotStub,
        RefreshRight: SlotStub,
        TrendCharts: SlotStub,
        Upload: SlotStub,
        UploadFilled: SlotStub,
        Warning: SlotStub,
      },
    },
  })
}

const wrappers: VueWrapper[] = []

afterEach(() => {
  wrappers.splice(0).forEach((wrapper) => wrapper.unmount())
  routerPush.mockReset()
})

describe('core page smoke tests', () => {
  it('loads dashboard, evaluation, enterprise, and admin workspaces', async () => {
    const dashboard = mountView(DashboardView)
    const evaluation = mountView(EvaluationView)
    const enterprise = mountView(EnterpriseWorkspaceView)
    const admin = mountView(AdminWorkspaceView)
    wrappers.push(dashboard, evaluation, enterprise, admin)
    await flushPromises()

    expect(dashboard.get('[data-testid="dashboard-hero"]').text()).toContain('岗位变化正在发生')
    expect(evaluation.get('[data-testid="evaluation-task-table"]').exists()).toBe(true)
    expect(enterprise.get('[data-testid="enterprise-candidate-ranking"]').exists()).toBe(true)
    expect(admin.get('[data-testid="admin-workspace"]').text()).toContain('专家治理台')
  })

  it('loads role discovery, job detail, resume, and review workspaces', async () => {
    const emerging = mountView(EmergingRolesView)
    const job = mountView(JobDetailView)
    const resumes = mountView(ResumesView)
    const reviews = mountView(ReviewsView)
    wrappers.push(emerging, job, resumes, reviews)
    await flushPromises()

    expect(emerging.get('[data-testid="role-prototype-pool"]').exists()).toBe(true)
    expect(emerging.findComponent(ChartPanel).exists()).toBe(false)
    expect(job.text()).toContain('具身智能数据工程师')
    expect(resumes.text()).toContain('简历解析与证据确认')
    expect(reviews.get('[data-testid="review-workspace"]').text()).toContain('新岗位审核')
  })

  it('shows missing quarterly comparisons and preserves gaps between observed trend points', async () => {
    vi.spyOn(matchingApi, 'createVersionComparison').mockResolvedValueOnce({
      ...versionComparisonResult,
      sample_assessment: { sufficient: false, level: 'low', message: '当前窗口无有效 JD', current_to_previous_ratio: 0 },
    })
    vi.spyOn(evolutionApi, 'getEvolutionEvents').mockResolvedValueOnce([])
    vi.spyOn(evolutionApi, 'getEvolutionDiff').mockResolvedValueOnce([])
    vi.spyOn(evolutionApi, 'getEvolutionSkillTrend').mockResolvedValueOnce({
      skill: 'Swift', skill_id: 'swift', unit: '技能提及率', previous_weight: 1, current_weight: null, delta: null,
      points: [1, null, 0].map((weight, index) => ({ weight, period: String(index), evidence_count: 0 })),
    })
    const view = mountView(EvolutionView)
    wrappers.push(view)
    await flushPromises()
    expect(view.get('[data-testid="evolution-change-counts"]').findAll('strong').map((el) => el.text())).toEqual(['—', '—', '—', '—'])
    const chart = view.findComponent(ChartPanel)
    const option = chart.vm.$attrs.option as { series: { data: (number | null)[] }[] }
    expect(option.series[0].data).toEqual([1, null, 0])
    expect(view.find('[description="两个季度的样本不足，暂无法判断技能变化"]').exists()).toBe(true)
    vi.restoreAllMocks()
  })

  it('loads evolution, graph, and career planning workspaces', async () => {
    const evolution = mountView(EvolutionView)
    const graph = mountView(GraphView)
    const careerPath = mountView(CareerPathView)
    wrappers.push(evolution, graph, careerPath)
    await flushPromises()

    expect(evolution.get('[data-testid="evolution-period-overview"]').exists()).toBe(true)
    expect(graph.get('[data-testid="graph-loading-mode"]').text()).toContain('可视节点')
    expect(careerPath.find('[data-testid="career-missing-skills"]').exists()
      || careerPath.find('[data-testid="career-path-empty"]').exists()).toBe(true)
  })
})
