import { flushPromises, mount } from '@vue/test-utils'
import { defineComponent, h } from 'vue'
import { createPinia } from 'pinia'
import { describe, expect, it, vi } from 'vitest'
import GraphView from '@/views/graph/GraphView.vue'

const api = vi.hoisted(() => ({
  listKnowledgeGraphs: vi.fn(),
  getKnowledgeGraphPanorama: vi.fn(),
  getSkillTimeline: vi.fn(),
}))
vi.mock('@/api/graph', () => api)
vi.mock('@/stores/app', () => ({ useAppStore: () => ({ activeRole: 'admin' }) }))
vi.mock('vue-router', () => ({ useRoute: () => ({ query: {} }), useRouter: () => ({ replace: vi.fn() }) }))

const skill = { id: 'skill:python', label: 'Python', kind: 'skill', graphIds: ['g_v1'], sourceIds: ['skill_python'], records: [] }
const CanvasStub = defineComponent({
  emits: ['nodeSelect'],
  setup(_, { emit }) {
    return () => h('button', { 'data-testid': 'select-test-skill', onClick: () => emit('nodeSelect', skill) }, '选择能力')
  },
})
const SlotStub = defineComponent({ setup(_, { slots }) { return () => h('div', slots.default?.()) } })

describe('skill time details', () => {
  it('shows evidence dates and separately labels graph version dates after choosing a skill', async () => {
    api.listKnowledgeGraphs.mockResolvedValue({ items: [{ graph_id: 'g_v1', role_id: 'role_x', role_name: '岗位甲', status: 'published', created_at: '2026-07-24', content_version: 1, skill_count: 1 }] })
    api.getKnowledgeGraphPanorama.mockResolvedValue({ nodes: [], edges: [], source_graph_count: 0 })
    api.getSkillTimeline.mockResolvedValue({
      node_id: 'skill:python', first_evidence_date: '2026-06-30', last_evidence_date: '2026-06-30', evidence_date_count: 1, future_evidence_date_count: 1,
      date_note: '证据日期可能是招聘发布日期或采集日期；图谱版本创建日期单独展示。',
      versions: [{ role_id: 'role_x', role_name: '岗位甲', graph_id: 'g_v1', status: 'published', content_version: 1,
        version_created_at: '2026-07-24', skill_ids: ['skill_python'], evidence_dates: ['2026-06-30'],
        evidences: [{ id: 'ev_1', observed_at: '2026-06-30', source_type: 'jd', source_ref: 'jd_1', company: '企业甲', excerpt: '要求 Python', is_future: true }],
        market_observations: [] }],
    })
    const wrapper = mount(GraphView, { global: {
      plugins: [createPinia()],
      directives: { loading: {} },
      stubs: { GraphSkillWeights: true, DataState: SlotStub, Nebula3DGraph: CanvasStub, ClassicGraphView: CanvasStub, RouterLink: SlotStub,
        'el-button': SlotStub, 'el-tag': SlotStub, 'el-select': SlotStub, 'el-option': SlotStub,
        'el-switch': SlotStub, 'el-input': SlotStub, 'el-tooltip': SlotStub, 'el-dialog': SlotStub,
        'el-pagination': SlotStub, 'el-skeleton': SlotStub, 'el-alert': SlotStub,
        'el-option-group': SlotStub, 'el-popconfirm': SlotStub, 'el-progress': SlotStub,
        'el-checkbox-button': SlotStub, 'el-checkbox-group': SlotStub,
        'el-form-item': SlotStub, 'el-input-number': SlotStub, 'el-form': SlotStub },
    } })
    await flushPromises()
    await wrapper.get('[data-testid="select-test-skill"]').trigger('click')
    await flushPromises()
    const details = wrapper.get('[data-testid="skill-timeline"]').text()
    expect(api.getSkillTimeline).toHaveBeenCalledWith('skill:python')
    expect(details).toContain('2026-06-30')
    expect(details).toContain('版本创建 2026-07-24')
    expect(details).toContain('jd_1')
    expect(details).toContain('晚于今天，待核实')
    wrapper.unmount()
  })
})
