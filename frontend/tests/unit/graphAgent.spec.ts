import { createPinia, setActivePinia } from 'pinia'
import { useBackgroundTaskStore } from '@/stores/backgroundTasks'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus, { ElMessageBox } from 'element-plus'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import GraphAgentView from '@/views/graph-agent/GraphAgentView.vue'
import { knowledgeGraphData } from '@/mocks/knowledgeGraph'

const api = vi.hoisted(() => ({
  listKnowledgeGraphSyncTasks: vi.fn(), listKnowledgeGraphs: vi.fn(), getKnowledgeGraph: vi.fn(), searchKnowledgeGraph: vi.fn(),
  createKnowledgeGraphItem: vi.fn(), createKnowledgeGraphSyncTask: vi.fn(),
  deleteKnowledgeGraphNode: vi.fn(), getKnowledgeGraphSyncTask: vi.fn(), updateKnowledgeGraphNode: vi.fn(),
  planGraphAgent: vi.fn(), executeGraphAgent: vi.fn(),
}))
vi.mock('@/api/graph', () => api)
vi.mock('vue-router', () => ({ useRoute: () => ({ query: {} }), useRouter: () => ({ replace: vi.fn() }) }))
const session = vi.hoisted(() => ({ activeRole: 'admin' }))
vi.mock('@/stores/app', () => ({ useAppStore: () => session }))

