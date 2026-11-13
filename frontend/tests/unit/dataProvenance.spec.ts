import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { getProvenanceBatch, getProvenanceExecution, listProvenanceBatches } from '@/api/dataProvenance'
import { demoProvenance } from '@/mocks/dataProvenance'
import DataProvenanceView from '@/views/data-provenance/DataProvenanceView.vue'
import ProvenanceCharts from '@/views/data-provenance/ProvenanceCharts.vue'

vi.mock('@/api/dataProvenance', () => ({
  listProvenanceBatches: vi.fn(),
  getProvenanceBatch: vi.fn(),
  getProvenanceExecution: vi.fn(),
}))

function mountView(requestedBatchId?: string) {
  return mount(DataProvenanceView, {
    props: { requestedBatchId },
    global: {
      stubs: {
        RouterLink: true,
        ProvenanceCharts: true,
        StorageReceiptCard: true,
        ElButton: { template: '<button><slot /></button>' },
        ElTag: { template: '<span><slot /></span>' },
        ElTooltip: { inheritAttrs: false, template: '<slot />' },
        ElDrawer: { props: ['modelValue'], template: '<div v-if="modelValue"><slot /></div>' },
        ElSkeleton: true,
        ElPagination: true,
        ElEmpty: { props: ['description'], template: '<p>{{ description }}</p>' },
        ElResult: { template: '<div><slot name="extra" /></div>' },
      },
    },
  })
}

