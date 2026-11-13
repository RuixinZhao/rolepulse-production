import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { defineComponent, h, inject, provide } from 'vue'
import { describe, expect, it, vi } from 'vitest'
import ReviewsView from '@/views/reviews/ReviewsView.vue'

const api = vi.hoisted(() => ({ listReviews: vi.fn(), getRoleApplication: vi.fn() }))
vi.mock('@/api/reviews', () => ({ listReviews: api.listReviews }))
vi.mock('@/api/roleApplications', () => ({ getRoleApplication: api.getRoleApplication, updateRoleApplicationStatus: vi.fn() }))
vi.mock('vue-router', () => ({ useRouter: () => ({ push: vi.fn() }) }))

const TableStub = defineComponent({
  props: { data: { type: Array, default: () => [] } },
  setup(props, { slots }) {
    provide('review-test-rows', () => props.data)
    return () => h('div', slots.default?.())
  },
})
const ColumnStub = defineComponent({
  setup(_, { slots }) {
    const rows = inject<() => unknown[]>('review-test-rows', () => [])
    return () => h('div', rows().flatMap((row) => slots.default?.({ row }) ?? []))
  },
})

describe('review source snapshot', () => {
  it('shows preserved evidence and never creates an unsafe source link', async () => {
    api.listReviews.mockResolvedValue([{ id: 'review_1', title: '岗位申请', type: 'new_role_application', status: 'pending' }])
    api.getRoleApplication.mockResolvedValue({
      role_name: '新岗位', responsibilities: [], skill_points: [], tech_stacks: [], evidence_summary: '申请人说明',
      source_snapshot: {
        candidate: { name: '雷达候选' }, candidate_id: 'radar_1', captured_at: '2026-11-11', note: '需要人工核实',
        analysis: null, recruitment_evidence: { evidence_gap: null, job_postings: [
          { id: 'jd_1', title: '招聘原文', company: '示例企业', association_type: 'direct_title', source: '官网', published_at: '2026-01-01', date_status: 'valid', excerpt: '证据摘要', raw_text: '原始 JD 内容', source_url: 'javascript:alert(1)' },
        ] },
      },
    })
    const wrapper = mount(ReviewsView, { global: { plugins: [ElementPlus], stubs: {
      ElTable: TableStub, ElTableColumn: ColumnStub,
      ElDrawer: { props: ['modelValue'], template: '<div v-if="modelValue"><slot /><slot name="footer" /></div>' },
    } } })
    await flushPromises()
    await wrapper.get('[data-testid="detail-review_1"]').trigger('click')
    await flushPromises()
    const snapshot = wrapper.get('[data-testid="review-source-snapshot"]')
    expect(snapshot.text()).toContain('radar_1')
    expect(snapshot.text()).toContain('jd_1')
    expect(snapshot.text()).toContain('原始 JD 内容')
    expect(snapshot.find('a').exists()).toBe(false)
    expect(snapshot.text()).toContain('没有可用的已缓存分析')
    wrapper.unmount()
  })
})
