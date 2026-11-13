import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { describe, expect, it, vi } from 'vitest'
import GraphGovernanceView from '@/views/graph-governance/GraphGovernanceView.vue'
import { knowledgeGraphData } from '@/mocks/knowledgeGraph'

const api = vi.hoisted(() => ({
  listKnowledgeGraphs: vi.fn(), getKnowledgeGraph: vi.fn(), createKnowledgeGraphItem: vi.fn(),
  createKnowledgeGraphDraft: vi.fn(), deleteKnowledgeGraphDraft: vi.fn(), deleteKnowledgeGraphItem: vi.fn(),
  updateKnowledgeGraphItem: vi.fn(), updateKnowledgeGraphRole: vi.fn(), publishKnowledgeGraph: vi.fn(),
}))
vi.mock('@/api/graph', () => api)
vi.mock('vue-router', () => ({ useRoute: () => ({ query: {} }), useRouter: () => ({ replace: vi.fn() }) }))

describe('graph governance', () => {
  it('loads a real graph and sends a skill draft to the collection API', async () => {
    vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener: vi.fn(), removeEventListener: vi.fn() }))
    const graph = { ...knowledgeGraphData, version_meta: { ...knowledgeGraphData.version_meta, status: 'draft' as const } }
    api.listKnowledgeGraphs.mockResolvedValue({ items: [{ graph_id: graph.graph_id, role_name: graph.role.name, content_version: graph.version_meta.content_version, status: 'draft' }] })
    api.getKnowledgeGraph.mockResolvedValue(graph)
    api.createKnowledgeGraphItem.mockResolvedValue(graph)
    const wrapper = mount(GraphGovernanceView, { global: { plugins: [ElementPlus], stubs: { ElDrawer: { template: '<div><slot /><slot name="footer" /></div>' } } } })
    await flushPromises()
    expect(wrapper.text()).toContain(graph.role.name)
    await wrapper.get('[data-testid="create-graph-item"]').trigger('click')
    await wrapper.get('[data-testid="graph-field-name"]').setValue('Kubernetes')
    await wrapper.get('[data-testid="save-graph-item"]').trigger('click')
    await flushPromises()
    expect(api.createKnowledgeGraphItem).toHaveBeenCalledWith(graph.graph_id, 'skills', expect.objectContaining({ name: 'Kubernetes', category: 'domain', aliases: [] }))
    wrapper.unmount()
    vi.unstubAllGlobals()
  })
})