describe('graph agent workspace', () => {
  beforeEach(() => {
    session.activeRole = 'admin'
    vi.clearAllMocks()
    sessionStorage.clear()
    setActivePinia(createPinia())
    useBackgroundTaskStore().setOwner('test-owner', true)
    api.listKnowledgeGraphSyncTasks.mockResolvedValue({ items: [] })
    api.listKnowledgeGraphs.mockResolvedValue({ items: [{ graph_id: knowledgeGraphData.graph_id, role_name: knowledgeGraphData.role.name, status: 'draft', content_version: 1 }] })
    api.getKnowledgeGraph.mockResolvedValue(knowledgeGraphData)
  })

  it('registers graph-agent jobs globally and continues polling after navigation', async () => {
    const running = { task_id: 'kg_sync_unit', status: 'running', progress: 8, message: 'DeepSeek正在总结岗位：DeepSeek 生态工程师', role_errors: {} }
    api.createKnowledgeGraphSyncTask.mockResolvedValue(running)
    let complete!: (value: unknown) => void
    api.getKnowledgeGraphSyncTask.mockImplementation(() => new Promise(resolve => { complete = resolve }))
    const wrapper = mount(GraphAgentView, { global: { plugins: [ElementPlus], stubs: { RouterLink: true } } })
    await flushPromises()
    await wrapper.get('[data-testid="agent-sync"]').trigger('click')
    await flushPromises()
    const store = useBackgroundTaskStore()
    expect(store.activeCount).toBe(1)
    expect(store.entries[0]?.id).toBe('kg_sync_unit')
    expect(wrapper.get('[data-testid="agent-task"] strong').text()).toBe('正在总结岗位：DeepSeek 生态工程师')
    wrapper.unmount()
    complete({ ...running, status: 'succeeded', progress: 100 })
    await flushPromises()
    expect(store.latest('graph')?.progress).toBe(100)
    expect(store.activeCount).toBe(0)
    store.$dispose()
  })

  it('allows another build after completion and confirms a full rebuild before submission', async () => {
    const done = { task_id: 'kg_sync_done', status: 'succeeded', progress: 100, created_at: '2026-11-18T11:58:12Z', role_errors: {} }
    api.listKnowledgeGraphSyncTasks.mockResolvedValue({ items: [done] })
    api.createKnowledgeGraphSyncTask.mockResolvedValue({ ...done, task_id: 'kg_sync_again', skipped_count: 2, compared_unchanged_count: 1 })
    const wrapper = mount(GraphAgentView, { global: { plugins: [ElementPlus], stubs: { RouterLink: true } } })
    await flushPromises()
    await wrapper.get('[data-testid="agent-sync"]').trigger('click')
    await flushPromises()
    expect(api.createKnowledgeGraphSyncTask).toHaveBeenLastCalledWith(false)
    expect(wrapper.get('[data-testid="agent-task"]').text()).toContain('已跳过 2')
    const confirm = vi.spyOn(ElMessageBox, 'confirm').mockRejectedValueOnce('cancel').mockResolvedValueOnce('confirm')
    try {
      await wrapper.get('[data-testid="agent-rebuild"]').trigger('click')
      await flushPromises()
      expect(api.createKnowledgeGraphSyncTask).toHaveBeenCalledTimes(1)
      await wrapper.get('[data-testid="agent-rebuild"]').trigger('click')
      await flushPromises()
      expect(api.createKnowledgeGraphSyncTask).toHaveBeenLastCalledWith(true)
    } finally {
      confirm.mockRestore()
      wrapper.unmount()
    }
  })

  it('recovers an existing server task without starting another model task', async () => {
    const done = { task_id: 'kg_sync_saved', status: 'succeeded', progress: 100, role_errors: {} }
    api.listKnowledgeGraphSyncTasks.mockResolvedValue({ items: [done] })
    const wrapper = mount(GraphAgentView, { global: { plugins: [ElementPlus], stubs: { RouterLink: true } } })
    await flushPromises()
    expect(useBackgroundTaskStore().entries[0]?.id).toBe('kg_sync_saved')
    expect(api.createKnowledgeGraphSyncTask).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('shows the newest server build even if an old failure was tracked last', async () => {
    const done = { task_id: 'kg_sync_today', status: 'succeeded' as const, created_at: '2026-11-15T07:36:03Z', message: '生成 173 个', role_errors: {} }
    const old = { ...done, task_id: 'kg_sync_old', status: 'failed' as const, created_at: '2026-11-13T16:40:36Z', message: '星火超时' }
    const store = useBackgroundTaskStore()
    api.listKnowledgeGraphSyncTasks.mockResolvedValue({ items: [done] })
    const wrapper = mount(GraphAgentView, { global: { plugins: [ElementPlus], stubs: { RouterLink: true } } })
    await flushPromises()
    wrapper.unmount()
    api.listKnowledgeGraphSyncTasks.mockResolvedValue({ items: [done, old] })
    const restored = mount(GraphAgentView, { global: { plugins: [ElementPlus], stubs: { RouterLink: true } } })
    await flushPromises()
    expect(restored.get('[data-testid="agent-task"]').text()).toContain('生成 173 个')
    expect(store.latest('graph', old.task_id)?.status).toBe('failed')
    restored.unmount()
  })

  it('searches through the graph service and opens the associated graph', async () => {
    api.searchKnowledgeGraph.mockResolvedValue({ matches: [{ node_id: 'projection', label: '测试技能', kind: 'skill', graph_ids: [knowledgeGraphData.graph_id], source_ids: [knowledgeGraphData.skills[0].id], meta: '技能' }] })
    const wrapper = mount(GraphAgentView, { global: { plugins: [ElementPlus], stubs: { RouterLink: true } } })
    await flushPromises()
    await wrapper.get('[data-testid="agent-search-input"]').setValue('测试')
    await wrapper.get('[data-testid="agent-search"]').trigger('click')
    await flushPromises()
    expect(api.searchKnowledgeGraph).toHaveBeenCalledWith('测试')
    await wrapper.get('.matches button').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-testid="agent-result"]').text()).toContain(knowledgeGraphData.graph_id)
    expect(wrapper.text()).toContain('关联证据')
    wrapper.unmount()
  })

  it('shows service errors rather than claiming the construction succeeded', async () => {
    api.createKnowledgeGraphSyncTask.mockRejectedValue(new Error('尚未配置模型凭据'))
    const wrapper = mount(GraphAgentView, { global: { plugins: [ElementPlus], stubs: { RouterLink: true } } })
    await flushPromises()
    await wrapper.get('[data-testid="agent-sync"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-testid="agent-error"]').text()).toContain('尚未配置模型凭据')
    expect(wrapper.find('[data-testid="agent-result"]').exists()).toBe(false)
    wrapper.unmount()
  })

  it('previews a natural-language plan and executes only after confirmation', async () => {
    api.planGraphAgent.mockResolvedValue({ description: '为后端工程师新增技能', details: ['生成草稿'], source: '规则识别', token: 'signed-plan' })
    api.executeGraphAgent.mockResolvedValue({ graph_id: 'backend_engineer_v2', previous_graph_id: 'backend_engineer_v1', status: 'draft', warnings: [] })
    const wrapper = mount(GraphAgentView, { global: { plugins: [ElementPlus], stubs: { RouterLink: true } } })
    await flushPromises()
    await wrapper.get('[data-testid="agent-prompt"]').setValue('给后端工程师增加 Python 技能')
    await wrapper.get('[data-testid="agent-plan"]').trigger('click')
    await flushPromises()
    expect(api.executeGraphAgent).not.toHaveBeenCalled()
    expect(wrapper.get('[data-testid="agent-plan-preview"]').text()).toContain('为后端工程师新增技能')
    await wrapper.get('[data-testid="agent-execute"]').trigger('click')
    await flushPromises()
    expect(api.executeGraphAgent).toHaveBeenCalledWith('signed-plan')
    expect(wrapper.get('[data-testid="agent-result"]').text()).toContain('backend_engineer_v2')
    wrapper.unmount()
  })

  it('allows HR to open an exact related skill without any write control', async () => {
    session.activeRole = 'enterprise_admin'
    useBackgroundTaskStore().setOwner('hr-user', false)
    const { graph_id, skills, role } = knowledgeGraphData
    api.planGraphAgent.mockResolvedValue({ kind: 'query', description: '关联岗位', details: [], token: null,
      targets: [{ graph_id, node_id: skills[0].id, label: role.name, skill: skills[0].name, weight: 1, status: 'published', version: 1 }] })
    const wrapper = mount(GraphAgentView, { global: { plugins: [ElementPlus], stubs: { RouterLink: true } } })
    await flushPromises()
    await wrapper.get('[data-testid="agent-prompt"]').setValue('c++和什么岗位有关系')
    await wrapper.get('[data-testid="agent-plan"]').trigger('click')
    await flushPromises()
    await wrapper.get('[data-testid="agent-related-role"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('.evidence').text()).toContain(skills[0].name)
    expect(api.listKnowledgeGraphSyncTasks).not.toHaveBeenCalled()
    for (const id of ['agent-build', 'agent-task', 'agent-rebuild', 'agent-sync', 'agent-execute', 'agent-rename', 'agent-add-skill', 'agent-weight']) {
      expect(wrapper.find(`[data-testid="${id}"]`).exists()).toBe(false)
    }
    wrapper.unmount()
  })

  it('shows the normalized shares for the selected published role in HR mode', async () => {
    session.activeRole = 'enterprise_admin'
    const source = knowledgeGraphData
    api.planGraphAgent.mockResolvedValue({
      kind: 'query', description: source.role.name, details: [], source: '已发布岗位图谱', token: null,
      weight_breakdown: {
        graph_id: source.graph_id, role_id: source.role.id, version: 1, total_weight: 2, requirement_count: 3,
        skills: [{ skill_id: source.skills[0].id, name: source.skills[0].name, weight: .8, share: .4, evidence_ids: [source.evidences[0].id] }],
      },
    })
    const wrapper = mount(GraphAgentView, { global: { plugins: [ElementPlus], stubs: { RouterLink: true } } })
    await flushPromises()
    await wrapper.get('[data-testid="agent-selected-weights"]').trigger('click')
    await flushPromises()
    expect(api.planGraphAgent).toHaveBeenCalledWith('查看当前岗位的技能权重占比', source.role.id)
    const panel = wrapper.get('[data-testid="agent-weight-results"]')
    expect(panel.text()).toContain('权重合计 2')
    expect(panel.text()).toContain('40.00%')
    expect(panel.get('tbody tr').text()).toContain('0.8')
    expect(wrapper.find('[data-testid="agent-execute"]').exists()).toBe(false)
    await panel.get('[data-testid="agent-weight-evidence"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('.evidence').text()).toContain(source.skills[0].name)
    wrapper.unmount()
  })

  it('shows read-only query results without an execute button', async () => {
    api.planGraphAgent.mockResolvedValue({ kind: 'query', description: '岗位技能', details: ['Python · 必备'], source: '规则识别', token: null })
    const wrapper = mount(GraphAgentView, { global: { plugins: [ElementPlus], stubs: { RouterLink: true } } })
    await flushPromises()
    await wrapper.get('[data-testid="agent-prompt"]').setValue('查询后端工程师有哪些技能')
    await wrapper.get('[data-testid="agent-plan"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-testid="agent-plan-preview"]').text()).toContain('Python · 必备')
    expect(wrapper.find('[data-testid="agent-execute"]').exists()).toBe(false)
    wrapper.unmount()
  })
})