describe('data provenance center', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    vi.mocked(listProvenanceBatches).mockResolvedValue([demoProvenance])
    vi.mocked(getProvenanceBatch).mockResolvedValue(demoProvenance)
    vi.mocked(getProvenanceExecution).mockResolvedValue({ history_candidate_count: 0, history_lookup_degraded: true })
  })

  it('drills from a report through a source to a duplicate record and its original link', async () => {
    const wrapper = mountView()
    expect(wrapper.find('[data-testid="state-loading"]').exists()).toBe(true)
    await flushPromises()

    expect(wrapper.get('[data-testid="provenance-metric-raw_record_count"]').text()).toContain('3')
    expect(wrapper.get('[data-testid="provenance-metric-raw_count"]').text()).toContain('2')
    expect(wrapper.get('[data-testid="provenance-metric-valid_rate"]').text()).toContain('50.0%')
    expect(wrapper.get('[data-testid="provenance-records"]').exists()).toBe(true)
    await wrapper.get('[data-testid="provenance-tab-sources"]').trigger('click')
    await wrapper.get('[data-testid="provenance-toggle-source-details"]').trigger('click')
    await wrapper.get('[data-testid="provenance-filter-source"]').trigger('click')
    expect(wrapper.get('[data-testid="provenance-records"]').exists()).toBe(true)
    expect((wrapper.get('[data-testid="provenance-source-select"]').element as HTMLSelectElement).value).toBe('示例企业招聘页')
    await wrapper.get('[data-testid="provenance-status-select"]').setValue('exact_duplicate')
    expect(wrapper.findAll('[data-testid="provenance-open-record"]')).toHaveLength(1)
    await wrapper.get('[data-testid="provenance-open-record"]').trigger('click')
    expect(wrapper.get('[data-testid="provenance-duplicate"]').text()).toContain('demo_01')
    expect(wrapper.get('[data-testid="provenance-source-link"]').attributes('href')).toBe('https://example.com/jobs/backend')
    wrapper.unmount()
  })

  it('drills into overlapping expiry and duplicate risks and reports degraded lookup', async () => {
    const detail = {
      ...demoProvenance,
      expired_count: 2,
      records: demoProvenance.records.map((row) => ({ ...row, freshness_status: 'expired' })),
    }
    vi.mocked(getProvenanceBatch).mockResolvedValue(detail)
    const wrapper = mountView()
    await flushPromises()
    await wrapper.get('[data-testid="provenance-risk-expired"]').trigger('click')
    expect(wrapper.findAll('[data-testid="provenance-record-row"]')).toHaveLength(2)
    await wrapper.get('[data-testid="provenance-risk-duplicate"]').trigger('click')
    expect(wrapper.findAll('[data-testid="provenance-record-row"]')).toHaveLength(1)
    await wrapper.get('[data-testid="provenance-tab-flow"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-testid="provenance-normalization-failed"] dt').text()).toBe('标准化失败')
    expect(wrapper.get('[data-testid="provenance-normalization-failed"] dd').text()).toBe('1')
    const flowText = wrapper.get('[data-testid="provenance-process"]').text()
    expect(flowText).toContain('数据库候选查询异常')
    expect(flowText).not.toMatch(/重试成功|重试后失败|含软性噪声|清洗有效率 =|过期属于独立|已留存 PostgreSQL|未进入清洗|质量分来自/)
    expect(wrapper.get('[data-testid="provenance-toggle-rules"]').text()).toBe('系统判定规则')
    wrapper.unmount()
  })

  it('loads only the selected batch and filters its historical duplicates', async () => {
    const detail = {
      ...demoProvenance,
      duplicate_groups: demoProvenance.duplicate_groups.map((group) => ({ ...group, detection_stage: 'database_incremental' })),
    }
    vi.mocked(listProvenanceBatches).mockResolvedValue([detail, { ...detail, task_id: 'llm_update_000000000002' }])
    vi.mocked(getProvenanceBatch).mockResolvedValue(detail)
    const wrapper = mountView()
    await flushPromises()

    expect(wrapper.find('[data-testid="provenance-tab-comparison"]').exists()).toBe(false)
    expect(getProvenanceBatch).toHaveBeenCalledTimes(1)
    await wrapper.get('[data-testid="provenance-issue-filter"]').setValue('history')
    expect(wrapper.findAll('[data-testid="provenance-record-row"]')).toHaveLength(1)
    wrapper.unmount()
  })

  it('opens the batch named in an incoming receipt link', async () => {
    const requested = { ...demoProvenance, task_id: 'task_123456789abc' }
    vi.mocked(listProvenanceBatches).mockResolvedValue([demoProvenance, requested])
    vi.mocked(getProvenanceBatch).mockResolvedValue(requested)
    const wrapper = mountView(requested.task_id)
    await flushPromises()
    expect(getProvenanceBatch).toHaveBeenCalledWith(requested.task_id, expect.any(AbortSignal))
    expect((wrapper.get('[data-testid="provenance-batch"]').element as HTMLSelectElement).value).toBe(requested.task_id)
    wrapper.unmount()
  })

  it('retries a failed listing and renders an empty archive', async () => {
    vi.mocked(listProvenanceBatches).mockRejectedValueOnce(new Error('offline')).mockResolvedValueOnce([])
    const wrapper = mountView()
    await flushPromises()
    expect(wrapper.find('[data-testid="state-error"]').exists()).toBe(true)
    await wrapper.get('[data-testid="state-retry"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-testid="state-empty"]').text()).toContain('暂无留存')
    expect(getProvenanceBatch).not.toHaveBeenCalled()
    wrapper.unmount()
  })
})

describe('valid JD source distribution', () => {
  it('plots every source with valid JD and computes shares from the valid counts', async () => {
    const sources = [0, 1, 2, 3, 4, 5, 10].map((count) => ({
      source_name: `来源 ${count}`, raw_count: 20, valid_count: count, valid_rate: count / 20, domains: [],
    }))
    const wrapper = mount(ProvenanceCharts, { props: { sources } })
    expect(wrapper.get('[data-testid="provenance-source-total"] strong').text()).toBe('25')
    const items = wrapper.findAll('[data-testid="provenance-source-legend-item"]')
    expect(items).toHaveLength(6)
    expect(items[0].text()).toContain('40%')
    expect(items[5].text()).toContain('来源 1')
    expect(wrapper.get('[data-testid="provenance-source-donut"]').findAll('circle')).toHaveLength(6)
    expect(wrapper.text()).not.toContain('来源 0')

    await wrapper.setProps({ sources: sources.slice(0, 1) })
    expect(wrapper.get('[data-testid="provenance-source-chart-empty"]').text()).toContain('暂无有效 JD')
    expect(wrapper.find('[data-testid="provenance-source-donut"]').exists()).toBe(false)
    wrapper.unmount()
  })
})
